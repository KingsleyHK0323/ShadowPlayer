"""Explicit, local joystick testing in the Teach input settings dialog."""

import sys
from time import monotonic
from tkinter import TclError, ttk

from shadowplayer_worker.app import display_language
from shadowplayer_worker.app.training_ui import bind_training_wrap, training_text
from shadowplayer_worker.devices.input_devices import JOYSTICK_SOURCES, WinMMJoystickBackend
from shadowplayer_worker.devices.joystick_check import JoystickCheck, POLL_MS


_LANGUAGES = {"en-US": 0, "en-GB": 1, "zh-HK": 2, "zh-TW": 3, "zh-CN": 4}
_COPY = {
    "title": ("Joystick input test", "Joystick input test", "搖桿輸入測試", "搖桿輸入測試", "摇杆输入测试"),
    "help": (
        "Choose one checked joystick source and start a live test of its slot. The test stops after 15 seconds or when focus leaves this area. Stop or press Esc at any time. Readings are never saved, taught, or sent to a game.",
        "Choose one checked joystick source and start a live test of its slot. The test stops after 15 seconds or when focus leaves this area. Stop or press Esc at any time. Readings are never saved, taught, or sent to a game.",
        "選擇一個已剔選的搖桿來源，然後開始即時測試該插槽。15 秒後或焦點離開此區即停止。可隨時按「停止測試」或 Esc。讀數不會儲存、用於示範教學或傳送到遊戲。",
        "選擇一個已勾選的搖桿來源，然後開始即時測試該插槽。15 秒後或焦點離開此區即停止。可隨時按「停止測試」或 Esc。讀值不會儲存、用於示範教學或傳送到遊戲。",
        "选择一个已勾选的摇杆来源，然后开始实时测试该插槽。15 秒后或焦点离开此区域即停止。可随时按“停止测试”或 Esc。读数不会保存、用于示范教学或发送到游戏。",
    ),
    "start": ("Start test", "Start test", "開始測試", "開始測試", "开始测试"),
    "stop": ("Stop test", "Stop test", "停止測試", "停止測試", "停止测试"),
    "idle": ("Choose a joystick source to test.", "Choose a joystick source to test.", "請選擇要測試的搖桿來源。", "請選擇要測試的搖桿來源。", "请选择要测试的摇杆来源。"),
    "running": ("Reading the selected slot…", "Reading the selected slot…", "正在讀取所選插槽…", "正在讀取所選插槽…", "正在读取所选插槽…"),
    "stopped": ("Test stopped. Start again to read the slot.", "Test stopped. Start again to read the slot.", "測試已停止。再次開始才會讀取插槽。", "測試已停止。再次開始才會讀取插槽。", "测试已停止。再次开始才会读取插槽。"),
    "expired": ("The 15-second test ended.", "The 15-second test ended.", "15 秒測試已結束。", "15 秒測試已結束。", "15 秒测试已结束。"),
    "unavailable": ("The slot is unavailable or disconnected.", "The slot is unavailable or disconnected.", "插槽無法使用或已斷線。", "插槽無法使用或已中斷連線。", "插槽无法使用或已断开。"),
    "busy": ("The test could not start. A previous read may still be finishing.", "The test could not start. A previous read may still be finishing.", "無法開始測試。先前的讀取可能仍未結束。", "無法開始測試。先前的讀取可能尚未結束。", "无法开始测试。先前的读取可能尚未结束。"),
    "invalid": ("Check the selected source's slot and mapping first.", "Check the selected source's slot and mapping first.", "請先檢查所選來源的插槽及對應設定。", "請先檢查所選來源的插槽和對應設定。", "请先检查所选来源的插槽和映射设置。"),
    "slot": ("{0} · Slot {1}", "{0} · Slot {1}", "{0} · 插槽 {1}", "{0} · 插槽 {1}", "{0} · 插槽 {1}"),
    "axis": ("Axis {0}", "Axis {0}", "軸 {0}", "軸 {0}", "轴 {0}"),
    "axis_default": ("Axis", "Axis", "軸", "軸", "轴"),
    "axis_value": ("Raw {0} → calibrated {1}", "Raw {0} → calibrated {1}", "原始值 {0} → 校正後 {1}", "原始值 {0} → 校正後 {1}", "原始值 {0} → 校准后 {1}"),
    "left": ("Left button", "Left button", "左向按鈕", "左向按鈕", "左向按钮"),
    "right": ("Right button", "Right button", "右向按鈕", "右向按鈕", "右向按钮"),
    "pov": ("POV hat", "POV hat", "POV 方向帽", "POV 方向帽", "POV 方向帽"),
    "unassigned": ("Unassigned", "Unassigned", "未指定", "未指派", "未分配"),
    "unknown": ("Unknown", "Unknown", "未知", "未知", "未知"),
    "unobserved": ("Not observed", "Not observed", "未觀測到", "未觀測到", "未观测到"),
    "pressed": ("Pressed", "Pressed", "已按下", "已按下", "已按下"),
    "released": ("Released", "Released", "已放開", "已放開", "已松开"),
    "neutral": ("Neutral", "Neutral", "中立", "中立", "中立"),
    "conflict": ("Opposing directions detected.", "Opposing directions detected.", "偵測到相反方向。", "偵測到相反方向。", "检测到相反方向。"),
    "no_conflict": ("No opposing directions in the observed controls.", "No opposing directions in the observed controls.", "已觀測的控制項沒有相反方向。", "已觀測的控制項沒有相反方向。", "已观测的控件没有相反方向。"),
}


def _text(key, code, *values):
    return _COPY[key][_LANGUAGES.get(code, 0)].format(*values)


def format_joystick_check(source, reading, code):
    def text(key, *values):
        return _text(key, code, *values)

    def button(name, value):
        number, state = value
        label = text(name) if number is None else f"{text(name)} {number}"
        return f"{label} · {text(state)}"

    axis = text("axis", reading.axis) if reading.axis is not None else text("axis_default")
    value = (text("axis_value", reading.raw, format(reading.calibrated or 0.0, ".5g"))
             if reading.raw is not None else text(reading.axis_state))
    pov = f"{reading.pov / 100:g}°" if reading.pov is not None else text(reading.pov_state)
    return "\n".join((
        text("slot", training_text(source, code), reading.slot),
        f"{axis} · {value}",
        button("left", reading.left),
        button("right", reading.right),
        f"{text('pov')} · {pov}",
        text("conflict" if reading.conflict else "no_conflict"),
    ))


def make_joystick_check_backend():
    """Create an isolated instance of the existing backend without opening a slot."""
    if sys.platform == "win32":
        return WinMMJoystickBackend()
    if sys.platform.startswith("linux"):
        from shadowplayer_worker.devices.linux_inputs import LinuxJoystickBackend

        return LinuxJoystickBackend()
    raise OSError("Joystick testing is unavailable on this platform")


def _reveal_origin(first, last, origin, extent):
    """Keep the first control visible when the whole target exceeds the viewport."""
    if first < origin or last - first > extent:
        return first
    return max(origin, last - extent)


class JoystickCheckPanel:
    def __init__(self, parent, *, dialog, viewport, selected_sources, read_binding, is_current, on_focus):
        self._holder = parent
        self._viewport = viewport
        self._dialog = dialog
        self._layout_width = None
        self._reveal_after = None
        self._selected_sources = selected_sources
        self._read_binding = read_binding
        self._is_current = is_current
        self._selector_sources = ()
        self._run = None
        self._active_source = None
        self._timer = None
        self._displayed_at = None
        self._clock = monotonic
        self._status_key = "idle"
        self._traces = []

        self.frame = ttk.Frame(parent, name="joystick_check", padding=8, style="Panel.TFrame")
        self.frame.columnconfigure(0, weight=1)
        self._title = ttk.Label(self.frame, justify="left")
        self._help = ttk.Label(self.frame, justify="left")
        self.source = ttk.Combobox(self.frame, name="joystick_check_source", state="readonly", width=24)
        self.start_button = ttk.Button(self.frame, name="joystick_check_start", command=self.start)
        self.stop_button = ttk.Button(self.frame, name="joystick_check_stop", command=self.stop)
        self.status = ttk.Label(self.frame, name="joystick_check_status", justify="left")
        self.reading = ttk.Label(self.frame, name="joystick_check_reading", justify="left")
        self._style = ttk.Style(self.frame)
        for row, widget in enumerate((
            self._title, self._help, self.source, self.start_button, self.stop_button, self.status, self.reading,
        )):
            widget.grid(row=row, column=0, sticky="ew", pady=(0, 4))
        for label in (self._title, self._help, self.status, self.reading):
            bind_training_wrap(label, viewport, inset=48)
        for widget in (self.source, self.start_button, self.stop_button):
            on_focus(widget)
            widget.bind("<FocusOut>", self._focus_changed, add="+")
        self.source.bind("<<ComboboxSelected>>", self._selected, add="+")
        self.frame.bind("<Unmap>", self._focus_changed, add="+")
        self.frame.bind("<Destroy>", self._destroyed, add="+")
        self.frame.bind("<Configure>", self._fit_holder_height, add="+")
        viewport.bind("<Configure>", self._fit_frame_width, add="+")
        self.frame.place(x=0, y=0)
        self._fit_frame_width()
        self.frame._shadowplayer_refresh_choice_labels = self.refresh_language
        self.refresh_language()

    def _fit_frame_width(self, _event=None):
        # place constrains the panel independently of the wide settings table.
        width = max(1, self._viewport.winfo_width())
        if width != self._layout_width:
            self._layout_width = width
            self.frame.place_configure(width=width)

    def _fit_holder_height(self, event):
        if event.widget is self.frame and event.height != int(self._holder.cget("height")):
            self._holder.configure(height=event.height)

    def _reading_line_height(self):
        label_style = self.reading.cget("style") or "TLabel"
        font = self.reading.cget("font") or self._style.lookup(label_style, "font") or "TkDefaultFont"
        return int(self.reading.tk.call("font", "metrics", font, "-linespace")) + 2

    def _reveal_started_check(self, run):
        if self._run is not run:
            return
        self._reveal_after = None
        try:
            if run.expired or not self._focus_is_owned():
                return
            viewport = self._viewport
            bounds = viewport.bbox("all")
            width, height = viewport.winfo_width(), viewport.winfo_height()
            if bounds is None or min(width, height) <= 1:
                return
            left, top = viewport.canvasx(0), viewport.canvasy(0)
            panel_left = viewport.canvasx(self.frame.winfo_rootx() - viewport.winfo_rootx())
            stop_top = viewport.canvasy(self.stop_button.winfo_rooty() - viewport.winfo_rooty())
            reading_bottom = (
                viewport.canvasy(self.reading.winfo_rooty() - viewport.winfo_rooty()) + self._reading_line_height()
            )
            target_x = _reveal_origin(panel_left, panel_left + self.frame.winfo_width(), left, width)
            target_y = _reveal_origin(stop_top, reading_bottom, top, height)
            if target_x != left:
                viewport.xview_moveto(max(0.0, (target_x - bounds[0]) / max(1, bounds[2] - bounds[0])))
            if target_y != top:
                viewport.yview_moveto(max(0.0, (target_y - bounds[1]) / max(1, bounds[3] - bounds[1])))
        except TclError:
            return

    @property
    def active(self):
        return self._run is not None

    def _code(self):
        return display_language.current()

    def _source_value(self):
        index = self.source.current()
        return self._selector_sources[index] if 0 <= index < len(self._selector_sources) else None

    def refresh_sources(self):
        previous = self._source_value()
        selected = self._selected_sources()
        self._selector_sources = tuple(source for source in JOYSTICK_SOURCES if source in selected)
        code = self._code()
        self.source.configure(values=tuple(training_text(source, code) for source in self._selector_sources))
        if previous in self._selector_sources:
            self.source.current(self._selector_sources.index(previous))
        else:
            self.source.set("")
        self._buttons()

    def refresh_language(self, _code=None):
        if self.active:
            self.stop()
        code = self._code()
        for widget, key in ((self._title, "title"), (self._help, "help"),
                            (self.start_button, "start"), (self.stop_button, "stop")):
            widget.configure(text=_text(key, code))
        self.status.configure(text=_text(self._status_key, code))
        self.frame.rowconfigure(6, minsize=self._reading_line_height())
        self.refresh_sources()

    def watch(self, variables, *, sources=False):
        def draft_changed(*_args):
            if self.active:
                self.stop()
            if sources:
                self.refresh_sources()

        for variable in variables:
            token = variable.trace_add("write", draft_changed)
            self._traces.append((variable, token))

    def _buttons(self):
        available = self._source_value() is not None and not self.active
        self.start_button.configure(state="normal" if available else "disabled")
        self.stop_button.configure(state="normal" if self.active else "disabled")

    def _selected(self, _event=None):
        if self.active:
            self.stop()
        self._buttons()

    def _focus_is_owned(self):
        try:
            if (self._is_current() is not True or not self.frame.winfo_viewable()
                    or self._dialog.grab_current() is not self._dialog):
                return False
            focused = self._dialog.focus_displayof()
            while focused is not None:
                if focused is self.frame:
                    return True
                focused = focused.master
        except (TclError, AttributeError, KeyError, RuntimeError):
            return False
        return False

    def _focus_changed(self, _event=None):
        if self.active and not self._focus_is_owned():
            self.stop()

    def start(self):
        if self.active:
            return
        source = self._source_value()
        if source not in JOYSTICK_SOURCES or source not in self._selected_sources():
            return
        try:
            # A mouse click may leave focus on the previously edited mapping.
            self.start_button.focus_set()
            if not self._focus_is_owned():
                return
            binding = self._read_binding(source)
            if binding.source != source:
                raise ValueError("The selected diagnostic source changed")
            run = JoystickCheck(binding, make_joystick_check_backend)
        except (TclError, AttributeError, RuntimeError, TypeError, ValueError):
            self.stop("invalid")
            return
        if run.start() is not True:
            self.stop("busy")
            return
        self._run, self._active_source = run, source
        try:
            self.stop_button.configure(state="normal")
            self.stop_button.focus_set()
            self._buttons()
            self._set_status("running")
            self._reveal_after = self.frame.after_idle(lambda: self._reveal_started_check(run))
            self._tick(run)
        except TclError:
            self.stop(render=False)

    def _tick(self, run):
        if self._run is not run:
            return
        self._timer = None
        try:
            if not self._focus_is_owned():
                self.stop()
                return
            if run.expired:
                self.stop("expired")
                return
            result = run.take_result()
            if result is not None:
                status, reading = result
                if status != "reading":
                    self.stop("unavailable")
                    return
                self.reading.configure(text=format_joystick_check(self._active_source, reading, self._code()))
                self._displayed_at = self._clock()
            elif self._displayed_at is not None and self._clock() - self._displayed_at >= 2 * POLL_MS / 1000:
                self.reading.configure(text="")
                self._displayed_at = None
            if not self._focus_is_owned():
                self.stop()
                return
            run.request_reading()
            self._timer = self.frame.after(POLL_MS, lambda: self._tick(run))
        except TclError:
            self.stop(render=False)

    def _set_status(self, key):
        self._status_key = key
        self.status.configure(text=_text(key, self._code()))

    def stop(self, status="stopped", *, render=True):
        run, self._run = self._run, None
        self._active_source = None
        self._displayed_at = None
        if run is not None:
            run.stop()
        timer, self._timer = self._timer, None
        reveal, self._reveal_after = self._reveal_after, None
        for callback in (timer, reveal):
            if callback is not None:
                try:
                    self.frame.after_cancel(callback)
                except TclError:
                    pass
        if render:
            try:
                self.reading.configure(text="")
                self._set_status(status)
                self._buttons()
            except TclError:
                pass

    def _destroyed(self, event):
        if event.widget is not self.frame:
            return
        self.stop(render=False)
        for variable, token in self._traces:
            try:
                variable.trace_remove("write", token)
            except TclError:
                pass
        self._traces.clear()


# Signature: OpenAI-Codex_SourceCode04
