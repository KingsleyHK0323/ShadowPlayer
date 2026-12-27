"""Read-only controls for inspecting a located teaching result. OpenAI-Codex_SourceCode05."""

from tkinter import ttk

from shadowplayer_worker.app.located_action_review import LocatedActionResult
from shadowplayer_worker.app.monitor_ui import request_review_scrollregion
from shadowplayer_worker.app.review_layout import bind_review_actions, bind_review_wrap
from shadowplayer_worker.teaching.visual_teaching import ACTION_SOURCES


_LOCALES = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
_TEXT = {
    "toggle": (
        "Review taught actions", "Review taught actions", "檢視已教動作", "檢視已教動作", "查看已教动作",
    ),
    "help": (
        "Read-only review of demonstrated values. Sends no game input.",
        "Read-only review of demonstrated values. Sends no game input.",
        "唯讀檢視示範數值。全程不會向遊戲傳送輸入。",
        "唯讀檢視示範數值。全程不會向遊戲傳送輸入。",
        "只读查看示范数值。全程不会向游戏发送输入。",
    ),
    "choose": (
        "Choose an input source to review.",
        "Choose an input source to review.",
        "選擇要檢視的輸入來源。",
        "選擇要檢視的輸入來源。",
        "选择要查看的输入来源。",
    ),
    "keyboard": ("Keyboard", "Keyboard", "鍵盤", "鍵盤", "键盘"),
    "mouse": ("Mouse", "Mouse", "滑鼠", "滑鼠", "鼠标"),
    "controller": ("Controller", "Controller", "控制器", "控制器", "控制器"),
    "cancel": ("Cancel review", "Cancel review", "取消檢視", "取消檢視", "取消查看"),
    "reviewing": (
        "Reviewing matching demonstrations…", "Reviewing matching demonstrations…",
        "正在檢視相符的示範…", "正在檢視相符的示範…", "正在查看匹配的示范…",
    ),
    "start_error": (
        "Could not start the review. Check the current search result.",
        "Could not start the review. Check the current search result.",
        "未能開始檢視。請檢查目前的搜尋結果。",
        "無法開始檢視。請檢查目前的搜尋結果。",
        "无法开始查看。请检查当前搜索结果。",
    ),
    "cancel_error": (
        "Could not cancel the review.", "Could not cancel the review.",
        "未能取消檢視。", "無法取消檢視。", "无法取消查看。",
    ),
    "cancelled": ("Review canceled.", "Review cancelled.", "已取消檢視。", "已取消檢視。", "已取消查看。"),
    "supported": (
        "Demonstrated value: {0}", "Demonstrated value: {0}",
        "示範數值：{0}", "示範數值：{0}", "示范数值：{0}",
    ),
    "neutral": (
        "Demonstrated neutral value: {0}", "Demonstrated neutral value: {0}",
        "示範的中立值：{0}", "示範的中立值：{0}", "示范的中立值：{0}",
    ),
    "count": (
        "Supporting examples: {0}", "Supporting examples: {0}",
        "支持此結果的示範數：{0}", "支持此結果的示範數：{0}", "支持此结果的示范数：{0}",
    ),
    "no_examples": (
        "No matching demonstration for this source.", "No matching demonstration for this source.",
        "此來源沒有相符的示範。", "此來源沒有相符的示範。", "此来源没有匹配的示范。",
    ),
    "insufficient": (
        "Too few matching demonstrations for this source.", "Too few matching demonstrations for this source.",
        "此來源的相符示範太少。", "此來源的相符示範太少。", "此来源的匹配示范太少。",
    ),
    "conflict": (
        "The demonstrations conflict. No value is shown.", "The demonstrations conflict. No value is shown.",
        "示範互相衝突，未能顯示數值。", "示範互相衝突，無法顯示數值。", "示范相互冲突，无法显示数值。",
    ),
    "opposing": (
        "Matching demonstrations include opposite directions.",
        "Matching demonstrations include opposite directions.",
        "相符的示範包含相反方向。", "相符的示範包含相反方向。", "匹配的示范包含相反方向。",
    ),
    "unknown": (
        "Could not determine a demonstrated value.", "Could not determine a demonstrated value.",
        "未能判定示範數值。", "無法判定示範數值。", "无法确定示范数值。",
    ),
    "stale": (
        "The search result changed. Review a current result.", "The search result changed. Review a current result.",
        "搜尋結果已變更。請檢視目前有效的結果。", "搜尋結果已變更。請檢視目前有效的結果。",
        "搜索结果已更改。请查看当前有效的结果。",
    ),
    "timeout": ("Review timed out.", "Review timed out.", "檢視逾時。", "檢視逾時。", "查看超时。"),
    "error": (
        "Could not complete the review.", "Could not complete the review.",
        "未能完成檢視。", "無法完成檢視。", "无法完成查看。",
    ),
}


class LocatedActionPanel:
    """Display a single owner-approved action review without operating a device."""

    def __init__(self, parent, *, locale, on_review, on_cancel, on_reveal):
        code = locale()
        self._language = _LOCALES.index(code) if code in _LOCALES else 0
        self._on_review = on_review
        self._on_cancel = on_cancel
        self._available = False
        self._expanded = False
        self._request = None
        self._cancelling = False

        self.frame = ttk.Frame(parent, name="located_action_panel", style="Panel.TFrame")
        # OpenAI-Codex_SourceCode05: keep the caller's grid slot while hiding all controls.
        # A permanent one-pixel child lets Tk shrink the frame even when both rows are hidden.
        ttk.Frame(self.frame, width=1, height=1, style="Panel.TFrame").grid(row=2, column=0)
        self.frame.columnconfigure(0, weight=1)
        self._toolbar = ttk.Frame(self.frame, style="Panel.TFrame")
        self.toggle = ttk.Button(
            self._toolbar, name="toggle", text=self._text("toggle"), command=self._toggle_panel,
        )
        bind_review_actions(ttk, self._toolbar, ((self.toggle,),))
        on_reveal(self.toggle)

        self._body = ttk.Frame(self.frame, style="Panel.TFrame")
        self._body.columnconfigure(0, weight=1)
        self._body.grid(row=1, column=0, sticky="ew")
        help_label = ttk.Label(
            self._body, text=self._text("help"), style="Muted.TLabel", justify="left", wraplength=240,
        )
        help_label.grid(row=0, column=0, sticky="ew", pady=(0, 3))
        source_row = ttk.Frame(self._body, style="Panel.TFrame")
        source_row.grid(row=1, column=0, sticky="ew")
        self.source_buttons = {}
        for source in ACTION_SOURCES:
            button = ttk.Button(
                source_row, name=source, text=self._text(source),
                command=lambda selected=source: self._begin(selected),
            )
            self.source_buttons[source] = button
            on_reveal(button)
        bind_review_actions(ttk, source_row, (tuple(self.source_buttons.values()),))

        cancel_row = ttk.Frame(self._body, style="Panel.TFrame")
        cancel_row.grid(row=2, column=0, sticky="ew", pady=(3, 0))
        self._cancel_button = ttk.Button(
            cancel_row, name="cancel", text=self._text("cancel"), command=self._cancel_pending,
        )
        bind_review_actions(ttk, cancel_row, ((self._cancel_button,),))
        on_reveal(self._cancel_button)
        self.detail = ttk.Label(
            self._body, name="detail", style="Status.TLabel", justify="left", wraplength=240,
        )
        self.detail.grid(row=3, column=0, sticky="ew", pady=(3, 0))
        bind_review_wrap(self._body, (help_label, self.detail))
        self.reset()

    def _text(self, key, *arguments):
        return _TEXT[key][self._language].format(*arguments)

    def _focused_in_owner(self):
        focused = self.frame.focus_displayof()
        if (focused is not None and focused.winfo_toplevel() is self.frame.winfo_toplevel()
                and self.frame.grab_current() is None):
            return focused
        return None

    def _set_busy_controls(self, busy):
        for button in self.source_buttons.values():
            button.state(("disabled",) if busy else ("!disabled",))
        self._cancel_button.state(("!disabled",) if busy else ("disabled",))

    def set_available(self, available: bool) -> None:
        """Revoke displayed evidence without asking the owner to cancel."""
        if self._available and available is True:
            return
        self._available = available is True
        if not self._available:
            self._toolbar.grid_remove()
            self.reset()
            return
        self._toolbar.grid(row=0, column=0, sticky="ew")
        self._notify_layout()

    def reset(self) -> None:
        """Clear and collapse without moving focus or invoking owner callbacks."""
        self._request = None
        self._expanded = False
        self._set_busy_controls(False)
        self.toggle.state(("!selected",))
        self._body.grid_remove()
        self.detail.configure(text="")
        self._notify_layout()

    def _notify_layout(self):
        if self.frame.winfo_exists() and self.frame.winfo_manager():
            request_review_scrollregion(self.frame)

    def _toggle_panel(self):
        if not self._available:
            return
        if self._expanded:
            if self._focused_in_owner() is not None:
                self.toggle.focus_set()
            if self._request is None or self._cancel_pending():
                self.reset()
            return
        self._expanded = True
        self.toggle.state(("selected",))
        self._body.grid()
        self.detail.configure(text=self._text("choose"))
        self._notify_layout()

    def _show(self, source, message, count=None):
        lines = [self._text(source), message]
        if count is not None:
            lines.append(self._text("count", count))
        self.detail.configure(text="\n".join(lines))
        self._notify_layout()

    def _end(self, source, message, count=None):
        restore_focus = self._focused_in_owner() is self._cancel_button
        self._request = None
        self._set_busy_controls(False)
        self._show(source, message, count)
        if restore_focus:
            self.source_buttons[source].focus_set()

    def _begin(self, source):
        if not self._available or not self._expanded or self._request is not None or self._cancelling:
            return
        request = self._request = (source, object())
        self._set_busy_controls(True)
        self._show(source, self._text("reviewing"))
        if self._focused_in_owner() is self.source_buttons[source]:
            self._cancel_button.focus_set()
        try:
            started = self._on_review(source) is True
        except Exception:
            started = False
        if self._request is request and not started:
            self._end(source, self._text("start_error"))

    def _cancel_pending(self):
        request = self._request
        if request is None or self._cancelling:
            return False
        source = request[0]
        self._cancelling = True
        try:
            self._on_cancel()
        except Exception:
            if self._request is request:
                self._show(source, self._text("cancel_error"))
            return False
        finally:
            self._cancelling = False
        if self._request is request:
            self._end(source, self._text("cancelled"))
        return True

    def finish(self, result: LocatedActionResult) -> None:
        """Show only a matching result for the currently open request."""
        request = self._request
        if (request is None or self._cancelling or type(result) is not LocatedActionResult
                or result.source != request[0]):
            return
        status, count = result.status, result.support_count
        if status == "supported":
            neutral = result.value == 0.0
            message = self._text("neutral" if neutral else "supported", "0" if neutral else str(result.value))
        elif status == "insufficient" and count == 0:
            message = self._text("no_examples")
        elif status == "conflict" and count > 0:
            message = self._text("opposing")
        else:
            message = self._text(status)
        if status not in ("supported", "insufficient", "conflict", "unknown"):
            count = None
        self._end(result.source, message, count)
