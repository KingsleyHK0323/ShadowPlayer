"""Shared hosted Tk checks for the Windows and Linux desktop shell.

Only the caller's own synthetic application is inspected. No native input,
screen capture, network request, or installation is performed here.
"""

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
import sys
import time
from typing import NamedTuple


SELECTED_STYLE = "SelectedNav.TButton"
HOME_STEPS = ("1. Teach", "2. Imitate", "3. Review & Export ZIP")

# OpenAI-Codex_SourceCode05: mirror the fixed training-guide outcomes emitted by scope_preview.
_TEACH_GUIDE_OUTCOMES = frozenset({
    "CANCELLED",
    "EXPIRED",
    "FOCUSED",
    "FOCUS_CHANGED",
    "FOCUS_LOST",
    "FOCUS_NOT_CONFIRMED",
    "INITIAL_FOCUS_BLOCKED",
    "INITIAL_STACK_BLOCKED",
    "NOT_CURRENT",
    "NOT_SCHEDULED",
    "PENDING",
    "STATE_CHANGED",
    "TARGET_GONE",
    "TARGET_NOT_FOUND",
    "TK_ERROR",
})


# OpenAI-Codex_SourceCode02
_LAYOUT_TRACE = ContextVar("shell_layout_trace", default=None)
_LAYOUT_CASES = (
    (720, 540, 1.0), (850, 540, 1.0), (720, 540, 2.0),
    (1180, 760, 1.25), (1180, 760, 1.5), (1600, 900, 1.0), (1600, 900, 2.0),
    (720, 540, 1.0),
)
_LAYOUT_LOCALES = {"en-US": "US", "en-GB": "GB", "zh-HK": "HK", "zh-TW": "TW", "zh-CN": "CN"}
_LAYOUT_STEPS = {
    "prepare": "PREP", "theme": "THEME", "resize": "SIZE", "configure_scale": "DPI_CFG",
    "navigation": "NAV", "navigation_tab": "NAV_TAB",
    "settings_tab": "SET_TAB", "settings_open": "SET_OPEN", "settings_resize": "SET_SIZE",
    "settings_focus": "SET_FOCUS", "settings_scroll": "SET_SCROLL",
    "settings_actions": "SET_ACTION", "settings_close": "SET_CLOSE",
    "locale_open": "LOC_OPEN", "locale_save": "LOC_SAVE", "locale_navigation": "LOC_NAV",
    "locale_restore": "LOC_RESTORE", "home_links": "HOME_LINKS", "restore": "RESTORE",
}
_CONFIGURE_COUNT_LIMIT = 255
_CONFIGURE_SAMPLE_SECONDS = 0.1


class _LayoutSnapshot(NamedTuple):
    step: str
    case: int
    locale: str
    configure_count: int
    configure_peak: int
    line: int


class ShellLayoutTrace:
    """Record fixed progress data on the UI thread for the hosted timeout reporter."""

    def __init__(self, check_budget, *, clock=time.monotonic):
        self.check_budget = check_budget
        self._clock = clock
        self._configure_since = clock()
        self._configure_in_window = 0
        self.snapshot = _LayoutSnapshot("PREP", 0, "NA", 0, 0, sys._getframe().f_lineno)

    def mark(self, step, line, *, case=None, locale=None):
        previous = self.snapshot
        case_number = previous.case if case is None else case
        if type(case_number) is not int or not 0 <= case_number <= len(_LAYOUT_CASES):
            case_number = 0
        locale_code = previous.locale if locale is None else _LAYOUT_LOCALES.get(locale, "NA")
        source_line = line if type(line) is int and 0 < line <= 1_000_000 else previous.line
        self.snapshot = _LayoutSnapshot(
            _LAYOUT_STEPS.get(step, "PREP"), case_number, locale_code, 0, 0, source_line,
        )
        self._configure_since = self._clock()
        self._configure_in_window = 0

    def configured(self):
        previous = self.snapshot
        now = self._clock()
        if now - self._configure_since >= _CONFIGURE_SAMPLE_SECONDS:
            self._configure_since = now
            self._configure_in_window = 0
        self._configure_in_window = min(_CONFIGURE_COUNT_LIMIT, self._configure_in_window + 1)
        count = min(_CONFIGURE_COUNT_LIMIT, previous.configure_count + 1)
        peak = max(previous.configure_peak, self._configure_in_window)
        if count != previous.configure_count or peak != previous.configure_peak:
            self.snapshot = previous._replace(configure_count=count, configure_peak=peak)


def _layout_mark(step, *, case=None, locale=None):
    trace = _LAYOUT_TRACE.get()
    if trace is not None:
        trace.mark(step, sys._getframe(1).f_lineno, case=case, locale=locale)


def _drain_tk_events(tkapp, flags, check_budget, *, deadline=None, clock=time.monotonic):
    """Drain ready events individually and stop at the original phase or local deadline."""
    while True:
        check_budget()
        if deadline is not None and clock() >= deadline:
            return False
        if not tkapp.dooneevent(flags):
            check_budget()
            return deadline is None or clock() < deadline


def _layout_update(root, *, idle_only=False, deadline=None):
    trace = _LAYOUT_TRACE.get()
    if trace is None:
        if idle_only:
            root.update_idletasks()
        else:
            root.update()
        return True

    from _tkinter import ALL_EVENTS, DONT_WAIT, IDLE_EVENTS

    flags = DONT_WAIT | (IDLE_EVENTS if idle_only else ALL_EVENTS)
    return _drain_tk_events(root.tk, flags, trace.check_budget, deadline=deadline)


# OpenAI-Codex_SourceCode04
class ShellCheckFailure(AssertionError):
    """A fixed hosted failure code with numeric, window-relative geometry."""

    def __init__(self, stage, code, root, *, target="CONTROL", geometry=()):
        super().__init__(code)
        self.stage = stage
        self.code = code
        self.target = target
        self.layout = (
            root.winfo_width(), root.winfo_height(),
            round(float(root.tk.call("tk", "scaling")) * 72 * 100 / 96),
        )
        self.geometry = geometry


@contextmanager
def declined_update_checks():
    """Model a prior refusal and reject any unexpected update transport."""
    from unittest.mock import patch
    from shadowplayer_worker.app import desktop_shell, update_service

    with patch.object(desktop_shell, "load_update_permission", return_value=False), \
         patch.object(update_service.HttpTransport, "open",
                      side_effect=AssertionError("Unexpected update network request")) as network:
        yield
        network.assert_not_called()


def widgets(parent):
    for child in parent.winfo_children():
        yield child
        yield from widgets(child)


# OpenAI-Codex_SourceCode04
_SHELL_TREE_QUERY = ("parent mode selectedStyle", """
    set pending [lreverse [winfo children $parent]]
    set result {}
    while {[llength $pending]} {
        set child [lindex $pending end]
        set pending [lreplace $pending end end]
        if {$mode eq "all"} {
            lappend result $child
        } else {
            set kind [winfo class $child]
            if {$mode eq "selected"} {
                if {$kind eq "TButton" && [$child cget -style] eq $selectedStyle} {
                    lappend result $child
                }
            } elseif {$kind eq "Button" || $kind eq "TButton"} {
                lappend result [list $child $kind]
            }
        }
        lappend pending {*}[lreverse [winfo children $child]]
    }
    return $result
""")


def _shell_tree(root, mode):
    """Read the owned Tk tree in one call, keeping hidden widgets in scope."""
    rows = root.tk.call("apply", _SHELL_TREE_QUERY, str(root), mode, SELECTED_STYLE)
    for row in root.tk.splitlist(rows):
        path, kind = root.tk.splitlist(row) if mode == "buttons" else (row, "")
        try:
            widget = root.nametowidget(str(path))
        except KeyError:
            continue  # Tkinter's winfo_children also omits Tcl-only widgets.
        yield widget, str(kind)


def displayed_text(widget):
    try:
        variable = str(widget.cget("textvariable"))
    except Exception:
        variable = ""
    return str(widget.getvar(variable) if variable else widget.cget("text"))


# OpenAI-Codex_SourceCode01
def _caption_matches(visible, expected):
    """Accept inserted line breaks and original spaces wrapped onto separate lines."""
    lines = visible.replace("\r\n", "\n").split("\n")
    if len(lines) == 1:
        return visible == expected
    if not all(lines):
        return False
    offset = 0
    for index, line in enumerate(lines):
        if index and expected[offset:offset + 1] == " " and not line.startswith(" "):
            offset += 1
        if not expected.startswith(line, offset):
            return False
        offset += len(line)
    return offset == len(expected)


# OpenAI-Codex_SourceCode05: inspect only the mapped Home primary action.
def visible_home_primary_action(root, label):
    from shadowplayer_worker.app import display_language

    expected = display_language.text(label, display_language.current())
    matches = [widget for widget in widgets(root)
               if widget.winfo_class() == "TButton" and widget.winfo_toplevel() is root
               and widget.winfo_viewable() == 1 and str(widget.cget("style")) == "Accent.TButton"
               and _caption_matches(displayed_text(widget), expected)]
    if len(matches) != 1 or not matches[0].instate(("!disabled",)):
        raise AssertionError("Home primary action is missing, ambiguous or disabled")
    return matches[0]


def button(parent, label, *, direct=False, allow_wrap=False):
    children = parent.winfo_children() if direct else widgets(parent)
    matches = [
        child for child in children
        if child.winfo_class() in ("Button", "TButton")
        and (_caption_matches(displayed_text(child), label) if allow_wrap
             else displayed_text(child) == label)
    ]
    if len(matches) != 1:
        raise AssertionError("Shell button is missing or ambiguous")
    return matches[0]


def _buttons_by_caption(items, captions):
    """Match a fresh read of each caption against all captions at this UI checkpoint."""
    matches = {caption: [] for caption in captions}
    for item in items:
        visible = displayed_text(item)
        for caption, candidates in matches.items():
            if _caption_matches(visible, caption):
                candidates.append(item)
    return matches


def navigation(root, labels):
    selected = [item for item, _kind in _shell_tree(root, "selected")]
    if len(selected) != 1:
        raise ShellCheckFailure("SHELL_NAVIGATION", "SELECTED_NAVIGATION_NOT_UNIQUE", root)
    parent = selected[0].master
    try:
        captions = {label: _shell_caption(label) for label in labels}
        siblings = (item for item in parent.winfo_children() if item.winfo_class() in ("Button", "TButton"))
        matches = _buttons_by_caption(siblings, captions.values())
        if any(len(items) != 1 for items in matches.values()):
            raise AssertionError("Shell button is missing or ambiguous")
        return {label: matches[caption][0] for label, caption in captions.items()}
    except AssertionError:
        raise ShellCheckFailure("SHELL_NAVIGATION", "NAVIGATION_BUTTON_NOT_UNIQUE", root) from None


# OpenAI-Codex_SourceCode04
def _navigation_pages(root, labels):
    """Map the visible, translated controls to the app's stable page IDs."""
    from shadowplayer_worker.app.scope_preview import APP_PAGE_IDS, APP_PAGE_LABELS

    if tuple(labels) != tuple(APP_PAGE_LABELS[page] for page in APP_PAGE_IDS):
        raise ShellCheckFailure("SHELL_NAVIGATION", "PAGE_ID_CONTRACT", root)
    controls = navigation(root, labels)
    return {page: controls[APP_PAGE_LABELS[page]] for page in APP_PAGE_IDS}


def _shell_caption(source):
    from shadowplayer_worker.app import display_language
    from shadowplayer_worker.app.desktop_shell import shell_text

    return shell_text(source, display_language.current())


def _navigation_toggle(root):
    expanded = _shell_caption("Collapse navigation")
    collapsed = _shell_caption("Expand navigation")
    matches = []
    for item, kind in _shell_tree(root, "buttons"):
        visible = displayed_text(item)
        if any(_caption_matches(visible, caption) for caption in (expanded, collapsed)):
            matches.append((item, kind, visible))
    if len(matches) != 1:
        raise ShellCheckFailure("SHELL_NAVIGATION", "TOGGLE_NOT_UNIQUE", root)
    toggle, kind, visible = matches[0]
    disabled = (toggle.instate(("disabled",)) if kind == "TButton"
                else str(toggle.cget("state")) == "disabled")
    if toggle.winfo_viewable() != 1 or disabled:
        raise ShellCheckFailure("SHELL_NAVIGATION", "TOGGLE_UNAVAILABLE", root)
    return toggle, expanded, collapsed, visible


def _set_navigation_visibility(root, nav_button, visible):
    # Deliver Configure and Map/Unmap events before reading the paired state.
    _layout_update(root)
    toggle, expanded, collapsed, caption = _navigation_toggle(root)
    currently_visible = nav_button.winfo_viewable() == 1
    if not _caption_matches(caption, expanded if currently_visible else collapsed):
        raise ShellCheckFailure("SHELL_NAVIGATION", "TOGGLE_CAPTION_BEFORE_INVOCATION", root)
    if currently_visible != visible:
        reveal(root, toggle, target="NAV_TOGGLE")
        toggle.invoke()
        _layout_update(root)
    _check_navigation_result(root, nav_button, toggle, visible, expanded if visible else collapsed)


def _check_navigation_result(root, nav_button, toggle, visible, caption):
    if (nav_button.winfo_viewable() == 1) != visible:
        raise ShellCheckFailure("SHELL_NAVIGATION", "VISIBILITY_AFTER_INVOCATION", root)
    if toggle.winfo_viewable() != 1 or not _caption_matches(displayed_text(toggle), caption):
        raise ShellCheckFailure("SHELL_NAVIGATION", "TOGGLE_CAPTION_AFTER_INVOCATION", root)


def open_navigation(root, nav_button):
    _set_navigation_visibility(root, nav_button, True)


def _canvas_inset(canvas):
    return sum(canvas.winfo_pixels(canvas.cget(option))
               for option in ("highlightthickness", "borderwidth"))


def _relative_bounds(widget, ancestor):
    return (widget.winfo_rootx() - ancestor.winfo_rootx(),
            widget.winfo_rooty() - ancestor.winfo_rooty(),
            widget.winfo_width(), widget.winfo_height(),
            ancestor.winfo_width(), ancestor.winfo_height())


def _inside(widget, ancestor, *, inset=0):
    x, y, width, height, ancestor_width, ancestor_height = _relative_bounds(widget, ancestor)
    return (
        widget.winfo_viewable() == 1 and ancestor.winfo_viewable() == 1
        and width > 0 and height > 0
        and inset <= x and x + width <= ancestor_width - inset
        and inset <= y and y + height <= ancestor_height - inset
    )


def _scroll_into_view(move, start, size, first, visible, origin, extent):
    if visible <= 0 or size > visible:
        return
    if first <= start and start + size <= first + visible:
        return
    desired = start if start < first else start + size - visible
    move(max(0.0, min(1.0, (desired - origin) / extent)))


def reveal(root, widget, *, focus=False, target="CONTROL"):
    """Scroll real canvas ancestors and check the target's client bounds."""
    stage = "SHELL_VISIBILITY"
    if widget.winfo_toplevel() is not root:
        raise ShellCheckFailure(stage, "TARGET_WINDOW_MISMATCH", root, target=target)
    ancestors = []
    parent = widget.master
    while parent is not None and parent is not root:
        ancestors.append(parent)
        parent = parent.master
    if parent is not root:
        raise ShellCheckFailure(stage, "TARGET_ANCESTRY_MISSING", root, target=target)
    if focus:
        widget.focus_set()
    _layout_update(root)
    if not widget.winfo_viewable():
        raise ShellCheckFailure(stage, "TARGET_NOT_MAPPED", root, target=target)
    for canvas in (item for item in ancestors if item.winfo_class() == "Canvas"):
        _layout_update(root, idle_only=True)
        if not canvas.winfo_viewable():
            raise ShellCheckFailure(stage, "CANVAS_NOT_MAPPED", root, target=target)
        region = canvas.tk.splitlist(canvas.cget("scrollregion"))
        if len(region) != 4:
            region = canvas.bbox("all")
        if not region:
            raise ShellCheckFailure(stage, "CANVAS_REGION_MISSING", root, target=target)
        left, top_y, right, bottom = map(float, region)
        if right <= left or bottom <= top_y:
            raise ShellCheckFailure(stage, "CANVAS_REGION_INVALID", root, target=target)
        x, y, width, height, outer_width, outer_height = _relative_bounds(widget, canvas)
        inset = _canvas_inset(canvas)
        _scroll_into_view(canvas.xview_moveto, canvas.canvasx(x), width, canvas.canvasx(inset),
                          outer_width - 2 * inset, left, right - left)
        _scroll_into_view(canvas.yview_moveto, canvas.canvasy(y), height, canvas.canvasy(inset),
                          outer_height - 2 * inset, top_y, bottom - top_y)
    _layout_update(root)
    for depth, ancestor in enumerate((*ancestors, root), start=1):
        is_canvas = ancestor.winfo_class() == "Canvas"
        inset = _canvas_inset(ancestor) if is_canvas else 0
        if not _inside(widget, ancestor, inset=inset):
            bounds = (*_relative_bounds(widget, ancestor), inset, depth)
            code = "TARGET_CLIPPED_BY_CANVAS" if is_canvas else "TARGET_CLIPPED_BY_ANCESTOR"
            raise ShellCheckFailure(stage, code, root, target=target, geometry=bounds)


# OpenAI-Codex_SourceCode02
def _check_home_navigation_keys(root, nav):
    """Move focus through the owned sidebar while Home stays selected."""
    stage = "SHELL_NAVIGATION"
    pages = tuple(nav)  # _navigation_pages preserves APP_PAGE_IDS order.
    home = nav["home"]

    def require_focused_page(page):
        control = nav[page]
        if root.focus_get() is not control or control.winfo_toplevel() is not root:
            raise ShellCheckFailure(stage, "NAV_KEY_FOCUS_MISMATCH", root)
        ancestor = control.master
        while ancestor is not None:
            inset = _canvas_inset(ancestor) if ancestor.winfo_class() == "Canvas" else 0
            if not _inside(control, ancestor, inset=inset):
                raise ShellCheckFailure(stage, "NAV_KEY_FOCUS_CLIPPED", root)
            ancestor = ancestor.master
        selected = tuple(key for key, item in nav.items() if str(item.cget("style")) == SELECTED_STYLE)
        if selected != ("home",):
            raise ShellCheckFailure(stage, "NAV_KEY_CHANGED_PAGE", root)
        return control

    previous_focus = root.focus_get()
    if previous_focus is None or previous_focus.winfo_toplevel() is not root:
        root.focus_force()  # Activate only the hosted test's own Tk toplevel.
    home.focus_set()
    _layout_update(root)
    focused = require_focused_page("home")

    # Tk reports Num Lock as Mod1 on Windows and as Mod2 on the hosted X11 keymap.
    windowing_system = root.tk.call("tk", "windowingsystem")
    num_lock_state = {"win32": 0x0008, "x11": 0x0010}.get(windowing_system)
    if num_lock_state is None:
        raise ShellCheckFailure(stage, "NAV_KEY_WINDOWING_SYSTEM_UNSUPPORTED", root)

    steps = [("Down", page) for page in pages[1:-2]]
    steps.extend((("End", pages[-1]), ("Up", pages[-2]), ("Home", pages[0])))
    for index, (key, page) in enumerate(steps):
        # The first Down uses the ordinary arrow keysym with a synthetic lock mask.
        state = num_lock_state if index == 0 else 0
        focused.event_generate(f"<KeyPress-{key}>", when="tail", state=state)
        _layout_update(root)
        focused = require_focused_page(page)

    if (previous_focus is not None and previous_focus is not home
            and previous_focus.winfo_toplevel() is root and previous_focus.winfo_viewable()):
        previous_focus.focus_set()
        _layout_update(root)


# OpenAI-Codex_SourceCode05
CONTENT_HEADING_STYLE = "ContentHeading.Title.TLabel"
_CONTENT_SKIP_CAPTIONS = {
    "en-US": "Skip to content", "en-GB": "Skip to content",
    "zh-HK": "跳至內容", "zh-TW": "跳至內容", "zh-CN": "跳至内容",
}
_CONTENT_SKIP_HEADINGS = {
    "home": "Home", "monitor": "Game Monitor", "teach": "Teach · Signal Catch",
    "imitate": "Imitate · Signal Catch", "ai_assist": "AI assist", "learning_data": "Learning data",
}


def _content_skip_failure(root, code, page):
    # Linux's existing driver classifies shared exceptions generically.
    print(f"CONTENT_SKIP_UI_FAILED code={code} page={page}", flush=True)
    raise ShellCheckFailure("SHELL_CONTENT_SKIP", code, root, target=page)


# OpenAI-Codex_SourceCode05: observe native focus restoration before checking the locale header.
def _wait_for_locale_shell_focus(root, page):
    """Allow the window manager to restore focus within the current layout phase."""
    from _tkinter import ALL_EVENTS, DONT_WAIT
    from tkinter import TclError

    trace = _LAYOUT_TRACE.get()
    check_budget = trace.check_budget if trace is not None else lambda: None
    wait_ms = 500
    deadline = time.monotonic() + wait_ms / 1000
    wake = root.after(wait_ms, lambda: None)
    try:
        while _drain_tk_events(root.tk, ALL_EVENTS | DONT_WAIT, check_budget, deadline=deadline):
            focused = root.focus_displayof()
            if (focused is not None and focused.winfo_toplevel() is root
                    and focused.winfo_viewable() and root.grab_current() is None):
                return
            root.tk.dooneevent(ALL_EVENTS)  # The local timer wakes an otherwise idle queue.
    finally:
        try:
            root.after_cancel(wake)
        except TclError:
            pass  # An existing driver deadline may have destroyed the root.
    _content_skip_failure(root, "SKIP_HEADER_FOCUS_NOT_RESTORED", page)


def _content_skip_button(root, page, *, wait_for_focus=False):
    from shadowplayer_worker.app import display_language

    if wait_for_focus:
        _wait_for_locale_shell_focus(root, page)

    toggle, *_ = _navigation_toggle(root)
    caption = _CONTENT_SKIP_CAPTIONS[display_language.current()]
    matches = [
        item for item in toggle.master.winfo_children()
        if item.winfo_class() == "TButton" and item.winfo_name() == "skip_to_content"
    ]
    if len(matches) != 1:
        _content_skip_failure(root, "SKIP_BUTTON_NOT_UNIQUE", page)
    skip = matches[0]
    if skip.instate(("disabled",)):
        _content_skip_failure(root, "SKIP_HEADER_DISABLED", page)
    if not _caption_matches(displayed_text(skip), caption):
        _content_skip_failure(root, "SKIP_HEADER_CAPTION", page)
    left, top, width, height, _, _ = _relative_bounds(skip, toggle.master)
    toggle_left, toggle_top, toggle_width, toggle_height, _, _ = _relative_bounds(toggle, toggle.master)
    inline = (left >= toggle_left + toggle_width
              and max(top, toggle_top) < min(top + height, toggle_top + toggle_height))
    stacked = top >= toggle_top + toggle_height and left == toggle_left
    if (not _inside(skip, toggle.master) or not _inside(skip, root)
            or width < skip.winfo_reqwidth() or height < skip.winfo_reqheight()
            or not (inline or stacked)):
        _content_skip_failure(root, "SKIP_HEADER_CLIPPED", page)
    return skip, toggle


class _ContentSkipProbe:
    """Use already activated pages and a bounded allowance for the new key events."""

    def __init__(self, root, nav, check_budget):
        self.root = root
        self.nav = nav
        self.check_budget = check_budget
        self.pages = set()
        self.remaining = 2.0
        self.deadline = None

    def fail(self, code, page):
        _content_skip_failure(self.root, code, page)

    def settle(self, page):
        from _tkinter import ALL_EVENTS, DONT_WAIT

        if not _drain_tk_events(self.root.tk, ALL_EVENTS | DONT_WAIT, self.check_budget,
                                deadline=self.deadline):
            self.fail("SKIP_EVENT_DEADLINE", page)

    def key(self, control, sequence, page, *, state=0):
        if self.root.focus_displayof() is not control:
            self.fail("SKIP_KEY_SOURCE_FOCUS", page)
        control.event_generate(sequence, when="tail", state=state)
        self.settle(page)

    def check_header_tab_order(self, skip, toggle):
        root = self.root
        home = self.nav["home"]
        home.focus_set()
        self.settle("home")
        reverse = "ISO_Left_Tab" if root.tk.call("tk", "windowingsystem") == "x11" else "Tab"
        self.key(home, f"<KeyPress-{reverse}>", "home", state=0x0001)
        if root.focus_displayof() is not skip:
            self.fail("SKIP_REVERSE_TAB_ORDER", "home")
        _, expanded, collapsed, _ = _navigation_toggle(root)
        toggle.invoke()
        self.settle("home")
        _check_navigation_result(root, home, toggle, False, collapsed)
        toggle.focus_set()
        self.settle("home")
        self.key(toggle, "<KeyPress-Tab>", "home")
        if root.focus_displayof() is not skip:
            self.fail("SKIP_COLLAPSED_TAB_ORDER", "home")
        toggle.invoke()
        self.settle("home")
        _check_navigation_result(root, home, toggle, True, expanded)

    def heading(self, page):
        from shadowplayer_worker.app import display_language

        caption = display_language.text(_CONTENT_SKIP_HEADINGS[page])
        headings = [
            item for item, _ in _shell_tree(self.root, "all")
            if item.winfo_class() == "TLabel" and item.winfo_viewable() == 1
            and item.winfo_toplevel() is self.root and _caption_matches(displayed_text(item), caption)
            and str(item.cget("style")) == CONTENT_HEADING_STYLE
        ]
        if len(headings) != 1 or str(headings[0].cget("takefocus")).lower() not in ("0", "false"):
            self.fail("SKIP_HEADING_CONTRACT", page)
        return headings[0]

    def first_control(self, page, heading, *, learning_tab=None, visual=False):
        from shadowplayer_worker.app import display_language
        from shadowplayer_worker.app.training_ui import training_text

        root = self.root
        if page == "home":
            return button(heading.master.master, display_language.text("Overview"), allow_wrap=True)
        if page == "monitor":
            allow_window = button(root, _shell_caption("Allow selected window"), allow_wrap=True)
            pickers = [item for item in allow_window.master.master.winfo_children()
                       if item.winfo_class() == "TCombobox" and item.instate(("readonly", "!disabled"))]
            if len(pickers) != 1 or pickers[0].current() != -1 or pickers[0].get() != "":
                self.fail("SKIP_MONITOR_PICKER", page)
            return pickers[0]
        page_body = heading.master.master
        if page == "teach":
            return button(page_body, training_text("Start Teach", display_language.current()), allow_wrap=True)
        if page == "imitate":
            start = button(page_body, training_text("Start Imitate", display_language.current()), allow_wrap=True)
            canvas = start.master
            while canvas is not None and canvas is not page_body:
                if canvas.winfo_class() == "Canvas" and str(canvas.cget("takefocus")) == "1":
                    return canvas
                canvas = canvas.master
            self.fail("SKIP_IMITATE_VIEWPORT", page)
        if page == "ai_assist":
            return check_ai_coming_soon(root)
        if visual:
            projects = [item for item in widgets(learning_tab) if item.winfo_class() == "TCombobox"
                        and item.instate(("readonly", "!disabled"))]
            if len(projects) != 1:
                self.fail("SKIP_VISUAL_PROJECT_PICKER", page)
            return projects[0]
        return button(learning_tab, display_language.text("Privacy & local file use…"), allow_wrap=True)

    def check_route(self, page, skip, *, learning_tab=None, visual=False):
        root = self.root
        try:
            heading = self.heading(page)
            first = self.first_control(page, heading, learning_tab=learning_tab, visual=visual)
        except ShellCheckFailure:
            raise
        except AssertionError:
            self.fail("SKIP_FIRST_CONTROL_NOT_UNIQUE", page)
        if (not first.winfo_viewable() or str(first.cget("state")) == "disabled"
                or first.winfo_toplevel() is not root):
            self.fail("SKIP_FIRST_CONTROL_UNAVAILABLE", page)
        skip.focus_set()
        self.settle(page)
        if root.focus_displayof() is not skip:
            self.fail("SKIP_BUTTON_FOCUS", page)
        for event in ("<KeyPress-space>", "<KeyRelease-space>"):
            skip.event_generate(event, when="tail")
        self.settle(page)
        if root.focus_displayof() is not heading or _clipped_action_bounds(root, heading) is not None:
            self.fail("SKIP_HEADING_FOCUS", page)
        self.key(heading, "<KeyPress-Tab>", page)
        _check_content_skip_first_focus(root, page, heading, first, visual=visual)
        if page == "monitor":
            if first.current() != -1 or first.get() != "":
                self.fail("SKIP_MONITOR_PICKER_CHANGED", page)
            heading.focus_set()
            self.settle(page)
            self.key(heading, "<KeyPress-Escape>", page)
            if first.current() != -1 or first.get() != "":
                self.fail("SKIP_MONITOR_ESCAPE_CHANGED_SOURCE", page)
            from shadowplayer_worker.app import display_language

            message = display_language.text("Escape stopped preview and cleared the selected scope.")
            if not any(item.winfo_class() == "TLabel" and item.winfo_viewable()
                       and displayed_text(item) == message for item in widgets(root)):
                self.fail("SKIP_MONITOR_ESCAPE_NOT_HANDLED", page)

    def check(self, page):
        from tkinter import TclError, filedialog, messagebox
        from unittest.mock import patch
        from shadowplayer_worker.app import display_language
        from shadowplayer_worker.practice.visual_play import EmbeddedPlayController

        if page in self.pages:
            return
        root = self.root
        before = root.focus_displayof()
        dialogs = {item for item in root.winfo_children() if item.winfo_toplevel() is item}
        started = time.monotonic()
        self.deadline = started + self.remaining
        try:
            skip, toggle = _content_skip_button(root, page)
            with (
                patch.object(filedialog.Open, "show", return_value="") as open_file,
                patch.object(filedialog.SaveAs, "show", return_value="") as save_file,
                patch.object(filedialog.Directory, "show", return_value="") as open_folder,
                patch.object(messagebox.Message, "show", return_value="cancel") as message,
                patch.object(EmbeddedPlayController, "start", autospec=True, return_value=False) as start_round,
            ):
                if page == "home":
                    self.check_header_tab_order(skip, toggle)
                if page == "learning_data":
                    page_body = self.heading(page).master.master
                    caption = display_language.text("Visual teaching projects")
                    visual_tabs = [
                        (book, tab) for book in widgets(page_body) if book.winfo_class() == "TNotebook"
                        for tab in book.tabs() if _caption_matches(book.tab(tab, "text"), caption)
                    ]
                    if len(visual_tabs) != 1:
                        self.fail("SKIP_VISUAL_TAB_NOT_UNIQUE", page)
                    book, visual_tab = visual_tabs[0]
                    workspace_tab = book.select()
                    if not workspace_tab or workspace_tab == visual_tab:
                        self.fail("SKIP_WORKSPACE_TAB_NOT_SELECTED", page)
                    self.check_route(page, skip, learning_tab=root.nametowidget(workspace_tab))
                    if book.select() != workspace_tab:
                        self.fail("SKIP_CHANGED_LEARNING_TAB", page)
                    try:
                        book.select(visual_tab)
                        self.settle(page)
                        self.check_route(page, skip, learning_tab=root.nametowidget(visual_tab), visual=True)
                        if book.select() != visual_tab:
                            self.fail("SKIP_CHANGED_LEARNING_TAB", page)
                    finally:
                        # Preserve the route failure if teardown has already destroyed the notebook.
                        failed = sys.exc_info()[0] is not None
                        try:
                            book.select(workspace_tab)
                        except TclError:
                            if not failed:
                                raise
                        if not failed:
                            self.settle(page)
                else:
                    self.check_route(page, skip)
                if any(mock.called for mock in (open_file, save_file, open_folder, message, start_round)):
                    self.fail("SKIP_ACTIVATED_CONTROL", page)
            if ({item for item in root.winfo_children() if item.winfo_toplevel() is item} != dialogs
                    or root.grab_current() is not None):
                self.fail("SKIP_OPENED_DIALOG", page)
            selected = tuple(key for key, item in self.nav.items() if str(item.cget("style")) == SELECTED_STYLE)
            if selected != (page,):
                self.fail("SKIP_CHANGED_PAGE", page)
            if before is not None and before.winfo_toplevel() is root and before.winfo_viewable():
                before.focus_set()
                self.settle(page)
            self.pages.add(page)
        finally:
            self.remaining -= time.monotonic() - started


def check_home_steps(root, labels, step_labels=HOME_STEPS, *, check_skip_budget=None):
    from tkinter import filedialog
    from unittest.mock import patch
    from shadowplayer_worker.practice.visual_play import EmbeddedPlayController

    if check_skip_budget is None:
        def check_skip_budget():
            pass

    nav = _navigation_pages(root, labels)
    open_navigation(root, nav["home"])
    reveal(root, nav["home"], target="HOME_NAV")
    nav["home"].invoke()
    root.update()
    _check_home_navigation_keys(root, nav)
    skip_probe = _ContentSkipProbe(root, nav, check_skip_budget)
    skip_probe.check("home")
    for step, destination, target_code in zip(
        step_labels, ("teach", "imitate", "learning_data"),
        ("HOME_TEACH", "HOME_IMITATE", "HOME_LEARNING_DATA"), strict=True,
    ):
        try:
            target = button(root, _shell_caption(step), allow_wrap=True)
        except AssertionError:
            raise ShellCheckFailure(
                "SHELL_NAVIGATION", "HOME_STEP_NOT_UNIQUE", root, target=target_code,
            ) from None
        reveal(root, target, target=target_code)
        dialogs = {item for item in root.winfo_children() if item.winfo_toplevel() is item}
        with (
            patch.object(filedialog.Open, "show", return_value="") as open_file,
            patch.object(EmbeddedPlayController, "start", autospec=True, return_value=False) as start_round,
        ):
            target.invoke()
            root.update()
            if open_file.called or start_round.called:
                _content_skip_failure(root, "HOME_STEP_ACTIVATED_CONTROL", destination)
        if {item for item in root.winfo_children() if item.winfo_toplevel() is item} != dialogs:
            _content_skip_failure(root, "HOME_STEP_OPENED_DIALOG", destination)
        nav = _navigation_pages(root, labels)
        if str(nav[destination].cget("style")) != SELECTED_STYLE:
            raise ShellCheckFailure(
                "SHELL_NAVIGATION", "HOME_STEP_DESTINATION", root, target=target_code,
            )
        if destination == "learning_data":
            load_buttons = [item for item in widgets(root) if item.winfo_name() == "learning_load_zip"]
            if len(load_buttons) != 1 or root.focus_displayof() is load_buttons[0]:
                _content_skip_failure(root, "HOME_STEP_UNEXPECTED_LOAD_FOCUS", destination)
        skip_probe.check(destination)
        open_navigation(root, nav["home"])
        reveal(root, nav["home"], target="HOME_NAV")
        nav["home"].invoke()
        root.update()
    if str(_navigation_pages(root, labels)["home"].cget("style")) != SELECTED_STYLE:
        raise ShellCheckFailure("SHELL_NAVIGATION", "HOME_NOT_RESTORED", root)
    _check_empty_state_actions(root, labels, check_skip=skip_probe.check)
    if skip_probe.pages != set(_CONTENT_SKIP_HEADINGS):
        _content_skip_failure(root, "SKIP_PAGES_INCOMPLETE", "home")
    root._hosted_content_skip_verified = True


# OpenAI-Codex_SourceCode03: inspect the default AI page without enabling provider controls.
def check_ai_coming_soon(root, code=None):
    from shadowplayer_worker.app import display_language

    code = display_language.current() if code is None else code
    if code != display_language.current():
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "AI_LANGUAGE_NOT_CURRENT", root)
    panels = [item for item in widgets(root) if item.winfo_name() == "ai_coming_soon"
              and item.winfo_viewable() == 1 and item.winfo_toplevel() is root]
    if len(panels) != 1:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "AI_COMING_SOON_NOT_UNIQUE", root)
    heading_caption = display_language.text("AI assist", code)
    headings = [item for item in widgets(root) if item.winfo_class() == "TLabel"
                and item.winfo_toplevel() is root and item.winfo_viewable() == 1
                and str(item.cget("style")) == CONTENT_HEADING_STYLE
                and _caption_matches(displayed_text(item), heading_caption)]
    if len(headings) != 1:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "AI_HEADING_NOT_UNIQUE", root)
    header_labels = [item for item in headings[0].master.winfo_children()
                     if item.winfo_class() in ("Label", "TLabel") and item.winfo_viewable() == 1]
    if header_labels != headings:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "AI_DUPLICATE_SUBTITLE", root)
    for source in (
        "Coming soon",
        "AI assist is optional. Teach, Imitate and Learning data work without a local or cloud AI model.",
    ):
        caption = display_language.text(source, code)
        if not caption or (code.startswith("zh-") and caption == source):
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "AI_TRANSLATION_MISSING", root)
        labels = [item for item in widgets(panels[0]) if item.winfo_class() in ("Label", "TLabel")
                  and item.winfo_toplevel() is root and item.winfo_viewable() == 1
                  and _caption_matches(displayed_text(item), caption)]
        if len(labels) != 1:
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "AI_COPY_NOT_UNIQUE", root)
    caption = display_language.text("Open Teach", code)
    if not caption or (code.startswith("zh-") and caption == "Open Teach"):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "AI_TRANSLATION_MISSING", root)
    actions = [item for item in widgets(root) if item.winfo_name() == "ai_coming_soon_teach"]
    if (len(actions) != 1 or actions[0].winfo_class() != "TButton"
            or actions[0].winfo_toplevel() is not root or actions[0].winfo_viewable() != 1
            or actions[0].instate(("disabled",))
            or not _caption_matches(displayed_text(actions[0]), caption)):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "AI_TEACH_ACTION_UNAVAILABLE", root)
    check_no_ai_controls(root, code)
    return actions[0]


def check_no_ai_controls(root, code=None):
    from shadowplayer_worker.app import display_language

    code = display_language.current() if code is None else code
    names = {"monitor_configure_ai", "historical_configure_ai", "ai_provider", "ai_provider_dialog",
             "ai_model", "ai_endpoint", "ai_api_key", "ai_open_game_monitor", "ai_open_mask_tools"}
    captions = tuple(display_language.text(source, code) for source in (
        "Configure AI…", "AI review selected scope…", "Read selected region (vision)…",
        "Accept training label…", "Reject suggestion…",
        "I reviewed this selected image and its blacked-out exclusions; allow one vision request",
        "Reviewed selected image and blacked-out exclusions; allow one vision request",
        "Review selected row with local AI…", "Adopt suggestion for comparison…", "Reject suggestion",
    ))
    for item in widgets(root):
        if item.winfo_viewable() != 1:
            continue
        if item.winfo_name() == "ai_provider_dialog":
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "AI_CONTROL_VISIBLE", root)
        if item.winfo_toplevel() is not root:
            continue
        if item.winfo_name() in names:
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "AI_CONTROL_VISIBLE", root)
        if item.winfo_class() in ("Button", "TButton", "Checkbutton", "TCheckbutton") and any(
                _caption_matches(displayed_text(item), caption) for caption in captions):
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "AI_CONTROL_VISIBLE", root)


def _focus_ai_soon_action(root):
    action = check_ai_coming_soon(root)
    try:
        _tab_traversal(root, stop_at=action)
    except AssertionError:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "ACTION_NOT_REACHED_BY_TAB", root,
                                target="ai_coming_soon_teach") from None
    if (failure := _empty_state_action_focus_failure(root, action, "ai_coming_soon_teach")) is not None:
        raise failure
    return action


def _check_ai_soon_narrow(root):
    original_size = (root.winfo_width(), root.winfo_height())
    original_geometry = root.geometry()
    original_focus = root.focus_get()
    dialogs = {item for item in root.winfo_children() if item.winfo_toplevel() is item}
    try:
        _resize(root, 720, 540)
        _focus_ai_soon_action(root)
        if {item for item in root.winfo_children() if item.winfo_toplevel() is item} != dialogs:
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "AI_TAB_OPENED_DIALOG", root)
    finally:
        _resize(root, *original_size, geometry=original_geometry)
        if original_focus is not None and original_focus.winfo_viewable():
            original_focus.focus_set()
            _layout_update(root)


# OpenAI-Codex_SourceCode01
def _empty_state_action(root, name, label):
    matches = [item for item in widgets(root) if item.winfo_name() == name]
    if len(matches) != 1:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "ACTION_NOT_UNIQUE", root, target=name)
    control = matches[0]
    if (control.winfo_class() != "TButton" or control.winfo_toplevel() is not root
            or not _caption_matches(displayed_text(control), _shell_caption(label))
            or control.winfo_viewable() != 1 or control.instate(("disabled",))):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "ACTION_NOT_AVAILABLE", root, target=name)
    return control


# OpenAI-Codex_SourceCode02
def _focus_empty_state_action(root, name, label):
    control = _empty_state_action(root, name, label)
    try:
        _tab_traversal(root, stop_at=control)
    except AssertionError:
        return control, ShellCheckFailure("SHELL_EMPTY_STATE", "ACTION_NOT_REACHED_BY_TAB", root, target=name)
    return control, _empty_state_action_focus_failure(root, control, name)


def _clipped_action_ancestor(root, control):
    # Observe the application's focus scrolling. Do not reposition the page in this check.
    ancestor = control.master
    while ancestor is not None:
        inset = _canvas_inset(ancestor) if ancestor.winfo_class() == "Canvas" else 0
        if not _inside(control, ancestor, inset=inset):
            return ancestor, (*_relative_bounds(control, ancestor), inset)
        if ancestor is root:
            break
        ancestor = ancestor.master
    return None


def _clipped_action_bounds(root, control):
    clipped = _clipped_action_ancestor(root, control)
    return clipped[1] if clipped is not None else None


# OpenAI-Codex_SourceCode05: report the actual focus and the expected control's clipping independently.
def _check_content_skip_first_focus(root, page, heading, target, *, visual):
    from tkinter import TclError

    route = "other"
    if page == "learning_data":
        route = "visual" if visual else "workspace"

    try:
        focused = root.focus_displayof()
    except (KeyError, TclError):
        focus = "unknown"
    else:
        if focused is target:
            focus = "target"
        elif focused is heading:
            focus = "heading"
        elif focused is None:
            focus = "none"
        else:
            focus = "other"

    try:
        clipped = _clipped_action_ancestor(root, target)
        # Match the shell: a one-pixel edge is not a usable focus rectangle.
        # OpenAI-Codex_SourceCode05
        degenerate = min(target.winfo_width(), target.winfo_height()) <= 1
        if focus == "target" and clipped is None and not degenerate:
            return
        if clipped is None:
            clipping, blocker = "clear", "none"
            bounds = (*_relative_bounds(target, root), 0)
        else:
            ancestor, bounds = clipped
            clipping = "clipped" if target.winfo_viewable() and ancestor.winfo_viewable() else "unmapped"
            kind = ancestor.winfo_class()
            if ancestor is root:
                blocker = "root"
            elif kind == "Canvas":
                blocker = "canvas"
            elif kind == "TNotebook":
                blocker = "notebook"
            elif ancestor.master is not None and ancestor.master.winfo_class() == "TNotebook":
                blocker = "notebook_pane"
            else:
                blocker = "container"
        if degenerate and clipping != "unmapped":
            clipping = "degenerate"
    except TclError:
        clipping, blocker = "unknown", "unknown"
        bounds = (0, 0, 0, 0, 0, 0, 0)

    x, y, width, height, ancestor_width, ancestor_height, inset = bounds
    print(
        f"CONTENT_SKIP_FIRST_CONTROL_DIAGNOSTIC route={route} focus={focus} "
        f"clipping={clipping} blocker={blocker} target_xywh={x},{y},{width},{height} "
        f"ancestor_wh={ancestor_width},{ancestor_height} inset={inset}",
        flush=True,
    )
    _content_skip_failure(root, "SKIP_FIRST_CONTROL_FOCUS", page)


def _empty_state_action_focus_failure(root, control, name):
    # The caller raises at its own line so both hosted drivers can locate the failed action.
    if root.focus_get() is not control:
        return ShellCheckFailure("SHELL_EMPTY_STATE", "ACTION_FOCUS_MISMATCH", root, target=name)
    if (bounds := _clipped_action_bounds(root, control)) is not None:
        return ShellCheckFailure("SHELL_EMPTY_STATE", "ACTION_CLIPPED", root, target=name, geometry=bounds)
    return None


def _wait_for_teach_guide_focus(root, control):
    """Let Tk deliver the pending focus, map and scroll events within the existing driver phase."""
    from _tkinter import ALL_EVENTS, DONT_WAIT
    from tkinter import TclError

    wait_ms = 500
    deadline = time.monotonic() + wait_ms / 1000
    expired = False

    def expire():
        nonlocal expired
        expired = True

    timer = root.after(wait_ms, expire)
    try:
        while not expired and time.monotonic() < deadline:
            if root.tk.dooneevent(ALL_EVENTS | DONT_WAIT):
                continue
            if control.winfo_exists() != 1:
                return False
            # Require a settled queue as well as the application's actual input focus.
            if (str(root.tk.call("focus", "-displayof", root)) == str(control)
                    and control.winfo_ismapped() == 1 and control.winfo_viewable() == 1
                    and str(control.cget("state")) == "normal"
                    and _clipped_action_bounds(root, control) is None):
                return not expired and time.monotonic() < deadline
            if not expired and time.monotonic() < deadline:
                root.tk.dooneevent(ALL_EVENTS)  # The Tk timer wakes an otherwise idle queue.
        return False
    finally:
        if not expired:
            try:
                root.after_cancel(timer)
            except TclError:
                pass  # The hosted root may already have been destroyed.


def _teach_guide_focus_failure(root, control, nav_button, nav_toggle, target):
    focused = str(root.tk.call("focus", "-displayof", root))
    anchor = nav_button if nav_button.winfo_viewable() == 1 else nav_toggle
    mapped = control.winfo_ismapped() == 1
    viewable = control.winfo_viewable() == 1
    if focused == str(control):
        focus_kind = "TARGET"
        bounds = _clipped_action_bounds(root, control)
        if not mapped or not viewable:
            code = "TEACH_GUIDE_START_NOT_VIEWABLE"
        else:
            code = "TEACH_GUIDE_START_CLIPPED" if bounds is not None else "TEACH_GUIDE_START_UNSETTLED"
    else:
        if not focused:
            focus_kind = "NONE"
        else:
            focus_kind = "NAVIGATION" if focused == str(anchor) else "OTHER"
        code = "TEACH_GUIDE_START_FOCUS_MISMATCH"
    outcome = getattr(root, "_shadowplayer_guide_outcome", None)
    if type(outcome) is not str or outcome not in _TEACH_GUIDE_OUTCOMES:
        outcome = "UNAVAILABLE"
    print(
        f"SHELL_TEACH_GUIDE_FOCUS_FAILED code={code} focus={focus_kind} "
        f"target_mapped={int(mapped)} target_viewable={int(viewable)} guide_outcome={outcome}",
        flush=True,
    )
    return ShellCheckFailure("SHELL_EMPTY_STATE", code, root, target=target)


def _check_empty_state_actions(root, labels, *, check_skip=None):
    """Use the shared startup route while there is no capture scope or demonstration."""
    from unittest.mock import patch

    from shadowplayer_worker.app import display_language, monitor_ui
    from shadowplayer_worker.app.training_ui import training_text
    from shadowplayer_worker.practice.visual_play import EmbeddedPlayController

    nav = _navigation_pages(root, labels)
    code = display_language.current()

    def require_page(page, target):
        if str(_navigation_pages(root, labels)[page].cget("style")) != SELECTED_STYLE:
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "DESTINATION_NOT_SELECTED", root, target=target)

    def activate(page):
        open_navigation(root, nav[page])
        reveal(root, nav[page], target="NAVIGATION")
        nav[page].invoke()
        root.update()
        require_page(page, "NAVIGATION")

    root.focus_force()  # Only the hosted test's own Tk window.
    # OpenAI-Codex_SourceCode05: the empty Home action must remain the Teach entry.
    activate("home")
    try:
        home_action = visible_home_primary_action(root, "Try Signal Catch")
    except AssertionError:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "HOME_INITIAL_ACTION_NOT_UNIQUE", root) from None
    if home_action.winfo_toplevel() is not root or not home_action.instate(("!disabled",)):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "HOME_INITIAL_ACTION_UNAVAILABLE", root)
    activate("ai_assist")
    action = check_ai_coming_soon(root, code)
    if check_skip is not None:
        check_skip("ai_assist")
    _check_ai_soon_narrow(root)
    action = _focus_ai_soon_action(root)
    dialogs_before_ai = {item for item in root.winfo_children() if item.winfo_toplevel() is item}
    with patch.object(EmbeddedPlayController, "start", autospec=True, return_value=False) as start_round:
        action.invoke()
        root.update()
        if start_round.call_count:
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "AI_TEACH_STARTED_ROUND", root)
    require_page("teach", "ai_coming_soon_teach")
    if {item for item in root.winfo_children() if item.winfo_toplevel() is item} != dialogs_before_ai:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "AI_TEACH_OPENED_DIALOG", root)
    activate("monitor")
    check_no_ai_controls(root, code)

    try:
        start_preview = button(root, _shell_caption("Start preview"), allow_wrap=True)
        pause_preview = button(start_preview.master, _shell_caption("Pause"), direct=True, allow_wrap=True)
        stop_preview = button(
            start_preview.master, _shell_caption("Stop and revoke"), direct=True, allow_wrap=True,
        )
    except AssertionError:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_PREVIEW_CONTROLS_NOT_UNIQUE", root) from None
    if any(control.winfo_viewable() != 1 or not control.instate(("disabled",))
           for control in (start_preview, pause_preview, stop_preview)):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "UNAUTHORIZED_PREVIEW_CONTROL_ENABLED", root)
    monitor_center = start_preview.master.master
    preview = [item for item in monitor_center.winfo_children() if item.winfo_class() == "Canvas"]
    unauthorized_copy = monitor_ui.text("none", code)
    if (len(preview) != 1 or any(preview[0].type(item) == "image" for item in preview[0].find_all())
            or not any(item.winfo_class() in ("Label", "TLabel") and item.winfo_viewable() == 1
                       and displayed_text(item) == unauthorized_copy for item in widgets(monitor_center))):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_SCOPE_NOT_EMPTY", root)

    # OpenAI-Codex_SourceCode05: use the existing authorization panel and observe the App handoff.
    try:
        allow_window = button(monitor_center.master, _shell_caption("Allow selected window"), allow_wrap=True)
    except AssertionError:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_AUTHORIZATION_CONTROL_NOT_UNIQUE", root) from None
    pickers = [item for item in allow_window.master.master.winfo_children() if item.winfo_class() == "TCombobox"]
    if len(pickers) != 1:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_SOURCE_PICKER_NOT_UNIQUE", root)
    picker, = pickers
    if not picker.instate(("readonly", "!disabled")) or picker.current() != -1 or picker.get() != "":
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_SOURCE_PICKER_NOT_READONLY_EMPTY", root)
    # OpenAI-Codex_SourceCode03: use the real content-skip route before inspecting focus.
    skip, _ = _content_skip_button(root, "monitor")
    reveal(root, skip, focus=True, target="MONITOR_SOURCE_PICKER")
    if root.focus_displayof() is not skip:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_SKIP_FOCUS_MISSING", root)
    for event in ("<KeyPress-space>", "<KeyRelease-space>"):
        skip.event_generate(event, when="tail")
    _layout_update(root)
    heading_caption = display_language.text(_CONTENT_SKIP_HEADINGS["monitor"], code)
    headings = [item for item, _ in _shell_tree(root, "all")
                if item.winfo_class() == "TLabel" and item.winfo_toplevel() is root
                and item.winfo_viewable() == 1 and str(item.cget("style")) == CONTENT_HEADING_STYLE
                and _caption_matches(displayed_text(item), heading_caption)]
    if (len(headings) != 1 or root.focus_displayof() is not headings[0]
            or _clipped_action_bounds(root, headings[0]) is not None):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_SKIP_HEADING_FOCUS", root)
    headings[0].event_generate("<KeyPress-Tab>", when="tail")
    _layout_update(root)
    if (focus_failure := _empty_state_action_focus_failure(root, picker, "MONITOR_SOURCE_PICKER")) is not None:
        raise focus_failure

    # OpenAI-Codex_SourceCode03: check the remaining non-AI Monitor control.
    check_no_ai_controls(root, code)
    _check_narrow_monitor_toolbar(root, preview[0])
    require_page("monitor", "MONITOR_PREVIEW")
    if (any(not control.instate(("disabled",)) for control in (start_preview, pause_preview, stop_preview))
            or any(preview[0].type(item) == "image" for item in preview[0].find_all())):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_TAB_CHANGED_CAPTURE_SCOPE", root)
    if check_skip is not None:
        check_skip("monitor")

    activate("learning_data")
    check_no_ai_controls(root, code)
    # Start the next Tab walk from the selected page's navigation button.
    reveal(root, nav["learning_data"], focus=True, target="LEARNING_NAV")
    target = "learning_open_teach"
    teach_action, focus_failure = _focus_empty_state_action(root, target, "Open Teach")
    if focus_failure is not None:
        raise focus_failure
    no_samples = "No samples are stored. Start Teach to record a new in-app Signal Catch demonstration."
    summaries = [
        item for item in teach_action.master.winfo_children()
        if item.winfo_class() == "TLabel" and item.winfo_viewable() == 1 and displayed_text(item) == no_samples
    ]
    if len(summaries) != 1:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "TEACH_GUIDE_EMPTY_SUMMARY_MISSING", root, target=target)
    dialogs_before_guide = {item for item in root.winfo_children() if item.winfo_toplevel() is item}

    # OpenAI-Codex_SourceCode05: resolve the hidden Teach control before invoking the guide.
    teach_title = display_language.text("Teach · Signal Catch", code)
    titles = [
        item for item, _kind in _shell_tree(root, "all")
        if item.winfo_class() == "TLabel" and item.winfo_toplevel() is root
        and str(item.cget("style")) == CONTENT_HEADING_STYLE
        and _caption_matches(displayed_text(item), teach_title)
    ]
    start_caption = training_text("Start Teach", code)
    if len(titles) != 1:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "TEACH_GUIDE_PAGE_NOT_UNIQUE", root, target=target)
    teach_panel = titles[0].master.master
    try:
        start_teach = button(teach_panel, start_caption, allow_wrap=True)
    except AssertionError:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "TEACH_GUIDE_START_NOT_UNIQUE", root, target=target) from None
    if (start_teach.winfo_class() != "Button" or start_teach.winfo_toplevel() is not root
            or teach_panel.winfo_viewable() != 0 or start_teach.winfo_viewable() != 0):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "TEACH_GUIDE_START_NOT_HIDDEN", root, target=target)

    nav_toggle, *_ = _navigation_toggle(root)
    # OpenAI-Codex_SourceCode02: observe the application's focus handoff without activating Teach.
    with patch.object(EmbeddedPlayController, "start", autospec=True, return_value=False) as start_round:
        teach_action.invoke()
        guide_settled = _wait_for_teach_guide_focus(root, start_teach)
        if start_round.call_count:
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "TEACH_GUIDE_STARTED_ROUND", root, target=target)
    require_page("teach", target)
    try:
        observed_start = button(root, start_caption, allow_wrap=True)
    except AssertionError:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "TEACH_GUIDE_START_NOT_UNIQUE", root, target=target) from None
    if observed_start is not start_teach:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "TEACH_GUIDE_START_REPLACED", root, target=target)
    if (start_teach.winfo_class() != "Button" or start_teach.winfo_toplevel() is not root
            or str(start_teach.cget("state")) != "normal"):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "TEACH_GUIDE_START_NOT_AVAILABLE", root, target=target)
    if (not guide_settled or root.focus_get() is not start_teach or start_teach.winfo_ismapped() != 1
            or start_teach.winfo_viewable() != 1 or _clipped_action_bounds(root, start_teach) is not None):
        raise _teach_guide_focus_failure(root, start_teach, nav["teach"], nav_toggle, target)
    if {item for item in root.winfo_children() if item.winfo_toplevel() is item} != dialogs_before_guide:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "TEACH_GUIDE_OPENED_DIALOG", root, target=target)
    if displayed_text(summaries[0]) != no_samples:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "TEACH_GUIDE_CHANGED_LEARNING_DATA", root, target=target)
    if (picker.current() != -1 or picker.get() != ""
            or any(not control.instate(("disabled",)) for control in (start_preview, pause_preview, stop_preview))
            or any(preview[0].type(item) == "image" for item in preview[0].find_all())):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "TEACH_GUIDE_CHANGED_CAPTURE_SCOPE", root, target=target)

    idle_caption = training_text("Ready to choose a Teach round on the in-app canvas.", code)
    idle_labels = [item for item in widgets(root) if item.winfo_class() in ("Label", "TLabel")
                   and item.winfo_viewable() == 1 and displayed_text(item) == idle_caption]
    if len(idle_labels) != 1:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "TEACH_NOT_IDLE", root, target="learning_open_teach")
    activate("home")
    if root.focus_get() is not nav["home"]:
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "HOME_FOCUS_NOT_RESTORED", root)


# OpenAI-Codex_SourceCode01
# OpenAI-Codex_SourceCode03: preserve the Monitor's non-AI keyboard scrolling check.
def _check_narrow_monitor_toolbar(root, preview):
    from shadowplayer_worker.app import display_language

    name = "monitor_auto_follow"
    caption = display_language.text("Auto-follow log (clear to scroll manually)")
    matches = [item for item in widgets(root) if item.winfo_class() == "TCheckbutton"
               and item.winfo_toplevel() is root and item.winfo_viewable() == 1
               and _caption_matches(displayed_text(item), caption)]
    if len(matches) != 1 or matches[0].instate(("disabled",)):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_AUTO_FOLLOW_UNAVAILABLE", root, target=name)
    control = matches[0]
    selected = control.instate(("selected",))
    viewport = control.master
    while viewport is not None and viewport.winfo_class() != "Canvas":
        viewport = viewport.master
    if (viewport is None or viewport.winfo_toplevel() is not root
            or not any(item is preview for item in widgets(viewport))):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_TOOLBAR_VIEWPORT_MISMATCH", root, target=name)

    # Only the screen locator has no selector. The AI locator must remain unmounted.
    locator_caption = display_language.text("Locate a result on the frame")
    review_caption = display_language.text("AI REVIEW")
    for item in widgets(viewport):
        if item.winfo_toplevel() is not root or item.winfo_viewable() != 1:
            continue
        if item.winfo_class() in ("Label", "TLabel") and _caption_matches(displayed_text(item), review_caption):
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_AI_REVIEW_VISIBLE", root, target=name)
        if (item.winfo_class() == "TLabelframe"
                and _caption_matches(str(item.cget("text")), locator_caption)
                and any(child.winfo_class() == "TCombobox" for child in item.winfo_children())):
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_AI_LOCATOR_VISIBLE", root, target=name)

    original_size = (root.winfo_width(), root.winfo_height())
    original_geometry = root.geometry()
    original_focus = root.focus_get()
    original_view = (viewport.xview()[0], viewport.yview()[0])
    original_dialogs = {item for item in root.winfo_children() if item.winfo_toplevel() is item}
    try:
        _resize(root, 720, 540)
        preceding = control.tk_focusPrev()
        if preceding is None or preceding is control or preceding.winfo_toplevel() is not root:
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_TOOLBAR_TAB_START_MISSING", root, target=name)
        preceding.focus_set()
        _layout_update(root)
        viewport.xview_moveto(0.0)
        _layout_update(root)
        bounds = _relative_bounds(control, viewport)
        inset = _canvas_inset(viewport)
        # The Monitor grid has a minimum width. Check its actual canvas extent at this size.
        if bounds[4] != viewport.winfo_width() or viewport.xview()[1] >= 1.0:
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_TOOLBAR_NO_HORIZONTAL_OVERFLOW", root, target=name)
        if (root.focus_get() is not preceding or viewport.xview()[0] != 0.0
                or bounds[0] < inset or bounds[0] + bounds[2] <= bounds[4] - inset):
            raise ShellCheckFailure(
                "SHELL_EMPTY_STATE", "MONITOR_TOOLBAR_NOT_OFFSCREEN_AT_LEFT_EDGE",
                root, target=name, geometry=bounds,
            )
        preceding.event_generate("<KeyPress-Tab>", when="tail")
        _layout_update(root)
        if (failure := _empty_state_action_focus_failure(root, control, name)) is not None:
            raise failure
        if viewport.xview()[0] <= 0.0:
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_TOOLBAR_DID_NOT_SCROLL", root, target=name)
        if {item for item in root.winfo_children() if item.winfo_toplevel() is item} != original_dialogs:
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_TAB_OPENED_DIALOG", root, target=name)
        if control.instate(("selected",)) != selected:
            raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_AUTO_FOLLOW_CHANGED", root, target=name)
    finally:
        _resize(root, *original_size, geometry=original_geometry)
        if original_focus is not None and original_focus.winfo_viewable():
            original_focus.focus_set()
            _layout_update(root)
        viewport.xview_moveto(original_view[0])
        viewport.yview_moveto(original_view[1])
        _layout_update(root)
    if (root.focus_get() is not original_focus or control.instate(("selected",)) != selected
            or abs(viewport.xview()[0] - original_view[0]) > 0.01
            or abs(viewport.yview()[0] - original_view[1]) > 0.01):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", "MONITOR_TOOLBAR_STATE_NOT_RESTORED", root, target=name)

# OpenAI-Codex_SourceCode05
def _picker_narrow_controls_code(locale, control, reason, geometry):
    """Fit fixed identifiers and host-relative integers into the existing 64-character code."""
    base = "SEARCH_PICKER_NARROW_CONTROLS"
    locale_id = {"en-US": "ENUS", "en-GB": "ENGB", "zh-HK": "ZHHK", "zh-TW": "ZHTW", "zh-CN": "ZHCN"}.get(locale)
    control_id = {"Coordinates": "CO", "Search here": "GO", "Cancel": "CA"}.get(control)
    if locale_id is None or control_id is None or reason not in ("V", "H", "R", "T"):
        return base
    classified = f"{base}_{locale_id}{control_id}{reason}"
    # Geometry is x, y, width, height, host width and host height. N is a negative offset.
    if (len(geometry) != 6 or any(type(value) is not int or not -999 <= value <= 999 for value in geometry)
            or any(value < 0 for value in geometry[2:])):
        return classified
    encoded = tuple(str(value) if value >= 0 else f"N{-value}" for value in geometry)
    return "_".join((classified, *encoded))




# OpenAI-Codex_SourceCode05: each synthetic picker scenario has one bounded window.
class _SearchPickerBudget:
    _NEXT_SCENARIO = {
        "LOCALES": "GUIDE_DRAG",
        "GUIDE_DRAG": "EXPIRY",
        "EXPIRY": "CLICK",
        "CLICK": "TEARDOWN",
    }

    def __init__(self, root, check_budget, *, clock=time.monotonic):
        self._root = root
        self._check_budget = check_budget
        self._clock = clock
        now = clock()
        self._absolute_deadline = now + 2.5
        self._scenario = "LOCALES"
        self.deadline = now + 0.75

    def _fail(self, now):
        reason = "TOTAL_DEADLINE" if now >= self._absolute_deadline else "DEADLINE"
        raise ShellCheckFailure(
            "MONITOR", f"SEARCH_PICKER_{reason}_{self._scenario}", self._root,
            target="SEARCH_PICKER",
        )

    def check(self):
        self._check_budget()
        now = self._clock()
        if now >= self.deadline:
            self._fail(now)
        return now

    def enter(self, scenario):
        if scenario != self._NEXT_SCENARIO.get(self._scenario) or scenario is None:
            raise ValueError("Unexpected search picker scenario")
        now = self.check()
        self._scenario = scenario
        self.deadline = min(now + 0.75, self._absolute_deadline)

    def drain(self, flags):
        if not _drain_tk_events(
            self._root.tk, flags, self.check, deadline=self.deadline, clock=self._clock,
        ):
            self._fail(self._clock())


# OpenAI-Codex_SourceCode05
def check_search_area_picker(root, *, check_budget=lambda: None):
    """Exercise the real picker on one synthetic frame in the verified Monitor root."""
    from _tkinter import ALL_EVENTS, DONT_WAIT
    from contextlib import closing
    from tkinter import TclError, ttk
    from weakref import ref

    from PIL import Image
    from shadowplayer_worker.app import display_language
    from shadowplayer_worker.app.search_area_picker import SearchAreaPicker

    budget = _SearchPickerBudget(root, check_budget)
    frame_size = (256, 160)
    masks = ((8, 8, 24, 24),)
    selected_area = (40, 32, 56, 48)
    help_text = "Drag over the preview to look here once. Your teaching area stays the same."
    invalid_text = "Choose an area at least 16 pixels wide and high, outside the masks."
    results = []
    ticket_current = True

    def require(condition, code):
        if not condition:
            raise ShellCheckFailure("MONITOR", code, root, target="SEARCH_PICKER")

    def drain():
        budget.drain(ALL_EVENTS | DONT_WAIT)

    def focus_owned():
        focused = root.focus_displayof()
        return (focused is not None and focused.winfo_toplevel() is root
                and root.grab_current() is None)

    def current():
        return ticket_current and focus_owned()

    def record(kind, bounds=None):
        # Observe the real owner inside the callback, after the picker has destroyed its view.
        results.append((kind, bounds, focus_owned(), current(), not host.winfo_children()))

    def tcl_names(*args):
        return {str(name) for name in root.tk.splitlist(root.tk.call(*args))}

    def control(panel, caption):
        matches = [
            widget for widget in widgets(panel)
            if widget.winfo_class() == "TButton" and displayed_text(widget) == caption
        ]
        require(len(matches) == 1, "SEARCH_PICKER_CONTROLS")
        return matches[0]

    def start(code, *, anchor_size=None):
        def translate(key):
            return display_language.text(key, code)

        picker = SearchAreaPicker(
            host, translate=translate, is_current=current,
            on_search=lambda bounds: record("search", bounds), on_cancel=lambda: record("cancel"),
            anchor_size=anchor_size,
        )
        pickers.append(picker)
        require(focus_owned(), "SEARCH_PICKER_INITIAL_FOCUS")
        with closing(Image.new("RGB", frame_size, (32, 48, 64))) as masked_frame:
            masked_frame.paste((0, 0, 0), masks[0])
            require(picker.open(masked_frame, masks) is True, "SEARCH_PICKER_OPEN")
        drain()
        view = picker._view
        require(view is not None and view.panel.winfo_viewable() and focus_owned(),
                "SEARCH_PICKER_OPEN_STATE")
        return picker, view, translate

    def write_edges(view, bounds):
        for entry, edge in zip(view.entries, bounds, strict=True):
            entry.delete(0, "end")
            entry.insert(0, str(edge))

    def resources(view):
        timer, photo = view.timer, str(view.photo)
        require(timer in tcl_names("after", "info") and photo in tcl_names("image", "names"),
                "SEARCH_PICKER_RESOURCES")
        return view.panel, timer, photo

    def assert_released(picker, prior):
        panel, timer, photo = prior
        require(picker._view is None and not panel.winfo_exists() and not host.winfo_children()
                and timer not in tcl_names("after", "info") and photo not in tcl_names("image", "names")
                and focus_owned(), "SEARCH_PICKER_RESIDUE")

    require(focus_owned(), "SEARCH_PICKER_INITIAL_FOCUS")
    previous_focus = root.focus_displayof()
    host = ttk.Frame(root, name="hosted_search_area_picker", takefocus=True)
    pickers = []
    original_language = display_language.current()
    try:
        host.place(x=8, y=8, width=232)
        drain()
        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            picker, view, translate = start(code)
            caption = translate(help_text)
            require(displayed_text(view.help_label) == caption
                    and (not code.startswith("zh-") or caption != help_text)
                    and int(view.help_label.cget("wraplength")) == host.winfo_width(),
                    "SEARCH_PICKER_NARROW_CAPTION")
            for key in ("Coordinates", "Search here", "Cancel"):
                label = translate(key)
                target = control(view.panel, label)
                if not target.winfo_viewable():
                    reason = "V"
                elif not _inside(target, host):
                    reason = "H"
                elif not _inside(target, root):
                    reason = "R"
                elif code.startswith("zh-") and label == key:
                    reason = "T"
                else:
                    continue
                try:
                    geometry = _relative_bounds(target, host)
                except TclError:
                    geometry = ()
                require(False, _picker_narrow_controls_code(code, key, reason, geometry))
            preview = view.canvas.bbox(view.image_item)
            require(preview is not None and 0 < preview[2] - preview[0] < frame_size[0]
                    and _inside(view.help_label, host) and _inside(view.canvas, host),
                    "SEARCH_PICKER_NARROW_LAYOUT")
            prior = resources(view)
            picker.close()
            assert_released(picker, prior)
        require(not results and display_language.current() == original_language,
                "SEARCH_PICKER_LOCALE_STATE")

        budget.enter("GUIDE_DRAG")
        host.place_configure(width=300)
        drain()
        picker, view, _ = start("en-US", anchor_size=(16, 16))
        canvas = view.canvas
        # OpenAI-Codex_SourceCode05: observe identity without keeping the Tcl image alive.
        require(view.photo is not None, "SEARCH_PICKER_RESOURCES")
        original_photo = ref(view.photo)
        require(canvas.bbox(view.image_item) == (0, 0, *frame_size),
                "SEARCH_PICKER_DRAG_GEOMETRY")
        control(view.panel, "Coordinates").invoke()
        drain()
        require(all(entry.winfo_viewable() for entry in view.entries), "SEARCH_PICKER_COORDINATES")
        search_button = control(view.panel, "Search here")

        def enter_area(bounds):
            editor = view.entries[0]
            editor.focus_set()
            drain()
            require(root.focus_displayof() is editor and current(), "SEARCH_PICKER_COORDINATE_FOCUS")
            write_edges(view, bounds)
            search_button.focus_set()
            drain()
            require(root.focus_displayof() is search_button and current(), "SEARCH_PICKER_CONFIRM_FOCUS")
            require(not view.warning.winfo_viewable(), "SEARCH_PICKER_WARNING_STATE")

        for rejected, code in (
            ((40, 32, 55, 48), "SEARCH_PICKER_MINIMUM"),
            ((8, 8, 24, 24), "SEARCH_PICKER_MASK"),
        ):
            enter_area(rejected)
            search_button.invoke()
            drain()
            require(not results and picker._view is view and view.warning.winfo_viewable()
                    and displayed_text(view.warning) == invalid_text and current(), code)
            require(view.narrow_button.instate(("disabled",)) and not view.area_fit_label.winfo_viewable(), code)

        # OpenAI-Codex_SourceCode04: exercise the guide in the existing en-US lifecycle.
        wide_area = (40, 32, 121, 97)
        smaller_area = (60, 44, 100, 84)
        guide = view.narrow_button
        editor = view.entries[-1]
        require(guide is not None and guide.winfo_name() == "narrow_selection",
                "SEARCH_PICKER_GUIDE_CONTROL")
        editor.focus_set()
        drain()
        require(root.focus_displayof() is editor and current(), "SEARCH_PICKER_GUIDE_ENTRY_FOCUS")
        write_edges(view, wide_area)
        editor.event_generate("<KeyPress-Tab>", when="tail")
        drain()
        require(root.focus_displayof() is guide and _inside(guide, view.panel)
                and current() and not results, "SEARCH_PICKER_GUIDE_TAB")
        require(guide.instate(("!disabled",)) and _caption_matches(displayed_text(guide), "Narrow around center")
                and view.area_fit_label.winfo_viewable()
                and displayed_text(view.area_fit_label) == "81 × 65 px · Fits 7 of 7 target scales."
                and view.area_hint_label.winfo_viewable()
                and displayed_text(view.area_hint_label) ==
                "Keep the target and any lookalikes in view. A smaller area can help when a search hits its limit.",
                "SEARCH_PICKER_GUIDE_COPY")
        guide.invoke()
        drain()
        require(tuple(entry.get() for entry in view.entries) == tuple(map(str, smaller_area))
                and displayed_text(view.area_fit_label) == "40 × 40 px · Fits 7 of 7 target scales."
                and _caption_matches(displayed_text(guide), "Restore selection")
                and guide.instate(("!disabled",)) and root.focus_displayof() is guide
                and view.photo is not None and view.photo is original_photo()
                and not results and current(), "SEARCH_PICKER_GUIDE_NARROW")

        guide.event_generate("<KeyPress-space>", when="tail")
        drain()
        require(_caption_matches(displayed_text(guide), "Narrow around center")
                and tuple(entry.get() for entry in view.entries) == tuple(map(str, wide_area))
                and view.photo is not None and view.photo is original_photo()
                and not results and current(), "SEARCH_PICKER_GUIDE_RESTORE")

        guide.invoke()
        require(_caption_matches(displayed_text(guide), "Restore selection")
                and not results, "SEARCH_PICKER_GUIDE_RESTORE_READY")
        # Even editing and then restoring the same typed value invalidates the old restore action.
        editor.delete(0, "end")
        editor.insert(0, str(smaller_area[-1] + 1))
        editor.delete(0, "end")
        editor.insert(0, str(smaller_area[-1]))
        guide.invoke()
        require(guide.instate(("disabled",)) and _caption_matches(displayed_text(guide), "Narrow around center")
                and tuple(entry.get() for entry in view.entries) == tuple(map(str, smaller_area))
                and not results, "SEARCH_PICKER_GUIDE_RESTORE_EDIT")

        write_edges(view, wide_area)
        guide.invoke()
        require(_caption_matches(displayed_text(guide), "Restore selection")
                and not results, "SEARCH_PICKER_GUIDE_RESTORE_READY")
        for start_point, end_point in (((40, 32), (55, 47)), ((55, 47), (40, 32))):
            canvas.event_generate("<ButtonPress-1>", x=start_point[0], y=start_point[1], when="tail")
            canvas.event_generate("<Motion>", state=0x100, x=end_point[0], y=end_point[1], when="tail")
            canvas.event_generate("<ButtonRelease-1>", x=end_point[0], y=end_point[1], when="tail")
            drain()
            require(tuple(entry.get() for entry in view.entries) == tuple(map(str, selected_area))
                    and canvas.itemcget(view.outline, "state") == "normal" and not results and current(),
                    "SEARCH_PICKER_DRAG_RESULT")
        require(guide.instate(("disabled",)) and _caption_matches(displayed_text(guide), "Narrow around center"),
                "SEARCH_PICKER_GUIDE_RESTORE_STALE")
        guide.invoke()
        require(tuple(entry.get() for entry in view.entries) == tuple(map(str, selected_area))
                and not results, "SEARCH_PICKER_GUIDE_RESTORE_STALE")

        search_button.focus_set()
        drain()
        require(root.focus_displayof() is search_button and current(), "SEARCH_PICKER_CONFIRM_FOCUS")
        prior = resources(view)
        search_button.event_generate("<KeyPress-space>", when="tail")
        drain()
        require(results == [("search", selected_area, True, True, True)], "SEARCH_PICKER_CONFIRM")
        assert_released(picker, prior)
        require(original_photo() is None, "SEARCH_PICKER_RESIDUE")

        budget.enter("EXPIRY")
        picker, view, _ = start("en-US", anchor_size=(32, 32))
        require(not any(entry.get() for entry in view.entries) and view.narrow_button.instate(("disabled",)),
                "SEARCH_PICKER_GUIDE_FRESH_SELECTION")
        control(view.panel, "Coordinates").invoke()
        drain()
        editor = view.entries[-1]
        editor.focus_set()
        drain()
        require(root.focus_displayof() is editor and current(), "SEARCH_PICKER_GUIDE_ENTRY_FOCUS")
        write_edges(view, selected_area)  # Valid geometry with no fitting 32 px target scale.
        host.focus_set()
        drain()
        require(view.area_fit_label.winfo_viewable() and displayed_text(view.area_fit_label) ==
                "The selected area is too small for the taught target. Draw a larger area.",
                "SEARCH_PICKER_GUIDE_SMALL_COPY")
        blocked_search = control(view.panel, "Search here")
        require(blocked_search.instate(("disabled",)) and view.narrow_button.instate(("disabled",)),
                "SEARCH_PICKER_GUIDE_SMALL_REJECTED")
        blocked_search.invoke()
        drain()
        require(picker._view is view and results == [("search", selected_area, True, True, True)]
                and current(), "SEARCH_PICKER_GUIDE_SMALL_REJECTED")
        require(root.focus_displayof() is host and current(), "SEARCH_PICKER_EXPIRY_FOCUS")
        prior = resources(view)
        ticket_current = False
        # The picker owns its poll. A single watchdog only bounds the blocking event wait.
        watchdog = root.after(max(1, int((budget.deadline - time.monotonic()) * 1000) + 1), lambda: None)
        try:
            while len(results) == 1:
                budget.check()
                root.tk.dooneevent(ALL_EVENTS)
                budget.check()
        finally:
            root.after_cancel(watchdog)
        drain()
        require(results == [("search", selected_area, True, True, True), ("cancel", None, True, False, True)],
                "SEARCH_PICKER_EXPIRY")
        assert_released(picker, prior)

        budget.enter("CLICK")
        # OpenAI-Codex_SourceCode05: use a fresh synthetic ticket and a scaled native preview.
        ticket_current = True
        original_results = tuple(results)
        host.place_configure(width=232)
        drain()
        picker, view, translate = start("en-US", anchor_size=(16, 16))
        canvas = view.canvas
        control(view.panel, translate("Coordinates")).invoke()
        write_edges(view, wide_area)
        drain()
        preview = canvas.bbox(view.image_item)
        require(preview is not None and preview[:2] == (0, 0)
                and 0 < preview[2] < frame_size[0] and 0 < preview[3] < frame_size[1]
                and _inside(canvas, host) and _inside(canvas, root), "SEARCH_AREA_CLICK_GEOMETRY")
        width, height = preview[2:]
        # The frame point is near the right edge, and leaves vertical room to center the smaller area.
        click_x = 110 * width // frame_size[0]
        click_y = 70 * height // frame_size[1]
        frame_y = (2 * click_y + 1) * frame_size[1] // (2 * height)
        click_area = (wide_area[2] - 40, frame_y - 20, wide_area[2], frame_y + 20)
        adjusted_area = (*click_area[:2], click_area[2] - 1, click_area[3])
        restore_button = view.narrow_button
        search_button = control(view.panel, translate("Search here"))
        require(_caption_matches(displayed_text(restore_button), translate("Narrow around center"))
                and restore_button.instate(("!disabled",))
                and all(entry.winfo_viewable() for entry in view.entries)
                and displayed_text(view.area_fit_label) == "81 × 65 px · Fits 7 of 7 target scales."
                and displayed_text(view.help_label) == translate(
                    "Click the target inside your selection to preview a smaller area. "
                    "Adjust the coordinates or restore the selection before searching."
                ), "SEARCH_AREA_CLICK_FIXTURE")

        def expect_selection(bounds, code):
            require(picker._view is view and current() and tuple(results) == original_results
                    and tuple(entry.get() for entry in view.entries) == tuple(map(str, bounds))
                    and canvas.itemcget(view.outline, "state") == "normal", code)

        def preview_and_adjust():
            for event in ("<ButtonPress-1>", "<ButtonRelease-1>"):
                canvas.event_generate(event, x=click_x, y=click_y, when="tail")
            drain()
            expect_selection(click_area, "SEARCH_AREA_CLICK_PREVIEW")
            require(bool(canvas.itemcget(view.outline, "dash"))
                    and restore_button.instate(("!disabled",))
                    and _caption_matches(displayed_text(restore_button), translate("Restore selection"))
                    and _inside(restore_button, host) and _inside(restore_button, root)
                    and displayed_text(view.area_fit_label) == "40 × 40 px · Fits 7 of 7 target scales."
                    and displayed_text(view.help_label) ==
                    translate("A match outside the selected area cannot be ruled out."),
                    "SEARCH_AREA_CLICK_PREVIEW")
            right_entry = view.entries[2]
            right_entry.focus_set()
            right_entry.delete(0, "end")
            right_entry.insert(0, str(adjusted_area[2]))
            drain()
            expect_selection(adjusted_area, "SEARCH_AREA_CLICK_ADJUST")
            require(root.focus_displayof() is right_entry and bool(canvas.itemcget(view.outline, "dash"))
                    and search_button.instate(("!disabled",)), "SEARCH_AREA_CLICK_ADJUST")

        preview_and_adjust()
        restore_button.invoke()
        drain()
        expect_selection(wide_area, "SEARCH_AREA_CLICK_RESTORE")
        require(not canvas.itemcget(view.outline, "dash")
                and _caption_matches(displayed_text(restore_button), translate("Narrow around center")),
                "SEARCH_AREA_CLICK_RESTORE")

        preview_and_adjust()
        search_button.focus_set()
        drain()
        require(root.focus_displayof() is search_button and _inside(search_button, host)
                and _inside(search_button, root), "SEARCH_AREA_CLICK_CONFIRM_FOCUS")
        prior = resources(view)
        search_button.invoke()
        drain()
        require(tuple(results) == (*original_results, ("search", adjusted_area, True, True, True)),
                "SEARCH_AREA_CLICK_CONFIRM")
        assert_released(picker, prior)
        budget.enter("TEARDOWN")
    except TclError:
        raise ShellCheckFailure("MONITOR", "SEARCH_PICKER_TK_ERROR", root, target="SEARCH_PICKER") from None
    finally:
        for picker in pickers:
            picker.close()
        if focus_owned() and previous_focus.winfo_exists() and previous_focus.winfo_viewable():
            previous_focus.focus_set()
        host.destroy()
    drain()
    require(not host.winfo_exists() and focus_owned() and root.focus_displayof() is previous_focus,
            "SEARCH_PICKER_TEARDOWN")
    budget.check()
    print("SEARCH_PICKER_UI_OK", flush=True)


# OpenAI-Codex_SourceCode05
_LOCATED_REVIEW_FAILURES = frozenset({
    "LOCATED_AUTO_START",
    "LOCATED_AVAILABILITY_RESET",
    "LOCATED_BUSY_CONTROLS",
    "LOCATED_CANCELLED_RESULT",
    "LOCATED_CANCEL_CALLBACK",
    "LOCATED_CANCEL_CONTROL",
    "LOCATED_CANCEL_DISPLAY",
    "LOCATED_CANCEL_FOCUS",
    "LOCATED_CANCEL_TEXT",
    "LOCATED_CANCEL_WORKER",
    "LOCATED_DENIED_START",
    "LOCATED_DETAIL_CLIPPED",
    "LOCATED_FINISH_FOCUS",
    "LOCATED_FIXTURE_CHANGED",
    "LOCATED_FOCUS_CLIPPED",
    "LOCATED_FOCUS_LEFT",
    "LOCATED_FOCUS_START",
    "LOCATED_HOST_GRAB",
    "LOCATED_HOST_INTERNAL",
    "LOCATED_HOST_SIZE",
    "LOCATED_HOST_TIMEOUT",
    "LOCATED_OLD_RESULT_VISIBLE",
    "LOCATED_PRESENT_REVOKED",
    "LOCATED_REENTERED",
    "LOCATED_REMAP_CONTAINER",
    "LOCATED_REMAP_REPLAY",
    "LOCATED_REMAP_SCROLL_SETUP",
    "LOCATED_REMAP_TOOLBAR",
    "LOCATED_REOPENED_DETAIL",
    "LOCATED_RESULT_TEXT",
    "LOCATED_RESULT_VALUE",
    "LOCATED_REVIEW_NOT_STARTED",
    "LOCATED_REVIEW_TIMEOUT",
    "LOCATED_REVOKED_DETAIL",
    "LOCATED_REVOKE_CALLBACK",
    "LOCATED_SOURCE_CAPTION",
    "LOCATED_SOURCE_SET",
    "LOCATED_SOURCE_VISIBILITY",
    "LOCATED_STALE_DETAIL",
    "LOCATED_STALE_REPLAY",
    "LOCATED_STALE_RESULT",
    "LOCATED_STALE_WORKER",
    "LOCATED_TAB_TARGET",
    "LOCATED_TAB_TIMEOUT",
    "LOCATED_TK_CALLBACK",
    "LOCATED_TOGGLE_CAPTION",
})


def check_located_action_review(root, *, check_budget, remaining_ms, require):
    """Run the shared hosted review on the current Monitor root within its existing budget."""
    from tkinter import TclError

    def root_is_ready():
        try:
            focus = root.focus_displayof()
            return (root.winfo_viewable() == 1 and root.winfo_toplevel() is root
                    and focus is not None and focus.winfo_toplevel() is root
                    and root.grab_current() is None)
        except TclError:
            return False

    check_budget()
    require(root_is_ready(), "MONITOR", "LOCATED_HOST_ROOT")
    try:
        from verify_located_review import _HostedReviewError, verify_located_review
    except ImportError:
        require(False, "MONITOR", "LOCATED_HOST_IMPORT")
        return

    # The probe has a four-second wait. Leave room for fixture setup and teardown.
    require(remaining_ms() >= 4250, "MONITOR", "LOCATED_HOST_BUDGET")
    missing = object()
    callback_handler = vars(root).get("report_callback_exception", missing)
    try:
        outcome = verify_located_review(root)
    except _HostedReviewError as error:
        check_budget()
        code = error.args[0] if len(error.args) == 1 else None
        require(False, "MONITOR",
                code if type(code) is str and code in _LOCATED_REVIEW_FAILURES else "LOCATED_HOST_INTERNAL")
        return
    check_budget()
    require(remaining_ms() > 0, "MONITOR", "LOCATED_HOST_BUDGET")
    require(outcome is None, "MONITOR", "LOCATED_HOST_RETURN")
    require(root_is_ready(), "MONITOR", "LOCATED_HOST_ROOT")
    require(vars(root).get("report_callback_exception", missing) is callback_handler,
            "MONITOR", "LOCATED_HOST_CALLBACK_RESTORE")
    print("LOCATED_ACTION_UI_OK", flush=True)


# OpenAI-Codex_SourceCode03
def _check_provider_keyboard_dialog(root, opener, original_dialogs):
    """Exercise only the owned Provider dialog without changing settings or invoking a provider."""
    from _tkinter import ALL_EVENTS, DONT_WAIT
    from unittest.mock import patch
    from shadowplayer_worker.providers.ai_assist import MultimodalClient
    from shadowplayer_worker.providers.ollama_local import OllamaLocalClient

    deadline = time.monotonic() + 5

    def fail(code):
        raise ShellCheckFailure("SHELL_EMPTY_STATE", code, root, target="monitor_configure_ai")

    trace = _LAYOUT_TRACE.get()
    check_budget = trace.check_budget if trace is not None else lambda: None

    def pump(condition, code):
        while _drain_tk_events(root.tk, ALL_EVENTS | DONT_WAIT, check_budget, deadline=deadline):
            if condition():
                return
            # Let the window manager deliver focus or geometry events. OpenAI-Codex_SourceCode02
            time.sleep(min(0.005, max(0.0, deadline - time.monotonic())))
        fail(code)

    def owned_dialogs():
        return [
            child for child in root.winfo_children()
            if child not in original_dialogs and child.winfo_name() == "ai_provider_dialog"
            and child.winfo_toplevel() is child
        ]

    def named(dialog, name, kind):
        matches = [child for child in widgets(dialog)
                   if child.winfo_name() == name and child.winfo_class() == kind]
        if len(matches) != 1:
            fail("PROVIDER_CONTROL_NOT_UNIQUE")
        return matches[0]

    def space(control):
        control.event_generate("<KeyPress-space>", when="tail")
        control.event_generate("<KeyRelease-space>", when="tail")

    def open_from_keyboard():
        if root.focus_get() is not opener:
            fail("PROVIDER_OPENER_FOCUS")
        space(opener)
        pump(lambda: len(owned_dialogs()) == 1, "PROVIDER_DIALOG_NOT_OPEN")
        dialog = owned_dialogs()[0]
        provider = named(dialog, "ai_provider", "TCombobox")
        pump(lambda: root.focus_get() is provider, "PROVIDER_INITIAL_FOCUS")
        return dialog

    def require_closed():
        pump(lambda: not owned_dialogs() and root.focus_get() is opener, "PROVIDER_CANCEL_FOCUS")
        if (focus_failure := _empty_state_action_focus_failure(root, opener, "monitor_configure_ai")) is not None:
            raise focus_failure

    def block_provider(*_args, **_kwargs):
        raise AssertionError("Unexpected provider operation")

    try:
        with patch.object(MultimodalClient, "__init__", side_effect=block_provider) as inference, \
             patch.object(OllamaLocalClient, "__init__", side_effect=block_provider) as metadata:
            dialog = open_from_keyboard()
            provider = named(dialog, "ai_provider", "TCombobox")
            viewport = named(dialog, "ai_provider_scroll", "Canvas")
            cancel = named(dialog, "ai_provider_cancel", "TButton")
            dialog.geometry("360x320")
            pump(lambda: (dialog.winfo_width(), dialog.winfo_height()) == (360, 320)
                 and viewport.xview() != (0.0, 1.0) and viewport.yview()[1] < 1.0,
                 "PROVIDER_SCROLL_RANGE_MISSING")
            if _inside(cancel, viewport):
                fail("PROVIDER_CANCEL_ALREADY_VISIBLE")

            visited = {provider}
            focused = provider
            while focused is not cancel:
                focused.event_generate("<KeyPress-Tab>", when="tail")
                pump(lambda: root.focus_get() is not focused, "PROVIDER_TAB_NO_PROGRESS")
                focused = root.focus_get()
                if (focused is None or focused in visited or focused.winfo_toplevel() is not dialog
                        or not _inside(focused, viewport)):
                    fail("PROVIDER_TAB_NOT_REVEALED")
                visited.add(focused)
            if viewport.xview()[0] <= 0.0 or viewport.yview()[0] <= 0.0:
                fail("PROVIDER_CANCEL_NOT_SCROLLED")

            # The public button command must reuse the open window and refocus Provider.
            opener.invoke()
            pump(lambda: root.focus_get() is provider, "PROVIDER_REUSE_FOCUS")
            if owned_dialogs() != [dialog]:
                fail("PROVIDER_DIALOG_REPLACED")
            provider.event_generate("<KeyPress-Escape>", when="tail")
            require_closed()

            dialog = open_from_keyboard()
            named(dialog, "ai_provider_cancel", "TButton").invoke()
            require_closed()
            if inference.called or metadata.called:
                fail("PROVIDER_UNEXPECTED_REQUEST")
    finally:
        for dialog in owned_dialogs():
            dialog.destroy()


def _resize(root, width, height, *, geometry=None):
    root.geometry(geometry if geometry is not None else f"{width}x{height}")
    deadline = time.monotonic() + 3
    bounded = _LAYOUT_TRACE.get() is not None
    while time.monotonic() < deadline:
        if not _layout_update(root, deadline=deadline):
            break
        if (root.winfo_width(), root.winfo_height()) == (width, height):
            if not _layout_update(root, idle_only=True, deadline=deadline):
                break
            if not bounded or (root.winfo_width(), root.winfo_height()) == (width, height):
                return
        if bounded:
            # Windows may deliver Configure after this pass has drained the ready queue.
            time.sleep(min(0.005, max(0, deadline - time.monotonic())))
    raise AssertionError("Requested shell client size was not applied")


def _tab_traversal(root, *, stop_at=None, on_focus=None):
    """Send Tk Tab events to actual focus and require a complete, bounded cycle."""
    visited = set()
    limit = sum(1 for _item in _shell_tree(root, "all")) + 2
    for _ in range(limit):
        previous = root.focus_get()
        if previous is None or previous.winfo_toplevel() is not root:
            raise AssertionError("Tab traversal lost focus in the hosted shell")
        previous.event_generate("<KeyPress-Tab>", when="tail")
        _layout_update(root)
        current = root.focus_get()
        if (current is None or current is previous or current.winfo_toplevel() is not root
                or not current.winfo_viewable()):
            raise AssertionError("Tab did not move focus to a viewable shell control")
        if on_focus is not None:
            on_focus(current)
        if current is stop_at:
            return visited
        if current in visited:
            if stop_at is None:
                return visited
            raise AssertionError("Tab could not reach the requested navigation control")
        visited.add(current)
    raise AssertionError("Tab traversal did not complete a shell focus cycle")


def _page_hosts(home_control, teach_control, page_count):
    """Find the two controls' distinct page frames in their common page host."""
    def parents(widget):
        while widget is not None:
            yield widget
            widget = widget.master

    home_branch = tuple(parents(home_control))
    teach_branch = tuple(parents(teach_control))
    host = next((item for item in home_branch if item in teach_branch), None)
    if host is None or host in (home_control, teach_control):
        raise AssertionError("Home and Teach controls do not belong to different pages")
    home_page = home_branch[home_branch.index(host) - 1]
    teach_page = teach_branch[teach_branch.index(host) - 1]
    pages = tuple(host.winfo_children())
    if len(pages) != page_count or any(page.winfo_class() != "TFrame" for page in pages):
        raise AssertionError("The shell page host does not contain the expected page frames")
    return home_page, teach_page, pages


def _check_active_page_tab_order(root, labels, initial):
    """Exercise normal Tab routing before and after activating a different page."""
    from shadowplayer_worker.app import display_language

    nav = _navigation_pages(root, labels)

    def activate(page):
        nav[page].invoke()
        _layout_update(root)
        if str(nav[page].cget("style")) != SELECTED_STYLE:
            raise AssertionError("Page navigation did not select the intended page")

    def check_page(active, pages, *, required=None):
        visited = _tab_traversal(root)
        if required is not None and required not in visited:
            raise AssertionError("Tab did not reach the active Home update button")
        reached = set()
        for item in visited:
            while item is not root and item is not None:
                if item in pages:
                    reached.add(item)
                    break
                item = item.master
        if active not in reached:
            raise AssertionError("Tab never entered the active shell page")
        if reached != {active}:
            raise AssertionError("Tab entered a background shell page")

    try:
        if initial != "home":
            activate("home")
        home_label = _shell_caption("Check for updates…")
        teach_label = display_language.text("Start Teach", display_language.current())
        witnesses = _buttons_by_caption(
            (item for item, _kind in _shell_tree(root, "buttons")), (home_label, teach_label),
        )
        if any(len(items) != 1 for items in witnesses.values()):
            raise AssertionError("A page focus witness is missing or ambiguous")
        home_control, teach_control = witnesses[home_label][0], witnesses[teach_label][0]
        home_page, teach_page, pages = _page_hosts(home_control, teach_control, len(labels))
        root.focus_force()  # Activate only the hosted test's own Tk toplevel.
        _layout_update(root)
        check_page(home_page, pages, required=home_control)
        _tab_traversal(root, stop_at=nav["teach"])
        activate("teach")
        check_page(teach_page, pages)
        _tab_traversal(root, stop_at=nav["home"])
        activate("home")
        check_page(home_page, pages, required=home_control)
    finally:
        if str(nav[initial].cget("style")) != SELECTED_STYLE:
            activate(initial)


def _exercise_scaled_narrow_navigation(root, nav, initial):
    """Open the collapsed sidebar through its real keyboard focus route."""
    _layout_update(root)
    toggle, expanded, collapsed, caption = _navigation_toggle(root)
    if nav[initial].winfo_viewable() or not _caption_matches(caption, collapsed):
        raise ShellCheckFailure("SHELL_NAVIGATION", "NARROW_SIDEBAR_NOT_COLLAPSED", root)
    reveal(root, toggle, target="NAV_TOGGLE")
    root.focus_force()  # Activate only the hosted test's own Tk toplevel.
    _layout_update(root)
    collapsed_order = _tab_traversal(root)
    if toggle not in collapsed_order or any(item in collapsed_order for item in nav.values()):
        raise AssertionError("Collapsed navigation was reachable or its toggle was skipped")
    _tab_traversal(root, stop_at=toggle)
    toggle.invoke()
    _layout_update(root)
    _check_navigation_result(root, nav[initial], toggle, True, expanded)
    if not set(nav.values()).issubset(_tab_traversal(root)):
        raise ShellCheckFailure("SHELL_NAVIGATION", "NARROW_NAVIGATION_TAB_UNREACHABLE", root)
    reveal(root, nav[initial], target="ACTIVE_NAV")


def _display_language_combo(dialog):
    matches = [
        item for item in widgets(dialog)
        if item.winfo_class() == "TCombobox" and item.winfo_name() == "display_language"
    ]
    if len(matches) != 1:
        raise ShellCheckFailure("SHELL_SETTINGS", "LANGUAGE_COMBO_NOT_UNIQUE", dialog)
    return matches[0]


def _check_settings_actions(dialog, canvas, top):
    """Verify real keyboard reachability without activating any Settings action."""
    from shadowplayer_worker.app import display_language
    from shadowplayer_worker.app.desktop_shell import update_text

    language = display_language.current()
    save = button(dialog, display_language.text("Save", language), allow_wrap=True)
    close = button(dialog, display_language.text("Close", language), allow_wrap=True)
    manual = button(
        dialog, update_text("Check for updates and manage automatic checks…", language),
        allow_wrap=True,
    )
    combo = _display_language_combo(dialog)
    automatic_caption = update_text("Allow automatic update checks", language)
    automatic_checks = [
        item for item in combo.master.winfo_children()
        if item.winfo_class() == "TCheckbutton"
        and _caption_matches(displayed_text(item), automatic_caption)
    ]
    if len(automatic_checks) != 1:
        raise ShellCheckFailure("SHELL_SETTINGS", "AUTOMATIC_CHECKS_NOT_UNIQUE", dialog)
    automatic = automatic_checks[0]
    names = display_language.LANGUAGE_NAMES
    if (not combo.instate(("readonly", "!disabled")) or combo.get() != names[language]
            or tuple(combo.tk.splitlist(combo.cget("values"))) != tuple(names.values())):
        raise ShellCheckFailure("SHELL_SETTINGS", "LANGUAGE_COMBO_STATE", dialog)

    actions = (save, close, manual, combo, automatic)
    roles = dict(zip(
        actions, ("SAVE", "CLOSE", "MANUAL_UPDATES", "DISPLAY_LANGUAGE", "AUTO_UPDATES"),
        strict=True,
    ))
    ancestors = {}
    for action in actions:
        if action.winfo_toplevel() is not dialog or (action in (save, close, manual)
                                                    and action.winfo_class() != "TButton"):
            raise AssertionError("Settings action does not belong to the owned dialog")
        parents = []
        parent = action.master
        while parent is not None and parent is not dialog:
            parents.append(parent)
            parent = parent.master
        if parent is not dialog:
            raise AssertionError("Settings action has no owned ancestor chain")
        ancestors[action] = (*parents, dialog)

    if (len(ancestors) != 5 or save.master is not close.master
            or canvas in ancestors[save] or canvas in ancestors[close]
            or any(canvas not in ancestors[item] for item in (manual, combo, automatic))):
        raise AssertionError("Settings actions are not in their expected footer and viewport")
    inset = sum(canvas.winfo_pixels(canvas.cget(option))
                for option in ("highlightthickness", "borderwidth"))

    def manual_visible():
        left = manual.winfo_rootx() - canvas.winfo_rootx()
        upper = manual.winfo_rooty() - canvas.winfo_rooty()
        return (
            _inside(manual, canvas)
            and inset <= left <= canvas.winfo_width() - inset - manual.winfo_width()
            and inset <= upper <= canvas.winfo_height() - inset - manual.winfo_height()
        )

    # Emit only fixed roles and client-relative measurements. OpenAI-Codex_SourceCode05
    locale = language if language in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN") else "other"

    def focus_failure(code, action, blocker, parent, depth, phase):
        x, y, width, height, clip_width, clip_height = _relative_bounds(action, parent)
        clip_inset = inset if parent is canvas else 0
        failure = ShellCheckFailure(
            "SHELL_SETTINGS", code, dialog, target=roles[action],
            geometry=(x, y, width, height, clip_width, clip_height, clip_inset, depth),
        )
        dialog_width, dialog_height, scale_pct = failure.layout
        print(
            f"SHELL_SETTINGS_FOCUS_FAILED code={code} control={roles[action]} "
            f"blocker={blocker} phase={phase} locale={locale} scale_pct={scale_pct} "
            f"client_wh={dialog_width},{dialog_height} "
            f"control_xywh={x},{y},{width},{height} "
            f"ancestor_wh={clip_width},{clip_height} inset={clip_inset} depth={depth}",
            file=sys.stderr,
            flush=True,
        )
        raise failure

    def check_cycle(phase):
        clipped_at_top = {item for item in (manual, combo, automatic)
                          if not _inside(item, canvas, inset=inset)}
        required = set(actions)
        if automatic.instate(("disabled",)):
            required.remove(automatic)
        reached = set()

        def observe_focus(action):
            if action not in ancestors:
                return
            visibility_code = "TAB_FOCUSED_DISABLED_OR_CLIPPED"
            if action.instate(("disabled",)):
                focus_failure(visibility_code, action, "DISABLED", dialog, 0, phase)
            for depth, parent in enumerate(ancestors[action], start=1):
                if not _inside(action, parent, inset=inset if parent is canvas else 0):
                    blocker = {
                        canvas: "CANVAS", dialog: "DIALOG", canvas.master: "PANEL",
                        combo.master: "PREFERENCES", combo.master.master: "BODY",
                        save.master: "FOOTER",
                    }.get(parent, "ANCESTOR")
                    focus_failure(visibility_code, action, blocker, parent, depth, phase)
            if action is manual and not manual_visible():
                focus_failure("TAB_MANUAL_UPDATE_CLIPPED", action, "CANVAS", canvas,
                              ancestors[action].index(canvas) + 1, phase)
            if action in clipped_at_top and canvas.yview()[0] <= top[0]:
                focus_failure("TAB_DID_NOT_SCROLL_TO_CONTROL", action, "SCROLL", canvas,
                              ancestors[action].index(canvas) + 1, phase)
            reached.add(action)

        _tab_traversal(dialog, stop_at=canvas, on_focus=observe_focus)
        if reached != required or dialog.focus_get() is not canvas:
            raise ShellCheckFailure("SHELL_SETTINGS", "TAB_SETTINGS_CONTROL_SET", dialog)

    setting_var = str(automatic.cget("variable"))
    automatic_value = dialog.getvar(setting_var)
    check_cycle("NORMAL")
    if not automatic.instate(("disabled",)):
        # Exercise the explicitly disabled Tk state after checking the unmodified control.
        # This fixture never invokes the checkbox or changes its preference variable.
        automatic.state(("disabled",))
        try:
            canvas.yview_moveto(top[0])
            _layout_update(dialog, idle_only=True)
            if canvas.yview() != top or dialog.focus_get() is not canvas:
                raise ShellCheckFailure("SHELL_SETTINGS", "TAB_FIXTURE_SCROLL_RESET", dialog)
            check_cycle("DISABLED_FIXTURE")
        finally:
            automatic.state(("!disabled",))
    if dialog.getvar(setting_var) != automatic_value or combo.get() != names[language]:
        raise ShellCheckFailure("SHELL_SETTINGS", "TAB_CHANGED_PREFERENCE", dialog)


def _check_settings_canvas(root, dialog):
    """Check the real Settings viewport at the same narrow client size."""
    from shadowplayer_worker.app.desktop_theme import COLORS

    _layout_mark("settings_resize")
    _resize(dialog, root.winfo_width(), root.winfo_height())
    viewports = [item for item in widgets(dialog) if item.winfo_class() == "Canvas"
                 and item.winfo_toplevel() is dialog and item.winfo_viewable()]
    if len(viewports) != 1:
        raise AssertionError("The Settings scroll viewport is missing or ambiguous")
    canvas = viewports[0]
    _layout_mark("settings_focus")
    _wait_for_update_ui(root, lambda: root.focus_get() is canvas,
                        failure="Settings did not focus its scroll viewport")
    if (not _inside(canvas, dialog) or not _inside(canvas, canvas.master)
            or not canvas.tk.getboolean(canvas.cget("takefocus"))
            or canvas.winfo_pixels(canvas.cget("highlightthickness")) < 1):
        raise AssertionError("The focused Settings viewport has no visible outline")
    focus_colour = canvas.winfo_rgb(canvas.cget("highlightcolor"))
    if (focus_colour != canvas.winfo_rgb(COLORS["focus"])
            or focus_colour == canvas.winfo_rgb(canvas.cget("highlightbackground"))
            or focus_colour == canvas.winfo_rgb(canvas.cget("background"))):
        raise AssertionError("The Settings focus outline does not contrast with its background")

    _layout_mark("settings_scroll")
    canvas.event_generate("<KeyPress-Prior>", when="tail")
    _layout_update(root)
    top = canvas.yview()
    if top[0] != 0.0 or top[1] >= 1.0:
        raise AssertionError("The narrow Settings case did not exercise scrolling")
    canvas.event_generate("<KeyPress-Next>", when="tail")
    _layout_update(root)
    if canvas.yview()[0] <= top[0] or root.focus_get() is not canvas:
        raise AssertionError("Page Down did not scroll the focused Settings viewport")
    canvas.event_generate("<KeyPress-Prior>", when="tail")
    _layout_update(root)
    if canvas.yview() != top or root.focus_get() is not canvas:
        raise AssertionError("Page Up did not restore the Settings viewport")
    _layout_mark("settings_actions")
    _check_settings_actions(dialog, canvas, top)
    _layout_mark("settings_close")
    canvas.event_generate("<KeyPress-Escape>", when="tail")
    _wait_for_update_ui(root, lambda: not dialog.winfo_exists(),
                        failure="Escape did not close the Settings dialog")


def _check_scaled_narrow_settings(root, active_nav, settings_label):
    """Reach Settings through Tab and open it without saving any preferences."""
    settings = button(
        active_nav.master, _shell_caption(settings_label), direct=True, allow_wrap=True,
    )
    sidebar = settings.master.master
    if sidebar.winfo_class() != "Canvas" or not sidebar.winfo_viewable():
        raise AssertionError("The Settings button has no visible navigation viewport")
    original_scroll = sidebar.yview()[0]
    original_focus = root.focus_get()
    dialog = None
    try:
        _layout_mark("settings_tab")
        active_nav.focus_set()
        _layout_update(root)
        if root.focus_get() is not active_nav:
            raise AssertionError("The active navigation button could not receive focus")
        sidebar.yview_moveto(0.0)
        _layout_update(root, idle_only=True)
        top = sidebar.yview()[0]
        clipped_at_top = not _inside(settings, sidebar)
        _tab_traversal(root, stop_at=settings)
        inset = _canvas_inset(sidebar)
        inside_sidebar = _inside(settings, sidebar, inset=inset)
        if not inside_sidebar or not _inside(settings, root):
            ancestor = root if inside_sidebar else sidebar
            bounds = (*_relative_bounds(settings, ancestor), inset if ancestor is sidebar else 0)
            raise ShellCheckFailure(
                "SHELL_SETTINGS", "TAB_FOCUSED_CLIPPED_SETTINGS", root,
                target="SETTINGS_NAV", geometry=bounds,
            )
        if clipped_at_top and sidebar.yview()[0] <= top:
            raise AssertionError("Focusing Settings did not scroll the navigation")

        _layout_mark("settings_open")
        existing = set(root.winfo_children())
        settings.invoke()
        _layout_update(root)
        opened = [item for item in root.winfo_children()
                  if item not in existing and item.winfo_toplevel() is item]
        if len(opened) != 1:
            raise AssertionError("Settings did not open one owned dialog")
        dialog = opened[0]
        _check_settings_canvas(root, dialog)
    finally:
        if dialog is not None and dialog.winfo_exists():
            dialog.destroy()
        if original_focus is not None and original_focus.winfo_viewable():
            original_focus.focus_set()
        _layout_update(root)
        sidebar.yview_moveto(original_scroll)
        _layout_update(root, idle_only=True)


def _button_padding(root, style):
    return tuple(root.winfo_pixels(value)
                 for value in root.tk.splitlist(style.lookup("TButton", "padding")))


def _check_settings_button_size(settings, style, padding):
    # Measure the real caption with Tk's effective font, independently of the theme code.
    font = style.lookup(settings.cget("style") or "TButton", "font") or "TkDefaultFont"
    lines = displayed_text(settings).split("\n")
    text_width = max(int(settings.tk.call("font", "measure", font, line)) for line in lines)
    line_height = int(settings.tk.call("font", "metrics", font, "-linespace"))
    minimum_width = text_width + 2 * padding[0]
    minimum_height = len(lines) * line_height + 2 * padding[1]
    if (settings.winfo_reqwidth() < minimum_width or settings.winfo_width() < minimum_width
            or settings.winfo_reqheight() < minimum_height or settings.winfo_height() < minimum_height):
        raise ShellCheckFailure(
            "SHELL_SETTINGS", "BUTTON_TEXT_OR_PADDING_CLIPPED", settings.winfo_toplevel(),
            target="SETTINGS_NAV", geometry=(settings.winfo_width(), settings.winfo_height(),
                                             minimum_width, minimum_height),
        )


def _theme_dimensions(root, style):
    return (
        _button_padding(root, style),
        tuple(map(str, root.tk.splitlist(style.lookup("TButton", "font")))),
        root.winfo_pixels(style.lookup("Workspace.Treeview", "rowheight")),
    )


def _change_test_locale(root, nav, settings_label, code, *, restoring=False):
    from shadowplayer_worker.app import display_language

    _layout_mark("locale_restore" if restoring else "locale_open", locale=code)
    lang_names = display_language.LANGUAGE_NAMES
    settings = button(nav.master, _shell_caption(settings_label), direct=True, allow_wrap=True)
    reveal(root, settings, target="SETTINGS_NAV")
    existing = set(root.winfo_children())
    settings.invoke()
    _layout_update(root)
    dialogs = [item for item in root.winfo_children()
               if item not in existing and item.winfo_toplevel() is item]
    if len(dialogs) != 1:
        raise ShellCheckFailure("SHELL_SETTINGS", "LANGUAGE_DIALOG_NOT_UNIQUE", root)
    dialog = dialogs[0]
    try:
        combo = _display_language_combo(dialog)
        prior = display_language.current()
        combo.current(tuple(lang_names).index(code))
        combo.event_generate("<<ComboboxSelected>>", when="now")
        if combo.get() != lang_names[code] or display_language.current() != prior:
            raise ShellCheckFailure("SHELL_SETTINGS", "LANGUAGE_APPLIED_BEFORE_SAVE", root)
        save = button(dialog, display_language.text("Save", prior), allow_wrap=True)
        _layout_mark("locale_restore" if restoring else "locale_save", locale=code)
        save.invoke()
        _layout_update(root)
        if dialog.winfo_exists() or display_language.current() != code:
            raise ShellCheckFailure("SHELL_SETTINGS", "LANGUAGE_SAVE_NOT_APPLIED", root)
    finally:
        if dialog.winfo_exists():
            dialog.destroy()


def _home_feedback_source(root):
    """Find the source of the Home status label for cleanup after the dry save."""
    from shadowplayer_worker.app import display_language_ui

    update = button(root, _shell_caption("Check for updates…"), allow_wrap=True)
    labels = [
        item for section in update.master.master.winfo_children()
        for item in section.winfo_children()
        if item.winfo_class() == "TLabel" and item.winfo_manager() == "grid"
        and item.cget("textvariable")
    ]
    if len(labels) != 1:
        raise ShellCheckFailure("SHELL_NAVIGATION", "HOME_FEEDBACK_NOT_UNIQUE", root)
    label = labels[0]
    controller = display_language_ui.install(root)
    binding = controller._variable_text.get(label)
    return binding.source_name if binding is not None else str(label.cget("textvariable"))


# OpenAI-Codex_SourceCode01: check the real ttk font against the installed families.
def _check_hong_kong_font(root, style):
    from tkinter import font as tkfont
    from shadowplayer_worker.app import desktop_theme

    installed = {family.casefold() for family in tkfont.families(root)}
    preferred = (
        ("Noto Sans CJK HK", "Noto Sans HK")
        + desktop_theme.FONT_FAMILIES["zh-Hant"]
        + desktop_theme.FONT_FAMILIES["default"]
    )
    expected = next((family.casefold() for family in preferred if family.casefold() in installed), None)
    if expected is None:
        expected = tkfont.nametofont("TkDefaultFont", root=root).actual("family").casefold()
    font_spec = root.tk.splitlist(style.lookup("TButton", "font"))
    if not font_spec or str(font_spec[0]).casefold() != expected:
        raise ShellCheckFailure("SHELL_NAVIGATION", "HK_FONT_PREFERENCE_MISMATCH", root)


def _check_narrow_locales(root, labels, initial, settings_label, style, padding):
    """Check each locale at the existing 720 by 540, 200 percent fixture."""
    from unittest.mock import patch
    from shadowplayer_worker.app import display_language, scope_preview, update_service

    original = display_language.current()
    codes = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
    nav = _navigation_pages(root, labels)
    sidebar = nav[initial].master.master
    old_view = sidebar.xview()[0], sidebar.yview()[0]
    old_focus = root.focus_get()
    feedback_source = _home_feedback_source(root)
    feedback = root.getvar(feedback_source)
    scale = float(root.tk.call("tk", "scaling"))
    # Keep real Settings UI callbacks and translation. Replace only storage I/O.
    with (
        patch.object(scope_preview, "save_app_preferences", return_value=False),
        patch.object(scope_preview, "_ensure_platform_state_directory", return_value=None),
        patch.object(update_service.HttpTransport, "open",
                     side_effect=AssertionError("Unexpected locale matrix network request")) as network,
        patch.object(scope_preview.webbrowser, "open",
                     side_effect=AssertionError("Unexpected locale matrix browser request")) as browser,
    ):
        try:
            skip_in_header = None
            for code in (original, *(other for other in codes if other != original)):
                if display_language.current() != code:
                    _change_test_locale(root, nav[initial], settings_label, code)
                _layout_mark("locale_navigation", locale=code)
                nav = _navigation_pages(root, labels)
                if (tuple(page for page, item in nav.items() if str(item.cget("style")) == SELECTED_STYLE)
                        != (initial,) or display_language.current() != code):
                    raise ShellCheckFailure("SHELL_NAVIGATION", "LOCALE_SELECTION_CHANGED", root)
                if ((root.winfo_width(), root.winfo_height()) != (720, 540)
                        or float(root.tk.call("tk", "scaling")) != scale
                        or _button_padding(root, style) != padding):
                    raise ShellCheckFailure("SHELL_NAVIGATION", "LOCALE_SCALE_CHANGED", root)
                if code == "zh-HK":
                    _check_hong_kong_font(root, style)

                _set_navigation_visibility(root, nav[initial], False)
                collapsed_skip, _ = _content_skip_button(root, initial, wait_for_focus=True)
                _set_navigation_visibility(root, nav[initial], True)
                expanded_skip, _ = _content_skip_button(root, initial, wait_for_focus=True)
                if expanded_skip is not collapsed_skip or skip_in_header not in (None, expanded_skip):
                    _content_skip_failure(root, "SKIP_HEADER_REPLACED", initial)
                skip_in_header = expanded_skip
                settings = button(nav[initial].master, _shell_caption(settings_label),
                                  direct=True, allow_wrap=True)
                _check_settings_button_size(settings, style, padding)
                controls = {*nav.values(), settings}
                root.focus_force()  # Activate only the hosted toplevel.

                def check_focus(item):
                    if item in controls and (
                        not _inside(item, sidebar, inset=_canvas_inset(sidebar))
                        or not _inside(item, root)
                    ):
                        raise ShellCheckFailure(
                            "SHELL_NAVIGATION", "LOCALE_TAB_CLIPPED", root,
                            geometry=(*_relative_bounds(item, sidebar), _canvas_inset(sidebar)),
                        )

                _layout_update(root)
                if not controls.issubset(_tab_traversal(root, on_focus=check_focus)):
                    raise ShellCheckFailure("SHELL_NAVIGATION", "LOCALE_TAB_UNREACHABLE", root)
                if code != original:
                    # The original locale already ran this Settings Tab cycle at this size and scale.
                    _check_scaled_narrow_settings(root, nav[initial], settings_label)
        finally:
            _layout_mark("locale_restore", locale=original)
            try:
                if display_language.current() != original:
                    current_nav = _navigation_pages(root, labels)
                    open_navigation(root, current_nav[initial])
                    _change_test_locale(root, current_nav[initial], settings_label, original, restoring=True)
            finally:
                root.setvar(feedback_source, feedback)
                if old_focus is not None and old_focus.winfo_viewable():
                    old_focus.focus_set()
                _layout_update(root)
                sidebar.xview_moveto(old_view[0])
                sidebar.yview_moveto(old_view[1])
                _layout_update(root, idle_only=True)
        network.assert_not_called()
        browser.assert_not_called()

    if display_language.current() != original:
        raise ShellCheckFailure("SHELL_NAVIGATION", "LOCALE_NOT_RESTORED", root)


def _check_home_legal_links(root, labels, initial):
    """Follow Tab to each owned Home policy button without invoking any link."""
    from unittest.mock import patch
    from shadowplayer_worker.app import display_language, scope_preview
    from shadowplayer_worker.privacy.privacy_notice import LEGAL_LINKS

    nav = _navigation_pages(root, labels)
    old_focus = root.focus_get()
    viewport = None
    old_view = None
    try:
        if initial != "home":
            reveal(root, nav["home"], target="HOME_NAV")
            nav["home"].invoke()
            root.update()
        if str(nav["home"].cget("style")) != SELECTED_STYLE:
            raise ShellCheckFailure("SHELL_NAVIGATION", "LEGAL_HOME_NOT_ACTIVE", root)
        heading_text = display_language.text("Terms and policies")
        headings = [
            item for item in widgets(root) if item.winfo_class() in ("Label", "TLabel")
            and item.winfo_viewable() and _caption_matches(displayed_text(item), heading_text)
        ]
        if len(headings) != 1:
            raise ShellCheckFailure("SHELL_NAVIGATION", "LEGAL_HEADING_NOT_UNIQUE", root)
        footer = headings[0].master
        try:
            links = {button(footer, display_language.text(label), allow_wrap=True)
                     for label, _url in LEGAL_LINKS}
        except AssertionError:
            raise ShellCheckFailure("SHELL_NAVIGATION", "LEGAL_BUTTON_NOT_UNIQUE", root) from None
        if len(links) != len(LEGAL_LINKS):
            raise ShellCheckFailure("SHELL_NAVIGATION", "LEGAL_BUTTON_SET_MISMATCH", root)

        viewport = footer.master
        while viewport is not None and viewport.winfo_class() != "Canvas":
            viewport = viewport.master
        if viewport is None or viewport.winfo_toplevel() is not root:
            raise ShellCheckFailure("SHELL_VISIBILITY", "LEGAL_VIEWPORT_MISSING", root)
        old_view = viewport.xview()[0], viewport.yview()[0]
        root.focus_force()  # Activate only the hosted toplevel.
        root.update()
        viewport.yview_moveto(0.0)
        root.update_idletasks()
        initial_scroll = viewport.yview()[0]
        inset = _canvas_inset(viewport)
        clipped = {item for item in links if not _inside(item, viewport, inset=inset)}
        if not clipped:
            raise ShellCheckFailure("SHELL_VISIBILITY", "LEGAL_SCROLL_NOT_EXERCISED", root)

        def observe_focus(item):
            if item not in links:
                return
            ancestor = item.master
            while ancestor is not None:
                padding = _canvas_inset(ancestor) if ancestor.winfo_class() == "Canvas" else 0
                if not _inside(item, ancestor, inset=padding):
                    raise ShellCheckFailure(
                        "SHELL_VISIBILITY", "LEGAL_TAB_CLIPPED", root,
                        geometry=(*_relative_bounds(item, ancestor), padding),
                    )
                if ancestor is root:
                    break
                ancestor = ancestor.master
            if item in clipped and viewport.yview()[0] <= initial_scroll:
                raise ShellCheckFailure("SHELL_VISIBILITY", "LEGAL_TAB_DID_NOT_SCROLL", root)

        with patch.object(scope_preview.webbrowser, "open",
                          side_effect=AssertionError("Unexpected policy browser request")) as browser:
            if not links.issubset(_tab_traversal(root, on_focus=observe_focus)):
                raise ShellCheckFailure("SHELL_NAVIGATION", "LEGAL_TAB_UNREACHABLE", root)
            browser.assert_not_called()
    finally:
        if viewport is not None and old_view is not None:
            viewport.xview_moveto(old_view[0])
            viewport.yview_moveto(old_view[1])
        if initial != "home" and str(nav["home"].cget("style")) == SELECTED_STYLE:
            reveal(root, nav[initial], target="ACTIVE_NAV")
            nav[initial].invoke()
        if old_focus is not None and old_focus.winfo_viewable():
            old_focus.focus_set()
        root.update()


# OpenAI-Codex_SourceCode01
def _check_navigation_icon_sizes(root, nav, dpi_factor, style, padding):
    size = min(80, max(15, round(20 * dpi_factor)))
    expected = (size + round(size / 5), size)
    icon_names = set()
    for item in nav.values():
        images = root.tk.splitlist(item.cget("image"))
        if (str(item.cget("compound")) != "left" or len(images) != 3
                or str(images[1]) != "disabled"):
            raise ShellCheckFailure("SHELL_NAVIGATION", "ICON_COMPOUND_OR_STATE", root)
        for name in (images[0], images[2]):
            if name in icon_names:
                raise ShellCheckFailure("SHELL_NAVIGATION", "ICON_IMAGE_REUSED", root)
            icon_names.add(name)
            dimensions = tuple(int(root.tk.call("image", axis, name)) for axis in ("width", "height"))
            if dimensions != expected:
                raise ShellCheckFailure(
                    "SHELL_NAVIGATION", "ICON_SCALE_MISMATCH", root, geometry=(*dimensions, *expected),
                )

        font = style.lookup(item.cget("style") or "TButton", "font") or "TkDefaultFont"
        lines = displayed_text(item).split("\n")
        caption_width = max(int(root.tk.call("font", "measure", font, line)) for line in lines)
        line_height = int(root.tk.call("font", "metrics", font, "-linespace"))
        minimum_width = expected[0] + caption_width + 2 * padding[0]
        minimum_height = max(size, len(lines) * line_height) + 2 * padding[1]
        if item.winfo_width() < minimum_width or item.winfo_height() < minimum_height:
            raise ShellCheckFailure(
                "SHELL_NAVIGATION", "ICON_OR_CAPTION_CLIPPED", root,
                geometry=(item.winfo_width(), item.winfo_height(), minimum_width, minimum_height),
            )


# OpenAI-Codex_SourceCode04
def _check_native_shell_contract(root):
    """Read the owned application root's public Tk window manager state."""
    from tkinter import TclError

    if (root.winfo_exists() != 1 or root.winfo_toplevel() is not root
            or root.winfo_parent() != "" or root.winfo_manager() != "wm"):
        raise AssertionError("The application root is not a managed Tk top-level")
    if root.title() != "ShadowPlayer":
        raise AssertionError("The native shell title does not match the application")
    # Read the Tcl value directly: Tkinter's wrapper can turn a false value into None.
    override_value = root.tk.call("wm", "overrideredirect", str(root))
    try:
        override_redirect = root.tk.getboolean(override_value)
    except (TclError, TypeError, ValueError):
        raise AssertionError("The native shell override-redirect state is invalid") from None
    if override_redirect:
        raise AssertionError("The native shell bypasses its window manager")
    resize_axes = root.tk.splitlist(root.resizable())
    if len(resize_axes) != 2 or not all(root.tk.getboolean(value) for value in resize_axes):
        raise AssertionError("The native shell must be resizable on both axes")

    close_handler = root.protocol("WM_DELETE_WINDOW")
    if not isinstance(close_handler, str) or not close_handler.strip():
        raise AssertionError("The native shell close handler is missing")

    attributes = root.tk.splitlist(root.wm_attributes())
    if len(attributes) % 2:
        raise AssertionError("The native shell window attributes are malformed")
    values = dict(zip(attributes[::2], attributes[1::2], strict=True))
    if "-fullscreen" in values and root.tk.getboolean(values["-fullscreen"]):
        raise AssertionError("The native shell is fullscreen")
    if root.state() != "normal" or root.winfo_ismapped() != 1 or root.winfo_viewable() != 1:
        raise AssertionError("The native shell is not normally visible")


def _check_brand_icon_fallback(root):
    """Check the live photo retained after Tk accepts the app's PNG window icon."""
    from tkinter import TclError

    icon = getattr(root, "_shadowplayer_window_icon", None)
    if icon is None:
        # X11 cannot use the application's ICO file as a Tk bitmap.
        if str(root.tk.call("tk", "windowingsystem")) == "x11":
            raise ShellCheckFailure("SHELL_NATIVE", "BRAND_ICON_FALLBACK_MISSING", root)
        return
    try:
        name = str(icon)
        kind = str(root.tk.call("image", "type", name))
        size = tuple(int(root.tk.call("image", axis, name)) for axis in ("width", "height"))
    except (TclError, TypeError, ValueError):
        raise ShellCheckFailure("SHELL_NATIVE", "BRAND_ICON_PHOTO_UNAVAILABLE", root) from None
    if kind != "photo" or not all(0 < extent <= 46 for extent in size):
        raise ShellCheckFailure("SHELL_NATIVE", "BRAND_ICON_PHOTO_INVALID", root)


# OpenAI-Codex_SourceCode02: isolate the time spent in the single narrow locale exercise.
def check_shell_layout(root, labels, settings_label, *, layout_trace=None, locales_phase=None):
    """Exercise layout and optionally track the Windows driver's bounded Tk event processing."""
    if layout_trace is None:
        return _check_shell_layout(root, labels, settings_label, locales_phase=locales_phase)

    from tkinter import TclError

    def record_configure(event):
        widget = event.widget
        for _ in range(64):
            if widget is root:
                layout_trace.configured()
                return
            widget = getattr(widget, "master", None)
            if widget is None:
                return

    token = _LAYOUT_TRACE.set(layout_trace)
    binding = None
    try:
        binding = root.bind_class("all", "<Configure>", record_configure, add="+")
        return _check_shell_layout(root, labels, settings_label, locales_phase=locales_phase)
    finally:
        try:
            if binding:
                root._unbind(("bind", "all", "<Configure>"), binding)
        except TclError:
            pass  # A failure callback may already have destroyed this Tk interpreter.
        finally:
            _LAYOUT_TRACE.reset(token)


class _ConfigureScaleMetrics(NamedTuple):
    size: tuple[int, int]
    pixels_per_inch: float
    padding: tuple[int, ...]
    row_height: int


def _configure_scale_metrics(root, style):
    return _ConfigureScaleMetrics(
        (root.winfo_width(), root.winfo_height()), root.winfo_fpixels("1i"),
        _button_padding(root, style), root.winfo_pixels(style.lookup("Workspace.Treeview", "rowheight")),
    )


def _configure_scale_fields(before, after):
    def fields(metrics, label):
        width, height = metrics.size
        padding = ",".join(map(str, metrics.padding))
        return (f"{label}_wh={width}x{height} {label}_scale_pct={round(metrics.pixels_per_inch / 96 * 100)} "
                f"{label}_padding={padding} {label}_rowheight={metrics.row_height}")

    return f"{fields(before, 'from')} {fields(after, 'to')}"


def _fail_configure_scale(root, code, before, after):
    print(f"SHELL_TK_CONFIGURE_SCALE_FAILED code={code} {_configure_scale_fields(before, after)}",
          file=sys.stderr, flush=True)
    raise ShellCheckFailure(
        "SETTINGS_LAYOUT", code, root, target="TK_CONFIGURE",
        geometry=(*before.size, *after.size, *before.padding, *after.padding,
                  before.row_height, after.row_height),
    )


def _check_configure_scale(root, style, before, width, height, target_scaling):
    # OpenAI-Codex_SourceCode02: Observe the real resize before the test reapplies the theme.
    source_scale = max(0.75, before.pixels_per_inch / 96)
    if (before.size != (850, 540)
            or before.padding != (round(12 * source_scale), round(8 * source_scale))
            or before.row_height != round(30 * source_scale)):
        _fail_configure_scale(root, "DPI_CONFIGURE_BASELINE", before, _configure_scale_metrics(root, style))
    try:
        _resize(root, width, height)
    except AssertionError as error:
        # _resize uses a plain assertion for its own size deadline. Keep driver timeouts intact.
        if type(error) is not AssertionError:
            raise
        _fail_configure_scale(root, "DPI_CONFIGURE_RESIZE", before, _configure_scale_metrics(root, style))
    after = _configure_scale_metrics(root, style)
    actual_scaling = float(root.tk.call("tk", "scaling"))
    target_pixels = before.pixels_per_inch * 2
    if (abs(actual_scaling - target_scaling) > max(0.02, target_scaling * 0.01)
            or abs(after.pixels_per_inch - target_pixels) > max(1.0, target_pixels * 0.01)):
        _fail_configure_scale(root, "DPI_CONFIGURE_RATIO", before, after)
    target_scale = max(0.75, after.pixels_per_inch / 96)
    if (after.padding != (round(12 * target_scale), round(8 * target_scale))
            or any(new <= old for new, old in zip(after.padding, before.padding, strict=True))):
        _fail_configure_scale(root, "DPI_CONFIGURE_PADDING", before, after)
    if after.row_height != round(30 * target_scale) or after.row_height <= before.row_height:
        _fail_configure_scale(root, "DPI_CONFIGURE_ROWHEIGHT", before, after)
    return _configure_scale_fields(before, after)


def _check_shell_layout(root, labels, settings_label, *, locales_phase=None):
    """Exercise navigation focus at narrow and wide sizes and larger Tk scale."""
    from tkinter import ttk
    from shadowplayer_worker.app import desktop_theme, display_language

    _check_native_shell_contract(root)
    _check_brand_icon_fallback(root)

    geometry, maxsize = root.geometry(), root.maxsize()
    original_size = (root.winfo_width(), root.winfo_height())
    scaling = float(root.tk.call("tk", "scaling"))
    original_language = display_language.current()
    style = ttk.Style(root)
    original_theme = style.theme_use()
    original_dimensions = _theme_dimensions(root, style)
    initial_nav = _navigation_pages(root, labels)
    initial = next(label for label, item in initial_nav.items()
                   if str(item.cget("style")) == SELECTED_STYLE)
    initial_visibility = initial_nav[initial].winfo_viewable() == 1
    normal_narrow_pixels = None
    configure_scale_evidence = None
    content_skip_locales_checked = False
    previous_factor, previous_padding = 1.0, original_dimensions[0]
    try:
        root.maxsize(max(maxsize[0], 1600), max(maxsize[1], 900))
        for case, (width, height, factor) in enumerate(_LAYOUT_CASES, start=1):
            _layout_mark("theme", case=case, locale=original_language)
            before_configure = (_configure_scale_metrics(root, style)
                                if (width, height, factor) == (720, 540, 2.0) else None)
            target_scaling = scaling * factor
            root.tk.call("tk", "scaling", target_scaling)
            actual = float(root.tk.call("tk", "scaling"))
            if abs(actual - target_scaling) > max(0.02, target_scaling * 0.01):
                if before_configure is not None:
                    _fail_configure_scale(
                        root, "DPI_CONFIGURE_SCALE_REQUEST", before_configure, _configure_scale_metrics(root, style),
                    )
                raise AssertionError("Requested Tk scaling was not applied")
            if before_configure is not None:
                _layout_mark("configure_scale")
                configure_scale_evidence = _check_configure_scale(
                    root, style, before_configure, width, height, target_scaling,
                )
                _layout_mark("theme")
            desktop_theme.apply_desktop_theme(root, locale=display_language.current())
            _layout_mark("resize")
            if before_configure is None:
                _resize(root, width, height)
            else:
                _layout_update(root, idle_only=True)
            _layout_mark("navigation")
            # The 96-DPI design uses 12 by 8 pixels of button padding per edge.
            dpi_factor = max(0.75, root.winfo_fpixels("1i") / 96)
            expected_padding = (round(12 * dpi_factor), round(8 * dpi_factor))
            padding = _button_padding(root, style)
            if padding != expected_padding:
                raise AssertionError("Actual button padding did not match the requested display scale")
            if factor != previous_factor and any(
                (value - previous) * (factor - previous_factor) <= 0
                for value, previous in zip(padding, previous_padding)
            ):
                raise AssertionError("Button padding did not change with Tk scaling")
            previous_factor, previous_padding = factor, padding
            if display_language.current() != original_language:
                raise AssertionError("Scaling changed the display language")
            nav = _navigation_pages(root, labels)
            _set_navigation_visibility(root, nav[initial], False)
            if (width, factor) == (720, 2.0):
                _layout_mark("navigation_tab")
                _exercise_scaled_narrow_navigation(root, nav, initial)
            else:
                open_navigation(root, nav[initial])
            _check_navigation_icon_sizes(root, nav, dpi_factor, style, padding)
            settings = button(
                nav[initial].master, _shell_caption(settings_label), direct=True, allow_wrap=True,
            )
            _check_settings_button_size(settings, style, padding)
            if width == 720 or (width, factor) in ((1180, 1.5), (1600, 2.0)):
                _layout_mark("navigation_tab")
                _check_active_page_tab_order(root, labels, initial)
            if (width, factor) == (720, 1.0):
                pixels = root.winfo_fpixels("1i")
                if normal_narrow_pixels is None:
                    normal_narrow_pixels = pixels
                elif abs(pixels - normal_narrow_pixels) > 1.0:
                    raise AssertionError("Narrow window pixel scaling did not return to baseline")
            if width == 720:
                if (height, factor) == (540, 2.0):
                    _check_scaled_narrow_settings(root, nav[initial], settings_label)
                    if str(nav[initial].cget("style")) != SELECTED_STYLE:
                        raise AssertionError("Settings changed the active page")
                    with (nullcontext() if locales_phase is None else locales_phase()):
                        _check_narrow_locales(root, labels, initial, settings_label, style, padding)
                    content_skip_locales_checked = True
                    _layout_mark("home_links", locale=original_language)
                    _check_home_legal_links(root, labels, initial)
                continue  # Keep the existing navigation geometry cases below.
            root.focus_force()  # Only the hosted test's own Tk window.
            for item in (*nav.values(), settings):
                target_code = "SETTINGS_NAV" if item is settings else "NAV_FOCUS"
                reveal(root, item, focus=True, target=target_code)
                _layout_update(root)
                if root.focus_get() is not item:
                    raise AssertionError("Navigation focus did not reach the control")
            if str(nav[initial].cget("style")) != SELECTED_STYLE:
                raise AssertionError("Focus or resizing changed the active page")
    finally:
        _layout_mark("restore", case=0, locale=original_language)
        root.tk.call("tk", "scaling", scaling)
        if display_language.current() != original_language:
            display_language.select(original_language)
        desktop_theme.apply_desktop_theme(root, locale=original_language)
        if style.theme_use() != original_theme:
            style.theme_use(original_theme)
        root.maxsize(max(maxsize[0], 1600), max(maxsize[1], 900))
        _resize(root, *original_size, geometry=geometry)
        root.maxsize(*maxsize)
        _set_navigation_visibility(root, initial_nav[initial], initial_visibility)
        if abs(float(root.tk.call("tk", "scaling")) - scaling) > max(0.02, scaling * 0.01):
            raise AssertionError("Tk scaling was not restored")
        if (display_language.current() != original_language
                or _theme_dimensions(root, style) != original_dimensions):
            raise AssertionError("The shell theme dimensions or display language were not restored")
        if (root.winfo_width(), root.winfo_height()) != original_size or root.maxsize() != maxsize:
            raise AssertionError("Shell client size or maximum was not restored")
    if str(_navigation_pages(root, labels)[initial].cget("style")) != SELECTED_STYLE:
        raise AssertionError("Shell page changed during layout checks")
    _check_native_shell_contract(root)
    if configure_scale_evidence is None:
        raise ShellCheckFailure("SETTINGS_LAYOUT", "DPI_CONFIGURE_CASE_MISSING", root, target="TK_CONFIGURE")
    print(f"SHELL_TK_CONFIGURE_SCALE_OK {configure_scale_evidence}", flush=True)
    if getattr(root, "_hosted_content_skip_verified", False) is True:
        if not content_skip_locales_checked:
            _content_skip_failure(root, "SKIP_LOCALES_NOT_CHECKED", initial)
        del root._hosted_content_skip_verified
        print("CONTENT_SKIP_UI_OK pages=6", flush=True)


# OpenAI-Codex_SourceCode03
def check_ai_request_review(root, client_type):
    """Exercise the real review dialog with synthetic pixels and a denied transport."""
    from hashlib import sha256
    import tkinter as tk

    from PIL import Image, ImageDraw
    from shadowplayer_worker.app import display_language
    from shadowplayer_worker.perception.scope_reading import prepare_masked_png
    from shadowplayer_worker.providers.ai_assist import ProviderConfig
    from shadowplayer_worker.providers.ai_request_preview import build_request_review, review_ai_request

    stage = "AI_REQUEST_REVIEW"

    def require(condition, code):
        if not condition:
            raise ShellCheckFailure(stage, code, root)

    transport_calls = []

    def deny_transport(*_args, **_kwargs):
        transport_calls.append(True)
        raise AssertionError("Hosted review must not contact a provider")

    language = display_language.current()
    require(language in ("en-US", "en-GB"), "REVIEW_LANGUAGE_UNEXPECTED")
    left, right = (216, 41, 67), (27, 143, 206)
    dimensions = (480, 320)
    source_size = (640, 480)
    source_rect = (24, 20, 504, 340)
    masks = ((48, 40, 144, 120), (320, 184, 416, 264))
    config = ProviderConfig(
        "local", "http://127.0.0.1:11434/v1/chat/completions", "hosted-review-model",
        provider="custom", modality="vision",
    )
    purpose = "scope_reading"
    source_label = "Synthetic hosted colour blocks"
    try:
        with Image.new("RGB", dimensions, left) as image:
            draw = ImageDraw.Draw(image)
            draw.rectangle((240, 0, 479, 319), fill=right)
            for x0, y0, x1, y1 in masks:
                draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=(0, 0, 0))
            png = prepare_masked_png(image, mask_applied=True, masks=masks).png_bytes
        client = client_type(config, transport=deny_transport)
        prepared = client.prepare_request(png, {}, purpose=purpose)
        review = build_request_review(
            prepared, png, config=config, context={}, purpose=purpose, source_size=source_size,
            source_rect=source_rect, source_label=source_label, mask_count=len(masks),
        )
    except Exception:
        require(not transport_calls, "REVIEW_TRANSPORT_ATTEMPTED")
        raise ShellCheckFailure(stage, "REVIEW_FIXTURE_PREPARATION_FAILED", root) from None

    def label(dialog, expected, code):
        matches = [item for item in widgets(dialog)
                   if item.winfo_class() == "TLabel" and displayed_text(item) == expected]
        require(len(matches) == 1, code)
        reveal(dialog, matches[0], target="AI_REVIEW_LABEL")

    def photo(picture, item):
        handle = str(picture.itemcget(item, "image"))
        require(bool(handle), "REVIEW_PHOTO_MISSING")
        size = tuple(int(picture.tk.call("image", side, handle)) for side in ("width", "height"))
        require(tuple(picture.coords(item)) == (0.0, 0.0)
                and str(picture.itemcget(item, "anchor")) == "nw", "REVIEW_PHOTO_POSITION")
        return handle, size

    def check_preview(dialog, picture, item):
        zoom = button(dialog, "View at 1:1")
        reveal(dialog, zoom, target="AI_REVIEW_ZOOM")
        _, fit_size = photo(picture, item)
        width_limit = max(1, picture.winfo_width() - 4)
        fit_scale = min(width_limit / dimensions[0], 256 / dimensions[1])
        expected_fit = tuple(max(1, round(side * fit_scale)) for side in dimensions)
        require(fit_size == expected_fit and fit_size != dimensions, "REVIEW_FIT_SIZE")
        require(not zoom.instate(("disabled",)), "REVIEW_ZOOM_DISABLED")
        zoom.invoke()
        handle, zoom_size = photo(picture, item)
        require(displayed_text(zoom) == "Fit image" and zoom_size == dimensions, "REVIEW_ONE_TO_ONE")
        for x, y, expected in (
                (80, 80, (0, 0, 0)), (368, 220, (0, 0, 0)), (20, 80, left), (450, 220, right)):
            rgb = picture.tk.splitlist(picture.tk.call(handle, "get", x, y))
            require(tuple(map(int, rgb)) == expected, "REVIEW_MASK_OR_COLOUR")
        zoom.invoke()
        require(displayed_text(zoom) == "View at 1:1"
                and photo(picture, item)[1] == fit_size, "REVIEW_FIT_NOT_RESTORED")

    def check_details(dialog):
        label(dialog, f"Provider  Custom OpenAI-compatible endpoint\nEndpoint  {config.endpoint}\n"
              f"Model  {config.model}\nConnection mode  Local", "REVIEW_RECIPIENT_LABEL")
        label(dialog, f"Final masked PNG · {dimensions[0]}x{dimensions[1]}", "REVIEW_IMAGE_SIZE_LABEL")
        label(dialog, f"Local source  {source_label}", "REVIEW_SOURCE_LABEL")
        label(dialog, f"Request size: {len(prepared.body)} bytes · Image: {len(png)} bytes",
              "REVIEW_BYTE_COUNT_LABEL")
        details = button(dialog, "Show technical details")
        reveal(dialog, details, target="AI_REVIEW_DETAILS")
        require(not details.instate(("disabled",)), "REVIEW_DETAILS_DISABLED")
        details.invoke()
        require(displayed_text(details) == "Hide technical details", "REVIEW_DETAILS_NOT_OPEN")
        label(dialog,
              "Protocol  openai-chat\n"
              f"Request body SHA-256  {sha256(prepared.body).hexdigest()}\n"
              f"PNG SHA-256  {sha256(png).hexdigest()}\n"
              f"Source image {source_size[0]} × {source_size[1]}\n"
              f"Source rectangle {source_rect}\nExclusion masks {len(masks)}\n"
              "Source location, mask counts, earlier references and comparison summaries stay local.",
              "REVIEW_TECHNICAL_LABEL")

    review_deadline = time.monotonic() + 6.0
    for dismiss in ("ESCAPE", "REVOKE"):
        existing = set(root.winfo_children())
        timer = None
        failure = None
        dialog = None
        focused_cancel = False
        resized = False
        dispatched = False
        current = True
        revocation_seen = False
        checkpoint = "REVIEW_DIALOG_NOT_MAPPED"

        def owned_dialogs():
            return [child for child in root.winfo_children()
                    if child not in existing and isinstance(child, tk.Toplevel)]

        def is_current():
            nonlocal revocation_seen
            if not current:
                revocation_seen = True
            return current

        def close_on_failure(code):
            nonlocal failure
            if failure is None:
                failure = code
            for child in owned_dialogs():
                child.destroy()

        def poll():
            nonlocal timer, dialog, checkpoint, focused_cancel, resized, dispatched, current
            timer = None
            if failure is not None:
                return
            try:
                opened = owned_dialogs()
                require(len(opened) <= 1, "REVIEW_DIALOG_NOT_UNIQUE")
                if not opened or not opened[0].winfo_viewable():
                    timer = root.after(15, poll)
                    return
                dialog = opened[0]
                require(dialog.title() == "Review one request before sending", "REVIEW_DIALOG_TITLE")
                if not focused_cancel:
                    checkpoint = "REVIEW_INITIAL_CANCEL_FOCUS"
                    cancel = button(dialog, "Cancel")
                    focus = root.focus_get()
                    if focus is None or focus is dialog or focus.winfo_toplevel() is not dialog:
                        timer = root.after(15, poll)
                        return
                    require(focus is cancel and cancel.winfo_viewable()
                            and cancel.instate(("!disabled",)), checkpoint)
                    focused_cancel = True
                if dismiss == "ESCAPE" and not resized:
                    checkpoint = "REVIEW_NARROW_GEOMETRY"
                    resized = True
                    dialog.geometry("440x430")
                    timer = root.after_idle(poll)
                    return
                if dismiss == "ESCAPE" and (dialog.winfo_width(), dialog.winfo_height()) != (440, 430):
                    timer = root.after(15, poll)
                    return
                checkpoint = "REVIEW_IMAGE_NOT_RENDERED"
                pictures = [(canvas, item) for canvas in widgets(dialog) if isinstance(canvas, tk.Canvas)
                            for item in canvas.find_all() if canvas.type(item) == "image"]
                require(len(pictures) <= 1, "REVIEW_IMAGE_NOT_UNIQUE")
                if not pictures:
                    timer = root.after(15, poll)
                    return
                if dismiss == "ESCAPE":
                    checkpoint = "REVIEW_PREVIEW_CONTROLS"
                    check_preview(dialog, *pictures[0])
                    checkpoint = "REVIEW_DETAILS_CONTROLS"
                    check_details(dialog)
                    focus = root.focus_get()
                    require(focus is not None and focus.winfo_toplevel() is dialog,
                            "REVIEW_ESCAPE_FOCUS_LOST")
                    checkpoint = "REVIEW_ESCAPE_TIMEOUT"
                    focus.event_generate("<Escape>", when="tail")
                else:
                    checkpoint = "REVIEW_REVOKE_TIMEOUT"
                    current = False
                dispatched = True
            except ShellCheckFailure as error:
                close_on_failure(error.code if error.stage == stage else checkpoint)
            except Exception:
                close_on_failure(checkpoint)

        timer = root.after_idle(poll)
        deadline = root.after(3000, lambda: close_on_failure(checkpoint))
        try:
            decision = review_ai_request(root, review, is_current=is_current)
            remaining = owned_dialogs()
        finally:
            if timer is not None:
                root.after_cancel(timer)
            root.after_cancel(deadline)
            for child in owned_dialogs():
                child.destroy()
        require(not transport_calls, "REVIEW_TRANSPORT_ATTEMPTED")
        require(failure is None, failure)
        require(focused_cancel and dispatched and dialog is not None,
                "REVIEW_DID_NOT_RUN_TO_DISMISSAL")
        require(decision is False and not remaining and not dialog.winfo_exists(),
                "REVIEW_DISMISSAL_FAILED")
        require(dismiss != "REVOKE" or revocation_seen, "REVIEW_REVOCATION_NOT_OBSERVED")
    require(display_language.current() == language, "REVIEW_LANGUAGE_CHANGED")
    # OpenAI-Codex_SourceCode05: use the unused part of the two existing review deadlines.
    try:
        from verify_local_signal_wait import LocalSignalWaitCheckFailure, verify_local_signal_wait
    except ImportError:
        raise ShellCheckFailure(stage, "LOCAL_SIGNAL_WAIT_IMPORT", root) from None
    try:
        verify_local_signal_wait(root, deadline=review_deadline)
    except LocalSignalWaitCheckFailure as error:
        raise ShellCheckFailure(stage, error.args[0], root) from None


def check_update_refusal(root, language="en-US"):
    """Run the actual startup consent callback with a transport that must not run."""
    from unittest.mock import patch
    from shadowplayer_worker.app import update_ui

    class DeniedService:
        def __init__(self):
            self.calls = []

        def check(self, *args, **kwargs):
            self.calls.append("check")
            raise AssertionError("Update check ran without consent")

    service = DeniedService()
    decisions = []
    with patch("tkinter.messagebox.askyesno", return_value=False) as prompt, \
         patch.object(update_ui, "Thread", side_effect=AssertionError("Unexpected update worker")) as worker:
        cancel = update_ui.check_on_startup(
            root, current_version="1.0.1", platform="windows", channel="snapshot",
            permission=None, on_permission=decisions.append, language=language, service=service,
            permission_current=lambda: False,
        )
        root.update_idletasks()
        cancel()
        update_ui.check_on_startup(
            root, current_version="1.0.1", platform="windows", channel="snapshot",
            permission=False, on_permission=decisions.append, language=language, service=service,
        )()
        root.update_idletasks()
    if decisions != [False] or prompt.call_count != 1 or worker.called or service.calls:
        raise AssertionError("Update refusal did not close the authorization path")
    _check_manual_update_flow(root, language)
    _check_deferred_startup_update(root, language)


def _wait_for_update_ui(root, ready, *, failure="Hosted update dialog did not consume its synthetic result"):
    """Pump Tk with a bounded timer while the hosted UI reaches the expected state."""
    if _LAYOUT_TRACE.get() is not None:
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline:
            if not _layout_update(root, deadline=deadline):
                break
            if ready():
                return
            time.sleep(min(0.01, max(0, deadline - time.monotonic())))
        raise AssertionError(failure)

    import tkinter as tk

    finished = tk.BooleanVar(master=root, value=False)
    pending = None
    matched = False

    def poll():
        nonlocal pending, matched
        pending = None
        matched = ready()
        if matched:
            finished.set(True)
        else:
            pending = root.after(10, poll)

    timeout = root.after(2500, lambda: finished.set(True))
    pending = root.after_idle(poll)
    try:
        root.wait_variable(finished)
    finally:
        root.after_cancel(timeout)
        if pending is not None:
            root.after_cancel(pending)
    if not matched:
        raise AssertionError(failure)


def _update_dialog_owns_focus(root, dialog):
    focused = root.focus_get()
    return focused is not None and focused.winfo_toplevel() is dialog


def _pending_update_timers(root, tokens):
    pending = set(root.tk.splitlist(root.tk.call("after", "info")))
    return pending.intersection(tokens)


def _require_no_update_timers(root, tokens):
    if _pending_update_timers(root, tokens):
        raise AssertionError("The product close left a pending update timer")


def _discard_update_timers(root, tokens):
    for token in _pending_update_timers(root, tokens):
        root.after_cancel(token)


def _wait_for_verified_startup_summary(root, dialog, offer, translate):
    template = translate(
        "Source: {0}\nVersion: {1}\nPublisher: KingsleyHK0323 (unsigned)\n"
        "File: {2}\nSize: {3} bytes\nSHA-256: {4}",
    )
    expected = template.format(
        f"https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/{offer.tag}",
        offer.version, offer.name, offer.size, offer.sha256,
    )

    def exact_labels():
        if not dialog.winfo_exists():
            return []
        return [item for item in widgets(dialog) if item.winfo_class() == "TLabel"
                and item.winfo_toplevel() is dialog and displayed_text(item) == expected]

    def ready():
        return sum(item.winfo_viewable() == 1 for item in exact_labels()) == 1

    try:
        _wait_for_update_ui(root, ready)
    except AssertionError:
        if not dialog.winfo_exists():
            code = "OFFER_CLOSED_BEFORE_SUMMARY"
        else:
            visible = sum(item.winfo_viewable() == 1 for item in exact_labels())
            code = ("OFFER_SUMMARY_AMBIGUOUS" if visible > 1 else
                    "OFFER_SUMMARY_HIDDEN" if exact_labels() else "OFFER_SUMMARY_METADATA_MISMATCH")
        raise ShellCheckFailure("SHELL_UPDATE", code, root, target="STARTUP_OFFER") from None


def _check_deferred_startup_update(root, language):
    """Exercise the real startup scheduler while ordinary Tk navigation owns focus."""
    import sys
    import tkinter as tk
    from tkinter import filedialog, messagebox
    from unittest.mock import patch
    from shadowplayer_worker.app import update_service, update_ui

    platform, kind, filename = {
        "win32": ("windows", "setup", "ShadowPlayer_9.8.6_x64-setup.exe"),
        "linux": ("linux", "deb", "ShadowPlayer_9.8.6_amd64.deb"),
    }[sys.platform]
    offer = update_service.Offer(
        tag="Snapshot-v9.8.6", version="9.8.6", channel="snapshot", platform=platform, kind=kind,
        name=filename, size=1357, sha256="fedcba98" * 8,
        url=f"https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v9.8.6/{filename}",
    )
    actions = navigation(root, ("Home", "Teach"))
    translate = lambda key: update_ui.translate(key, language)
    title = translate("Software updates")
    expected_prompt = (
        translate("Allow automatic GitHub release checks at startup? Change this in Settings.")
        + "\n" + translate("GitHub will receive a request. No account token is sent.")
    )
    prompts, decisions, calls, dialogs = [], [], [], []
    workers, offer_attempts = [], []
    blocked = {"before_check": 0, "after_check": 0}
    startup_timers, dialog_timers, test_timers = set(), set(), set()
    original_parent_after = root.after
    original_window_after = tk.Toplevel.after
    original_open = update_ui.open_update_dialog
    opening = False
    cancel = None

    def selected(label):
        return str(actions[label].cget("style")) == SELECTED_STYLE

    def home_has_focus():
        focused = root.focus_get()
        return (selected("Home") and focused is not None and focused.winfo_toplevel() is root
                and root.grab_current() is None)

    def can_present():
        ready = home_has_focus()
        if not ready:
            blocked["after_check" if calls else "before_check"] += 1
        return ready

    def visit(label, *, by_keyboard=True):
        target = actions[label]
        open_navigation(root, target)
        reveal(root, target)
        if by_keyboard and root.focus_get() is not target:
            _tab_traversal(root, stop_at=target)
        target.invoke()
        root.update_idletasks()
        if not selected(label):
            raise AssertionError("Startup update test could not select the required page")

    def observe_parent_after(delay, callback=None, *args):
        token = original_parent_after(delay, callback, *args)
        if getattr(callback, "__module__", None) == update_ui.__name__:
            startup_timers.add(token)
        return token

    def observe_window_after(window, delay, callback=None, *args):
        token = original_window_after(window, delay, callback, *args)
        if callback is not None and window.master is root and (opening or window in dialogs):
            dialog_timers.add(token)
        return token

    def observe_offer(parent, **kwargs):
        nonlocal opening
        offer_attempts.append(True)
        if (parent is not root or len(offer_attempts) != 1 or not home_has_focus()
                or kwargs.get("platform") != platform or kwargs.get("kind") != kind
                or kwargs.get("_offer") is not offer):
            raise AssertionError("Startup offer was repeated or presented outside Home")
        opening = True
        try:
            dialog = original_open(parent, **kwargs)
        finally:
            opening = False
        dialogs.append(dialog)
        return dialog

    def ask(title_value, message, *, parent, default):
        prompts.append(True)
        if (len(prompts) != 1 or calls or not home_has_focus() or parent is not root or default != "no"
                or title_value != title or message != expected_prompt):
            raise AssertionError("Startup consent appeared before Home or appeared twice")
        # The product transfers the result on a later Tk poll. Leave Home at
        # idle after the explicit consent but before that result is presented.
        test_timers.add(root.after_idle(lambda: visit("Teach", by_keyboard=False)))
        return True

    def forbid(*_args, **_kwargs):
        raise AssertionError("Deferred startup fixture attempted a native operation")

    class StartupService:
        def check(self, current, *, platform, channel, kind, consent, cancel):
            calls.append("check")
            if (calls != ["check"] or decisions != [True] or (current, platform, channel, kind)
                    != ("1.0.1", offer.platform, offer.channel, offer.kind)
                    or consent is not True or cancel.is_set()):
                raise AssertionError("Deferred startup issued an unexpected release check")
            return offer

        def download(self, *_args, **_kwargs):
            calls.append("download")
            return forbid()

        def install(self, *_args, **_kwargs):
            calls.append("install")
            return forbid()

    class InlineWorker:
        def __init__(self, *, target, daemon):
            if not callable(target) or daemon is not True or workers:
                raise AssertionError("Deferred startup attempted an extra worker")
            workers.append(self)
            self.target = target
            self.started = False

        def start(self):
            if self.started:
                raise AssertionError("Deferred startup restarted a worker")
            self.started = True
            self.target()

    with (
        patch.object(root, "after", observe_parent_after),
        patch.object(tk.Toplevel, "after", observe_window_after),
        patch.object(update_ui, "open_update_dialog", observe_offer),
        patch.object(update_ui, "Thread", InlineWorker),
        patch.object(messagebox, "askyesno", side_effect=ask),
        patch.object(filedialog, "askdirectory", side_effect=forbid) as directory_picker,
        patch.object(update_service.HttpTransport, "open", side_effect=forbid) as network,
        patch.object(update_service, "launch_installer", side_effect=forbid) as launch,
    ):
        try:
            visit("Teach")
            cancel = update_ui.check_on_startup(
                root, current_version="1.0.1", platform=platform, channel="snapshot",
                permission=None, on_permission=decisions.append, language=language,
                service=StartupService(), kind=kind,
                permission_current=lambda: decisions == [True], can_present=can_present,
            )
            _wait_for_update_ui(root, lambda: blocked["before_check"] >= 2)
            if not selected("Teach") or prompts or decisions or workers or calls or offer_attempts:
                raise AssertionError("Startup acted while initial presentation was deferred")

            visit("Home")
            _wait_for_update_ui(root, lambda: blocked["after_check"] >= 2)
            if (not selected("Teach") or prompts != [True] or decisions != [True]
                    or calls != ["check"] or len(workers) != 1 or offer_attempts):
                raise AssertionError("Startup began a second check or exposed its deferred offer")

            visit("Home")
            opener = root.focus_get()
            if opener is not actions["Home"]:
                raise AssertionError("Startup did not regain real Home navigation focus")
            _wait_for_update_ui(root, lambda: len(dialogs) == 1 and dialogs[0].winfo_viewable())
            dialog = dialogs[0]
            _wait_for_update_ui(root, lambda: _update_dialog_owns_focus(root, dialog))
            download = button(dialog, translate("Download"))
            install = button(dialog, translate("Open installer"))
            if (dialog.title() != title or download.instate(("disabled",))
                    or not install.instate(("disabled",))):
                raise AssertionError("Deferred startup offer exposed the wrong actions")
            _wait_for_verified_startup_summary(root, dialog, offer, translate)
            button(dialog, translate("Cancel")).invoke()
            if dialog.winfo_exists():
                raise AssertionError("Deferred startup offer did not close")
            _require_no_update_timers(root, startup_timers | dialog_timers)
            _wait_for_update_ui(root, lambda: root.focus_get() is opener)
            _require_no_update_timers(root, startup_timers | dialog_timers)
            if (not selected("Home") or prompts != [True] or decisions != [True]
                    or calls != ["check"] or len(workers) != 1 or offer_attempts != [True]
                    or len(dialogs) != 1):
                raise AssertionError("Resuming Home repeated the startup prompt, check or offer")
            directory_picker.assert_not_called()
            network.assert_not_called()
            launch.assert_not_called()
        finally:
            # Cancel the fixture after the ordinary close has been judged.
            if cancel is not None:
                cancel()
            for dialog in reversed(dialogs):
                if dialog.winfo_exists():
                    dialog.destroy()
            _discard_update_timers(root, startup_timers | dialog_timers | test_timers)


def _check_manual_update_flow(root, language):
    """Use the live Home entry and Tk dialog with no native worker or file effects."""
    from collections import deque
    import os
    from pathlib import Path
    import sys
    import tempfile
    import tkinter as tk
    from tkinter import filedialog, messagebox
    from unittest.mock import patch
    from shadowplayer_worker.app import desktop_shell, update_service, update_ui

    platform, kind, format_labels, filename = {
        "win32": ("windows", "setup", ("Windows setup (EXE)", "Windows Installer (MSI)"),
                  "ShadowPlayer_9.8.7_x64-setup.exe"),
        "linux": ("linux", "deb", ("Debian package (DEB)", "Linux archive (tar.gz)"),
                  "ShadowPlayer_9.8.7_amd64.deb"),
    }[sys.platform]
    runner_temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    if not runner_temp.is_dir() or not root.winfo_viewable():
        raise AssertionError("Hosted update fixture is unavailable")
    selected_home = navigation(root, ("Home",))["Home"]
    if str(selected_home.cget("style")) != SELECTED_STYLE:
        raise AssertionError("Hosted update check must start from Home")
    previous_focus = root.focus_get()
    if previous_focus is not None and previous_focus.winfo_toplevel() is not root:
        raise AssertionError("Hosted update check started with focus outside the main window")
    offer = update_service.Offer(
        tag="Snapshot-v9.8.7", version="9.8.7", channel="snapshot", platform=platform, kind=kind,
        name=filename, size=2468, sha256="abcd" * 16,
        url=f"https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v9.8.7/{filename}",
    )
    translate = lambda key: update_ui.translate(key, language)
    title = translate("Software updates")
    check_prompt = (translate("Allow a GitHub release check?") + "\n"
                    + translate("GitHub will receive a request. No account token is sent."))
    expected_details = (
        "Source: https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/Snapshot-v9.8.7\n"
        f"Version: 9.8.7\nPublisher: KingsleyHK0323 (unsigned)\n"
        f"File: {filename}\nSize: 2468 bytes\nSHA-256: {offer.sha256}"
    )
    download_prompt = expected_details + "\n\n" + translate("Download this file to a folder you choose?")
    install_prompt = expected_details + "\n\n" + translate("Open the verified installer now?")
    prompts = deque((
        (check_prompt, False, ()),
        (check_prompt, True, ()),
        (download_prompt, False, ("check",)),
        (download_prompt, True, ("check",)),
        (download_prompt, True, ("check",)),
        (install_prompt, False, ("check", "download")),
    ))
    calls = []
    workers = []
    dialogs = []
    timers = {}
    parent_timers = set()
    opening = False
    chosen_folders = []
    compact_dialog = None
    regular_size = None
    busy_checks = []
    busy_errors = []
    original_dialog = update_ui.open_update_dialog
    original_after = tk.Toplevel.after
    original_parent_after = root.after

    def observe_parent_after(delay, callback=None, *args):
        token = original_parent_after(delay, callback, *args)
        if getattr(callback, "__module__", None) == update_ui.__name__:
            parent_timers.add(token)
        return token

    def observe_after(window, delay, callback=None, *args):
        token = original_after(window, delay, callback, *args)
        if callback is not None and window.master is root and (opening or window in dialogs):
            timers.setdefault(window, set()).add(token)
        return token

    def check_closed(window, opener):
        if window.winfo_exists():
            raise AssertionError("Manual update window did not close")
        tokens = parent_timers.union(timers.get(window, ()))
        _require_no_update_timers(root, tokens)
        _wait_for_update_ui(root, lambda: root.focus_get() is opener)
        _require_no_update_timers(root, parent_timers.union(timers.get(window, ())))

    def observe_dialog(parent, **kwargs):
        nonlocal opening
        if parent is not root or kwargs.get("platform") != platform or kwargs.get("channel") != "snapshot":
            raise AssertionError("Home opened an update dialog with an unexpected identity")
        if kwargs.get("service") is not None or kwargs.get("kind") is not None:
            raise AssertionError("Manual update dialog did not use its default package selection")
        opening = True
        try:
            window = original_dialog(parent, **kwargs)
        finally:
            opening = False
        dialogs.append(window)
        return window

    def no_native_operation(*_args, **_kwargs):
        raise AssertionError("Hosted update attempted a native operation")

    def ask(title_value, message, *, parent, default):
        if (not prompts or title_value != title or not dialogs or message != check_prompt
                or parent is not dialogs[-1] or default != "no"):
            raise AssertionError("Unexpected hosted update confirmation")
        expected, result, before = prompts.popleft()
        if message != expected or tuple(calls) != before:
            raise AssertionError("Hosted update acted before its confirmation")
        return result

    # OpenAI-Codex_SourceCode05: check the fixed footer before the inline worker publishes its result.
    def check_busy_footer(dialog, key):
        dialog.update_idletasks()
        owned = [item for item in widgets(dialog) if item.winfo_toplevel() is dialog]
        viewports = [item for item in owned if item.winfo_class() == "Canvas" and item.winfo_viewable()]
        indicators = [
            item for item in owned if item.winfo_class() == "TLabel" and item.winfo_viewable()
            and _caption_matches(displayed_text(item), translate(key))
        ]
        if len(viewports) != 1 or len(indicators) != 1:
            raise AssertionError("Busy update indicator or content viewport was not unique")
        viewport, = viewports
        indicator, = indicators
        cancel = button(dialog, translate("Cancel"), allow_wrap=True)
        if (dialog.winfo_width() >= regular_size[0] or dialog.winfo_height() >= regular_size[1]
                or not _inside(viewport, dialog)):
            raise AssertionError("Busy update did not keep a short, narrow dialog")

        def fixed_rect(control):
            ancestor = control.master
            while ancestor is not None and ancestor is not dialog:
                if ancestor.winfo_class() == "Canvas" or not _inside(control, ancestor):
                    raise AssertionError("Busy update footer was clipped or inside scrolling content")
                ancestor = ancestor.master
            if (ancestor is not dialog or not _inside(control, dialog)
                    or control.winfo_height() < max(2, control.winfo_reqheight())
                    or control.winfo_width() < max(2, control.winfo_reqwidth())
                    or control.winfo_rooty() < viewport.winfo_rooty() + viewport.winfo_height()):
                raise AssertionError("Busy update footer was outside the fixed dialog area")
            return _relative_bounds(control, dialog)[:4]

        def measure_footer():
            status_rect, cancel_rect = fixed_rect(indicator), fixed_rect(cancel)
            x, y, width, height = status_rect
            cx, cy, cancel_width, cancel_height = cancel_rect
            if (max(x, cx) < min(x + width, cx + cancel_width)
                    and max(y, cy) < min(y + height, cy + cancel_height)):
                raise AssertionError("Busy update indicator overlapped Cancel")
            if cancel.instate(("disabled",)):
                raise AssertionError("Cancel was unavailable during the update")
            return status_rect, cancel_rect

        original_top = viewport.yview()[0]
        try:
            viewport.yview_moveto(1.0)
            dialog.update_idletasks()
            bottom_view = viewport.yview()
            bottom_footer = measure_footer()
            viewport.yview_moveto(0.0)
            dialog.update_idletasks()
            top_view = viewport.yview()
            top_footer = measure_footer()
            if (not top_view[0] < bottom_view[0] or top_view[0] != 0.0 or bottom_view[1] != 1.0
                    or top_footer != bottom_footer):
                raise AssertionError("Scrolling the update content did not leave the footer fixed")
        finally:
            viewport.yview_moveto(original_top)
            dialog.update_idletasks()

    def require_busy_footer(*expected):
        if busy_errors:
            raise AssertionError(busy_errors[0])
        if tuple(busy_checks) != expected:
            raise AssertionError("The expected busy update states were not checked")

    class InlineWorker:
        def __init__(self, *, target, daemon):
            if daemon is not True or not callable(target):
                raise AssertionError("Unexpected hosted update worker")
            self.target = target
            self.started = False
            workers.append(self)

        def start(self):
            if self.started:
                raise AssertionError("Hosted update worker started twice")
            self.started = True
            if dialogs and dialogs[-1] is compact_dialog:
                operation, key = (("check", "Checking for updates…") if not calls
                                  else ("download", "Downloading and verifying…"))
                try:
                    check_busy_footer(compact_dialog, key)
                except AssertionError as error:
                    busy_errors.append(str(error))
                except tk.TclError:
                    busy_errors.append("Tk could not read the busy update footer")
                else:
                    busy_checks.append(operation)
            self.target()

    with tempfile.TemporaryDirectory(prefix="shadowplayer-ui-update-", dir=runner_temp) as temporary:
        folder = Path(temporary).resolve(strict=True)
        if folder.parent != runner_temp or tuple(folder.iterdir()):
            raise AssertionError("Hosted update fixture is outside runner isolation")
        verified = update_service.Verified(offer=offer, path=folder / filename)
        expected_folders = ("", str(folder))
        folder_answers = deque(expected_folders)

        def choose_folder(*, parent, title, mustexist):
            if (not folder_answers or parent is not dialogs[-1] or mustexist is not True
                    or title != translate("Choose download folder") or calls != ["check"]):
                raise AssertionError("Unexpected hosted update folder selection")
            value = folder_answers.popleft()
            chosen_folders.append(value)
            return value

        class SyntheticProcess:
            def wait(self, *, timeout):
                if (timeout != 0.25 or calls != ["check", "download", "install"]
                        or service.cancellation.is_set()):
                    raise AssertionError("Synthetic installer wait received an invalid request")
                calls.append("wait")
                return 0

        class SyntheticService:
            def __init__(self, *, allow_handoff=False):
                self.allow_handoff = allow_handoff
                self.cancellation = None
                self.handoffs = []

            def check(self, current, *, platform, channel, kind, consent, cancel):
                if ((platform, channel, kind) != (offer.platform, offer.channel, offer.kind)
                        or not isinstance(current, str) or not current or current == offer.version
                        or consent is not True or type(cancel) is not update_service.UpdateCancellation
                        or cancel.is_set() or calls):
                    raise AssertionError("Synthetic update check received an invalid request")
                self.cancellation = cancel
                calls.append("check")
                return offer

            def download(self, current_offer, destination, *, consent, cancel):
                if (current_offer is not offer or destination != str(folder)
                        or consent is not True or cancel is not self.cancellation
                        or cancel.is_set() or calls != ["check"]
                        or tuple(chosen_folders) != expected_folders or tuple(folder.iterdir())):
                    raise AssertionError("Synthetic download received an invalid request")
                calls.append("download")
                return verified

            def install(self, result, *, consent, cancel):
                if not self.allow_handoff:
                    calls.append("install")
                    return no_native_operation()
                if (result is not verified or consent is not True or cancel is not self.cancellation
                        or cancel.is_set() or calls != ["check", "download"] or self.handoffs
                        or tuple(folder.iterdir())):
                    raise AssertionError("Synthetic installer handoff received an invalid request")
                self.handoffs.append(result)
                calls.append("install")
                return SyntheticProcess()

        service = SyntheticService()

        def open_from_home(*, compact=False):
            nonlocal compact_dialog, regular_size
            # Wrapping can insert a newline without changing the button's label.
            home_label = desktop_shell.update_text("Check for updates…", language)
            matches = [item for item in widgets(root)
                       if item.winfo_class() == "TButton" and item.winfo_viewable()
                       and " ".join(displayed_text(item).split()) == home_label]
            if len(matches) != 1:
                raise AssertionError("Home update entry is missing or ambiguous")
            home_button = matches[0]
            reveal(root, home_button)
            if root.focus_get() is not home_button:
                _tab_traversal(root, stop_at=home_button)
            opened_before = len(dialogs)
            home_button.invoke()
            root.update()
            if len(dialogs) != opened_before + 1 or dialogs[-1].title() != title:
                raise AssertionError("Home did not open the real update dialog")
            dialog = dialogs[-1]
            if compact:
                compact_dialog = dialog
                regular_size = dialog.winfo_width(), dialog.winfo_height()
                min_width, min_height = dialog.minsize()
                cancel = button(dialog, translate("Cancel"), allow_wrap=True)
                width = max(280, min_width)
                height = min_height + cancel.winfo_reqheight()
                if width >= regular_size[0] or height >= regular_size[1]:
                    raise AssertionError("The update fixture could not be made short and narrow")
                dialog.geometry(f"{width}x{height}")
            _wait_for_update_ui(
                root, lambda: _update_dialog_owns_focus(root, dialog)
                and (not compact or (dialog.winfo_width(), dialog.winfo_height()) == (width, height)),
            )
            radios = [item for item in widgets(dialog) if item.winfo_class() == "TRadiobutton"]
            if (len(radios) != 2 or tuple(displayed_text(item) for item in radios)
                    != tuple(translate(label) for label in format_labels)
                    or str(radios[0].cget("value")) != kind
                    or str(dialog.getvar(radios[0].cget("variable"))) != kind
                    or radios[0].cget("variable") != radios[1].cget("variable")):
                raise AssertionError("Update dialog selected the wrong default package")
            return dialog, home_button

        def enabled(control):
            return not control.instate(("disabled",))

        def contains_label(dialog, text):
            return any(item.winfo_class() == "TLabel" and item.winfo_viewable()
                       and displayed_text(item) == text for item in widgets(dialog))

        def review_package(owner, action, expected_message):
            # OpenAI-Codex_SourceCode01: drive the real modal while its owner waits.
            if not prompts or owner is not dialogs[-1]:
                raise AssertionError("Unexpected hosted package review")
            expected, approve, before = prompts.popleft()
            if expected != expected_message or tuple(calls) != before:
                raise AssertionError("Hosted update acted before its package review")
            existing = set(owner.winfo_children())
            deadline = time.monotonic() + 2.5
            pending = None
            failure = None
            answered = False

            def owned_reviews():
                return [item for item in owner.winfo_children() if item not in existing
                        and isinstance(item, tk.Toplevel) and item.master is owner]

            def named_control(review, name, kind):
                matches = [item for item in widgets(review) if item.winfo_toplevel() is review
                           and item.winfo_name() == name and item.winfo_class() == kind]
                if len(matches) != 1:
                    raise AssertionError("Hosted package review control is missing or ambiguous")
                return matches[0]

            def answer():
                nonlocal pending, failure, answered
                pending = None
                reviews = []
                try:
                    if not owner.winfo_exists():
                        raise AssertionError("Hosted package review owner was closed")
                    reviews = owned_reviews()
                    if len(reviews) > 1:
                        raise AssertionError("Hosted package review is not unique")
                    if time.monotonic() >= deadline:
                        raise AssertionError("Hosted package review did not become ready")
                    if not reviews or not reviews[0].winfo_viewable():
                        pending = root.after(10, answer)
                        return
                    review = reviews[0]
                    if review.title() != title or str(review.transient()) != str(owner):
                        raise AssertionError("Hosted package review has an unexpected owner or title")
                    summary = named_control(review, "package_review_text", "Text")
                    no = named_control(review, "package_review_no", "TButton")
                    yes = named_control(review, "package_review_accept", "TButton")
                    if (review.grab_current() is not review or review.focus_get() is not no
                            or not all(item.winfo_viewable() for item in (summary, no, yes))):
                        pending = root.after(10, answer)
                        return
                    if (summary.get("1.0", "end-1c") != expected or str(summary.cget("state")) != "disabled"
                            or str(summary.cget("wrap")) != "char"
                            or displayed_text(no) != translate("No") or str(no.cget("default")) != "active"
                            or displayed_text(yes) != displayed_text(action)
                            or not enabled(no) or not enabled(yes) or tuple(calls) != before):
                        raise AssertionError("Hosted package review changed the verified details or default decision")
                    if approve:
                        yes.invoke()
                    else:
                        no.event_generate("<KeyPress-Return>", when="now")
                    if review.winfo_exists():
                        raise AssertionError("Hosted package review did not dismiss after the decision")
                    answered = True
                except Exception as error:
                    failure = (error if isinstance(error, AssertionError) else
                               AssertionError("Unexpected hosted package review exception"))
                    if not reviews and owner.winfo_exists():
                        owner.destroy()
                    for review in reviews:
                        if review.winfo_exists():
                            review.destroy()

            pending = root.after(0, answer)
            try:
                action.invoke()
            finally:
                if pending is not None:
                    root.after_cancel(pending)
                if owner.winfo_exists():
                    for review in owned_reviews():
                        review.destroy()
            if failure is not None:
                raise failure
            if not answered:
                raise AssertionError("Hosted update did not show a package review")

        with (
            patch.object(update_ui, "open_update_dialog", observe_dialog),
            patch.object(update_ui, "UpdateService", side_effect=lambda: service),
            patch.object(update_ui, "Thread", InlineWorker),
            patch.object(update_service.HttpTransport, "open", side_effect=no_native_operation) as network,
            patch.object(update_service, "launch_installer", side_effect=no_native_operation) as launch,
            patch.object(messagebox, "askyesno", side_effect=ask),
            patch.object(filedialog, "askdirectory", side_effect=choose_folder),
            patch.object(root, "after", observe_parent_after),
            patch.object(tk.Toplevel, "after", observe_after),
        ):
            try:
                rejected, rejected_opener = open_from_home()
                if calls or workers:
                    raise AssertionError("Opening the update dialog started an operation")
                button(rejected, translate("Check selected package")).invoke()
                if calls or workers:
                    raise AssertionError("Refusing the release check started an operation")
                check_closed(rejected, rejected_opener)

                dialog, opener = open_from_home(compact=True)
                check = button(dialog, translate("Check selected package"))
                download = button(dialog, translate("Download"))
                install = button(dialog, translate("Open installer"))
                if not enabled(check) or enabled(download) or enabled(install) or calls or workers:
                    raise AssertionError("Update actions were enabled before a release check")
                check.invoke()
                require_busy_footer("check")
                _wait_for_update_ui(root, lambda: contains_label(dialog, expected_details))
                if calls != ["check"] or len(workers) != 1 or not enabled(download) or enabled(install):
                    raise AssertionError("A confirmed release check started a second action")

                review_package(dialog, download, download_prompt)
                if calls != ["check"] or len(workers) != 1 or chosen_folders or not enabled(download):
                    raise AssertionError("Refusing download reached the folder or worker")
                review_package(dialog, download, download_prompt)
                if (calls != ["check"] or len(workers) != 1
                        or chosen_folders != [""] or not enabled(download) or enabled(install)):
                    raise AssertionError("Cancelling folder selection reached the download worker")
                review_package(dialog, download, download_prompt)
                require_busy_footer("check", "download")
                _wait_for_update_ui(root, lambda: enabled(install))
                if (calls != ["check", "download"] or len(workers) != 2 or enabled(download)
                        or not contains_label(dialog, str(verified.path)) or tuple(folder.iterdir())):
                    raise AssertionError("The synthetic verified download was not displayed safely")

                review_package(dialog, install, install_prompt)
                if calls != ["check", "download"] or len(workers) != 2:
                    raise AssertionError("Refusing installer confirmation reached the install worker")
                button(dialog, translate("Cancel")).invoke()
                if (prompts or folder_answers or calls != ["check", "download"]
                        or tuple(folder.iterdir())):
                    raise AssertionError("Cancelling the verified dialog did not preserve isolation")
                check_closed(dialog, opener)
                network.assert_not_called()
                launch.assert_not_called()

                # Exercise affirmative handoff independently. OpenAI-Codex_SourceCode02
                calls.clear()
                workers.clear()
                chosen_folders.clear()
                expected_folders = (str(folder),)
                folder_answers.extend(expected_folders)
                prompts.extend((
                    (check_prompt, True, ()),
                    (download_prompt, True, ("check",)),
                    (install_prompt, True, ("check", "download")),
                ))
                service = SyntheticService(allow_handoff=True)
                verified = update_service.Verified(offer=offer, path=folder / filename)

                dialog, opener = open_from_home()
                check = button(dialog, translate("Check selected package"))
                download = button(dialog, translate("Download"))
                install = button(dialog, translate("Open installer"))
                if not enabled(check) or enabled(download) or enabled(install) or calls or workers:
                    raise AssertionError("Affirmative update was enabled before a release check")
                check.invoke()
                _wait_for_update_ui(root, lambda: contains_label(dialog, expected_details))
                if calls != ["check"] or len(workers) != 1 or not enabled(download) or enabled(install):
                    raise AssertionError("Affirmative release check bypassed a confirmation")

                review_package(dialog, download, download_prompt)
                _wait_for_update_ui(root, lambda: enabled(install))
                if (calls != ["check", "download"] or len(workers) != 2 or service.handoffs
                        or enabled(download) or not contains_label(dialog, str(verified.path))):
                    raise AssertionError("Verified download bypassed installer confirmation")

                review_package(dialog, install, install_prompt)
                if enabled(install) or enabled(download):
                    raise AssertionError("Update commands remained enabled during handoff")
                install.invoke()
                ready_text = translate(
                    "Opening was requested. Follow the system prompts. Installation is not confirmed."
                )
                radios = [item for item in widgets(dialog) if item.winfo_class() == "TRadiobutton"]
                # The package controls are disabled while the process-result worker is pending.
                _wait_for_update_ui(root, lambda: contains_label(dialog, ready_text)
                                    and len(radios) == 2 and all(enabled(radio) for radio in radios))
                expected_calls = ["check", "download", "install", "wait"]
                if (calls != expected_calls or len(workers) != 4
                        or len(service.handoffs) != 1 or service.handoffs[0] is not verified
                        or enabled(install) or enabled(download) or not contains_label(dialog, str(verified.path))):
                    raise AssertionError("Affirmative handoff did not complete exactly once")

                # Invoke the Tcl callbacks directly to verify that stale actions remain inert.
                dialog.tk.call(install.cget("command"))
                dialog.tk.call(download.cget("command"))
                button(dialog, translate("Cancel")).invoke()
                if (prompts or folder_answers or calls != expected_calls or len(workers) != 4
                        or not service.cancellation.is_set() or tuple(folder.iterdir())):
                    raise AssertionError("Completed handoff allowed replay or left the fixture active")
                check_closed(dialog, opener)
                network.assert_not_called()
                launch.assert_not_called()
            finally:
                # Cleanup after the direct close, focus and timer assertions.
                for dialog in reversed(dialogs):
                    if dialog.winfo_exists():
                        dialog.destroy()
                _discard_update_timers(root, parent_timers.union(*timers.values()))

    responsive = []
    root.after_idle(lambda: responsive.append(True))
    root.update_idletasks()
    if (responsive != [True] or not root.winfo_viewable()
            or str(selected_home.cget("style")) != SELECTED_STYLE):
        raise AssertionError("The main window did not recover after the update dialog")


def check_update_settings(dialog, language):
    """Check the actual Settings controls without changing consent or starting a check."""
    from shadowplayer_worker.app.desktop_shell import update_text

    controls = tuple(widget for widget in widgets(dialog) if widget.winfo_toplevel() is dialog)
    checkbox = update_text("Allow automatic update checks", language)
    action = update_text("Check for updates and manage automatic checks…", language)
    explanations = (
        update_text("Automatic checks are optional. Downloads and installation require separate confirmation.", language),
        update_text("Turning off automatic checks stops them now. Turning them on takes effect on the next launch.", language),
    )
    statuses = {update_text(key, language) for key in (
        "Automatic checks have not been chosen.", "Automatic checks are off.",
        "Automatic checks are enabled.", "Automatic checks are enabled for the next launch.",
    )}
    if sum(w.winfo_class() == "TCheckbutton" and _caption_matches(displayed_text(w), checkbox)
           for w in controls) != 1:
        raise AssertionError("Update permission control is missing or ambiguous")
    if sum(w.winfo_class() == "TButton" and _caption_matches(displayed_text(w), action)
           for w in controls) != 1:
        raise AssertionError("Update action is missing or ambiguous")
    labels = [displayed_text(w) for w in controls if w.winfo_class() == "TLabel"]
    if any(labels.count(text) != 1 for text in explanations) or sum(text in statuses for text in labels) != 1:
        raise AssertionError("Update disclosure or status is missing or ambiguous")


# Signature: OpenAI-Codex_SourceCode02
# Signature: OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_SC04e
# Signature: OpenAI-Codex_SC04f
# Signature: OpenAI-Codex_SC04j
# Signature: OpenAI-Codex_SourceCode01
