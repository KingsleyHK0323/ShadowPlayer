"""Local presentation and explicit capture confirmation for Game Monitor.

This module does not capture, authorize, send input, or contact a provider.
OpenAI-Codex_SourceCode01
"""

from math import ceil, floor
from tkinter import TclError


_COPY = {
    "badge_live": ("●  Preview live", "●  Preview live", "●  即時預覽", "●  即時預覽", "●  实时预览"),
    "badge_paused": ("●  Preview paused", "●  Preview paused", "●  預覽已暫停", "●  預覽已暫停", "●  预览已暂停"),
    "badge_stopped": (
        "●  No capture authorized", "●  No capture authorised",
        "●  未授權擷取", "●  未授權擷取", "●  未授权捕获",
    ),
    "badge_region": ("●  Region retained", "●  Region retained", "●  已保留區域", "●  已保留區域", "●  已保留区域"),
    "badge_unknown": ("●  Scope unverified", "●  Scope unverified", "●  範圍未核實", "●  範圍未驗證", "●  范围未验证"),
    "heading": ("Capture and authorization", "Capture and authorisation", "擷取與授權", "擷取與授權", "捕获与授权"),
    "none": (
        "No capture is authorized. The window list is read-only. Refresh or choose a window, then review its permission.",
        "No capture is authorised. The window list is read-only. Refresh or choose a window, then review its permission.",
        "尚未授權擷取。視窗清單僅供查看。請重新整理或選擇視窗，再覆核其授權。",
        "尚未授權擷取。視窗清單僅供查看。請重新整理或選擇視窗，再檢查其授權。",
        "尚未授权捕获。窗口列表仅供查看。请刷新或选择窗口，再检查其授权。",
    ),
    # OpenAI-Codex_SourceCode04: recovery and consent guidance are presentation only.
    "capture_failed": (
        "This window could not be captured. Refresh the window list or choose another window.",
        "This window could not be captured. Refresh the window list or choose another window.",
        "無法擷取此視窗。請重新整理視窗清單，或選擇另一個視窗。",
        "無法擷取此視窗。請重新整理視窗清單，或選取其他視窗。",
        "无法捕获此窗口。请刷新窗口列表，或选择其他窗口。",
    ),
    "revoked": (
        "Access revoked · No capture is authorized. Refresh or choose a window to authorize a new source.",
        "Access revoked · No capture is authorised. Refresh or choose a window to authorise a new source.",
        "已撤回存取 · 尚未授權擷取。請重新整理或選擇視窗以授權新來源。",
        "已撤銷存取 · 尚未授權擷取。請重新整理或選擇視窗以授權新來源。",
        "已撤销访问 · 尚未授权捕获。请刷新或选择窗口以授权新来源。",
    ),
    "live": (
        "Window authorized · Live preview. Pause to retain the current frame, or Stop and revoke to clear access.",
        "Window authorised · Live preview. Pause to retain the current frame, or Stop and revoke to clear access.",
        "已授權視窗 · 即時預覽。暫停可保留目前畫格，或停止並撤回以清除存取。",
        "已授權視窗 · 即時預覽。暫停可保留目前影格，或停止並撤銷以清除存取。",
        "已授权窗口 · 实时预览。暂停可保留当前帧，或停止并撤销以清除访问。",
    ),
    "paused": (
        "Window authorized · Preview paused. Start preview for continuous frames, or Stop and revoke to clear access.",
        "Window authorised · Preview paused. Start preview for continuous frames, or Stop and revoke to clear access.",
        "已授權視窗 · 預覽已暫停。開始預覽可持續取得畫格，或停止並撤回以清除存取。",
        "已授權視窗 · 預覽已暫停。開始預覽可持續取得影格，或停止並撤銷以清除存取。",
        "已授权窗口 · 预览已暂停。开始预览可持续获取帧，或停止并撤销以清除访问。",
    ),
    "region": (
        "One screen region retained · No continuous preview. Stop and revoke before selecting a new source.",
        "One screen region retained · No continuous preview. Stop and revoke before selecting a new source.",
        "已保留單一螢幕區域 · 不會持續預覽。選擇新來源前請停止並撤回。",
        "已保留單一螢幕區域 · 不會持續預覽。選擇新來源前請停止並撤銷。",
        "已保留单个屏幕区域 · 不会持续预览。选择新来源前请停止并撤销。",
    ),
    "unknown": (
        "The current scope cannot be verified. Stop and revoke, then select and authorize the source again.",
        "The current scope cannot be verified. Stop and revoke, then select and authorise the source again.",
        "無法核實目前範圍。請停止並撤回，再重新選擇及授權來源。",
        "無法驗證目前範圍。請停止並撤銷，再重新選擇及授權來源。",
        "无法验证当前范围。请停止并撤销，再重新选择并授权来源。",
    ),
    # OpenAI-Codex_SourceCode05: AI is unavailable in this app.
    "ai": (
        "AI assist is unavailable. No local or cloud model requests are sent.",
        "AI assist is unavailable. No local or cloud model requests are sent.",
        "AI 輔助尚未開放，不會傳送本機或雲端模型要求。",
        "AI 輔助尚未開放，不會傳送本機或雲端模型請求。",
        "AI 辅助暂未开放，不会发送本地或云端模型请求。",
    ),
    "vision_consent_hint": (
        "Review the retained frame locally. Masks are optional. AI assist is unavailable. No local or cloud model requests are sent.",
        "Review the retained frame locally. Masks are optional. AI assist is unavailable. No local or cloud model requests are sent.",
        "請在本機檢視保留的畫格。遮罩為選用。AI 輔助尚未開放，不會傳送本機或雲端模型要求。",
        "請在本機檢視保留的影格。遮罩為選用。AI 輔助尚未開放，不會傳送本機或雲端模型請求。",
        "请在本地检查保留的画面。遮罩为可选。AI 辅助暂未开放，不会发送本地或云端模型请求。",
    ),
    "choose": ("Choose a window", "Choose a window", "選擇視窗", "選擇視窗", "选择窗口"),
    "refresh": ("Refresh window list", "Refresh window list", "重新整理視窗清單", "重新整理視窗清單", "刷新窗口列表"),
    "review": ("Review window permission…", "Review window permission…", "覆核視窗授權…", "檢查視窗授權…", "检查窗口授权…"),
    "tools_open": ("Show advanced crop and masks", "Show advanced crop and masks", "顯示進階裁剪及遮罩", "顯示進階裁切與遮罩", "显示高级裁剪和遮罩"),
    "tools_close": ("Hide advanced crop and masks", "Hide advanced crop and masks", "收起進階裁剪及遮罩", "收合進階裁切與遮罩", "收起高级裁剪和遮罩"),
    "tools_note": (
        "Digit reading, bar measurement and local comparison have separate panels. Open their details when needed.",
        "Digit reading, bar measurement and local comparison have separate panels. Open their details when needed.",
        "數字讀取、進度條測量及本機比較各有獨立面板。需要時可展開詳細資料。",
        "數字讀取、進度條測量與本機比較各有獨立面板。需要時可展開詳細資料。",
        "数字读取、进度条测量和本地比较各有独立面板。需要时可展开详细信息。",
    ),
    "window_title": ("Confirm window capture", "Confirm window capture", "確認視窗擷取", "確認視窗擷取", "确认窗口捕获"),
    "window_prompt": (
        "Allow capture of the client area of this window?\n{0}\nPID {1}\n\nOne frame is captured after confirmation. Start preview separately for continuous capture, up to four frames per second. AI assist is unavailable. No local or cloud model requests are sent.",
        "Allow capture of the client area of this window?\n{0}\nPID {1}\n\nOne frame is captured after confirmation. Start preview separately for continuous capture, up to four frames per second. AI assist is unavailable. No local or cloud model requests are sent.",
        "允許擷取此視窗的客戶區域？\n{0}\nPID {1}\n\n確認後擷取一格。持續擷取須另按開始預覽，每秒最多四格。AI 輔助尚未開放，不會傳送本機或雲端模型要求。",
        "允許擷取此視窗的用戶區域？\n{0}\nPID {1}\n\n確認後擷取一格。持續擷取須另按開始預覽，每秒最多四格。AI 輔助尚未開放，不會傳送本機或雲端模型請求。",
        "允许捕获此窗口的客户区？\n{0}\nPID {1}\n\n确认后捕获一帧。持续捕获须另按开始预览，每秒最多四帧。AI 辅助暂未开放，不会发送本地或云端模型请求。",
    ),
    "region_title": ("Confirm screen region selection", "Confirm screen region selection", "確認選擇螢幕區域", "確認選擇螢幕區域", "确认选择屏幕区域"),
    "region_prompt": (
        "Select one rectangle on the primary display? Overlapping windows may be included. Only the selected region is retained. AI assist is unavailable. No local or cloud model requests are sent.",
        "Select one rectangle on the primary display? Overlapping windows may be included. Only the selected region is retained. AI assist is unavailable. No local or cloud model requests are sent.",
        "要在主螢幕選擇一個矩形？範圍可能包含重疊視窗。只保留所選區域。AI 輔助尚未開放，不會傳送本機或雲端模型要求。",
        "要在主要螢幕選擇一個矩形？範圍可能包含重疊視窗。只保留所選區域。AI 輔助尚未開放，不會傳送本機或雲端模型請求。",
        "要在主屏幕选择一个矩形吗？范围可能包含重叠窗口。仅保留所选区域。AI 辅助暂未开放，不会发送本地或云端模型请求。",
    ),
    "unavailable_title": ("Screen region unavailable", "Screen region unavailable", "螢幕區域無法使用", "螢幕區域無法使用", "屏幕区域不可用"),
    "unavailable": (
        "A primary X11 display region could not be verified. Use a verified X11 primary output or choose an authorized XWayland window. Native Wayland region capture is unavailable.",
        "A primary X11 display region could not be verified. Use a verified X11 primary output or choose an authorised XWayland window. Native Wayland region capture is unavailable.",
        "無法核實主要 X11 螢幕區域。請使用可核實的 X11 主要輸出，或選擇已授權的 XWayland 視窗。原生 Wayland 區域擷取無法使用。",
        "無法驗證主要 X11 螢幕區域。請使用可驗證的 X11 主要輸出，或選擇已授權的 XWayland 視窗。原生 Wayland 區域擷取無法使用。",
        "无法验证主要 X11 屏幕区域。请使用可验证的 X11 主输出，或选择已授权的 XWayland 窗口。原生 Wayland 区域捕获不可用。",
    ),
}
_CODES = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")


def text(key, code, *values):
    """Return fixed UI copy. Values are used only in the named prompt."""
    index = _CODES.index(code) if code in _CODES else 0
    return _COPY[key][index].format(*values)


def guide_state(*, mode, running, retained):
    """Describe the observed UI state without granting any capability."""
    if mode is None and running is False and retained is False:
        return "none"
    if mode == "selected_window" and retained is True:
        return "live" if running is True else "paused" if running is False else "unknown"
    if mode == "one_shot_region" and retained is True and running is False:
        return "region"
    return "unknown"


def badge_key(*, mode, running, retained):
    """Use the same verified state as the guide for the compact status label."""
    return {
        "live": "badge_live", "paused": "badge_paused", "region": "badge_region",
        "none": "badge_stopped", "unknown": "badge_unknown",
    }[guide_state(mode=mode, running=running, retained=retained)]


def confirm_window(messagebox, parent, title, pid, code):
    """Ask about one identified client area before the existing capture path."""
    if type(title) is not str or type(pid) is not int or pid <= 0:
        return False
    clean = " ".join("".join(c if c.isprintable() else " " for c in title).split())[:80]
    if not clean:
        return False
    return messagebox.askokcancel(
        text("window_title", code), text("window_prompt", code, clean, pid),
        parent=parent, default="cancel", icon="warning",
    ) is True


def confirm_region(messagebox, parent, code):
    """Require a separate confirmation before opening the existing region picker."""
    return messagebox.askokcancel(
        text("region_title", code), text("region_prompt", code),
        parent=parent, default="cancel", icon="warning",
    ) is True


class MonitorGuide:
    def __init__(self, ttk, parent, code, *, choose_window, refresh_windows, review_window):
        self.frame = ttk.LabelFrame(parent, padding=8)
        self.frame.pack(fill="x", pady=(4, 8))
        self.status = ttk.Label(self.frame, justify="left", wraplength=580)
        self.status.pack(fill="x", anchor="w")
        self.ai_note = ttk.Label(self.frame, justify="left", wraplength=580, style="Muted.TLabel")
        self.ai_note.pack(fill="x", anchor="w", pady=(3, 5))
        self.choose = ttk.Button(self.frame, command=choose_window, takefocus=True)
        self.refresh = ttk.Button(self.frame, command=refresh_windows, takefocus=True)
        self.review = ttk.Button(self.frame, command=review_window, takefocus=True)
        self.focus_widgets = (self.choose, self.refresh, self.review)
        self._width = None
        self._had_scope = False
        self._revoked = False
        self._shown_widget = None
        self.frame.bind("<Configure>", self._resize, add="+")
        self.update(code, mode=None, running=False, retained=False,
                    has_windows=False, selected=False)

    def _resize(self, event):
        width = max(1, event.width - 24)
        if width != self._width:
            self._width = width
            self.status.configure(wraplength=width)
            self.ai_note.configure(wraplength=width)

    # OpenAI-Codex_SourceCode04
    def _owns_action_focus(self, widget):
        try:
            return (widget.winfo_viewable() == 1 and self.frame.grab_current() is None
                    and self.frame.focus_displayof() is widget)
        except (TclError, KeyError):
            # A modal or a destroyed widget may no longer have a Tkinter peer.
            return False

    def update(self, code, *, mode, running, retained, has_windows, selected, recovery=None):
        """Render the current scope. The caller validates recovery against the selected source."""
        state = guide_state(mode=mode, running=running, retained=retained)
        capture_failed = (
            state == "none" and has_windows is True and selected is True
            and type(recovery) is str and recovery == "capture_failed"
        )
        next_action = None
        if state == "none":
            if capture_failed or has_windows is not True:
                next_action = self.refresh
            else:
                next_action = self.review if selected is True else self.choose
        previous = self._shown_widget
        handoff = (previous is not None and next_action is not previous and has_windows is True
                   and next_action is not None and self._owns_action_focus(previous))
        if state in ("live", "paused", "region"):
            self._had_scope, self._revoked = True, False
        elif state == "none" and self._had_scope:
            self._had_scope, self._revoked = False, True
        if capture_failed:
            shown = "capture_failed"
        else:
            shown = "revoked" if state == "none" and self._revoked else state
        self.frame.configure(text=text("heading", code))
        self.status.configure(text=text(shown, code))
        self.ai_note.configure(text=text("ai", code))
        for widget, key in zip(self.focus_widgets, ("choose", "refresh", "review")):
            widget.configure(text=text(key, code))
        if next_action is self._shown_widget:
            return
        self._shown_widget = next_action
        if next_action is not None:
            next_action.pack(fill="x", pady=(1, 0))
        # Transfer within this update while the old button still owns real display focus.
        # No scheduled callback can reclaim it after the user switches pages or opens a dialog.
        if (handoff and self._shown_widget is next_action and self._owns_action_focus(previous)):
            try:
                next_action.focus_set()
            except TclError:
                pass
        if previous is not None:
            previous.pack_forget()


class CollapsibleSection:
    def __init__(self, ttk, parent, code):
        self.frame = ttk.Frame(parent, style="Panel.TFrame")
        self.frame.pack(fill="x", pady=(0, 6))
        self.open = False
        self.toggle = ttk.Button(self.frame, command=self._toggle, takefocus=True)
        self.toggle.pack(fill="x")
        self.body = ttk.Frame(self.frame, style="Panel.TFrame", padding=5)
        self.note = ttk.Label(self.body, justify="left", wraplength=520, style="Muted.TLabel")
        self.note.pack(fill="x", pady=(0, 4))
        self.code = code
        self._width = None
        self.frame.bind("<Configure>", self._resize, add="+")
        self.refresh(code)

    def _resize(self, event):
        width = max(1, event.width - 24)
        if width != self._width:
            self._width = width
            self.note.configure(wraplength=width)

    def _toggle(self):
        self.open = not self.open
        if self.open:
            self.body.pack(fill="x")
        else:
            self.body.pack_forget()
        self.refresh(self.code)

    def refresh(self, code):
        self.code = code
        self.toggle.configure(text=text("tools_close" if self.open else "tools_open", code))
        self.note.configure(text=text("tools_note", code))


# Signature: OpenAI-Codex_SourceCode05


# OpenAI-Codex_SourceCode05
def bind_review_scrollregion(canvas, content, item):
    """Keep a north-west Canvas window's requested extent current even while unmapped."""
    pending = None
    remaining = 0
    closed = False

    def sync():
        nonlocal pending, remaining
        pending = None
        if closed or not remaining or not canvas.winfo_exists() or not content.winfo_exists():
            return
        coords = canvas.coords(item)
        if len(coords) != 2 or str(canvas.itemcget(item, "window")) != str(content):
            return

        left, top = map(int, coords)
        width = canvas.winfo_pixels(canvas.itemcget(item, "width")) or content.winfo_reqwidth()
        height = canvas.winfo_pixels(canvas.itemcget(item, "height")) or content.winfo_reqheight()
        bounds = (left, top, left + width, top + height)
        previous = tuple(map(int, canvas.tk.splitlist(canvas.cget("scrollregion"))))
        if bounds != previous:
            first, last = canvas.yview()
            at_bottom = first > 0.0 and last >= 1.0
            canvas.configure(scrollregion=bounds)
            if at_bottom and canvas.yview()[1] < 1.0:
                canvas.yview_moveto(1.0)

        remaining -= 1
        if remaining:
            pending = canvas.after_idle(sync)

    def request(passes=1):
        nonlocal pending, remaining
        if closed or not canvas.winfo_exists() or not content.winfo_exists():
            return
        remaining = max(remaining, passes)
        if pending is None:
            pending = canvas.after_idle(sync)

    def resize(_event):
        request()

    def destroy(event):
        nonlocal closed, pending
        if event.widget is not content:
            return
        closed = True
        content._review_scrollregion_request = None
        if pending is not None:
            canvas.after_cancel(pending)
            pending = None

    content._review_scrollregion_request = request
    content.bind("<Configure>", resize, add="+")
    content.bind("<Destroy>", destroy, add="+")
    canvas.bind("<Configure>", resize, add="+")
    request()
    return request


def request_review_scrollregion(widget):
    """Invalidate only the nearest registered host for a changed review panel."""
    # Grid and pack may propagate the request one owner per idle turn.
    for depth in range(16):
        attributes = getattr(widget, "__dict__", {})
        request = attributes.get("_review_scrollregion_request")
        if request is not None:
            request(depth + 3)
            return
        widget = attributes.get("master")
        if widget is None:
            return


def _focus_scroll_fraction(start, size, view_start, view_size, region_start, region_end, increment):
    """Choose the nearest reachable origin that shows the most of the control."""
    if size <= 0 or view_size <= 1 or region_start >= region_end:
        return None
    end = start + size
    # If a control is larger than the viewport, any origin inside this
    # interval fills the viewport with the control.
    first, last = sorted((start, end - view_size))
    if first <= view_start <= last:
        return None
    step = max(1, increment)
    nearest = min(last, max(first, view_start))
    region_first, region_last = sorted((region_start, region_end - view_size))
    # Tk confines by whole increments, so one partial increment of
    # overscroll can remain at either end of a non-aligned scrollregion.
    minimum = floor(region_first / step) * step
    maximum = ceil(region_last / step) * step
    previous = max(minimum, min(maximum, floor(nearest / step) * step))
    following = max(minimum, min(maximum, ceil(nearest / step) * step))

    def visibility(origin):
        overlap = max(0, min(end, origin + view_size) - max(start, origin))
        return overlap, -abs(origin - view_start)

    target = max((view_start, previous, following), key=visibility)
    if target == view_start:
        return None
    offset = target - region_start
    # Tk adds half a pixel and truncates. Compensate for that truncation when
    # the first reachable grid position is before the scrollregion.
    if offset < 0:
        offset -= 1
    return offset / (region_end - region_start)


def bind_reveal(widget, canvas):
    """Scroll the existing monitor viewport to a focused control."""
    def reveal(_event):
        try:
            if not widget.winfo_ismapped() or not canvas.winfo_ismapped():
                return
            bounds = canvas.tk.splitlist(canvas.cget("scrollregion"))
            if len(bounds) != 4:
                return
            left, top, right, bottom = (canvas.winfo_pixels(value) for value in bounds)
            inset = sum(canvas.winfo_pixels(canvas.cget(option))
                        for option in ("highlightthickness", "borderwidth"))
            width, height = canvas.winfo_width() - 2 * inset, canvas.winfo_height() - 2 * inset
            if width <= 1 or height <= 1:
                return
            x = canvas.canvasx(widget.winfo_rootx() - canvas.winfo_rootx())
            y = canvas.canvasy(widget.winfo_rooty() - canvas.winfo_rooty())
            horizontal = _focus_scroll_fraction(
                x, widget.winfo_width(), canvas.canvasx(inset), width, left, right,
                canvas.winfo_pixels(canvas.cget("xscrollincrement")),
            )
            vertical = _focus_scroll_fraction(
                y, widget.winfo_height(), canvas.canvasy(inset), height, top, bottom,
                canvas.winfo_pixels(canvas.cget("yscrollincrement")),
            )
            if horizontal is not None:
                canvas.xview_moveto(horizontal)
            if vertical is not None:
                canvas.yview_moveto(vertical)
        except Exception:
            return

    widget.bind("<FocusIn>", reveal, add="+")

# Signature: OpenAI-Codex_SourceCode01
# Signature: OpenAI-Codex_SourceCode03
