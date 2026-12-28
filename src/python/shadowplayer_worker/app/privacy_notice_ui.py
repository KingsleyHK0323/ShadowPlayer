"""Keyboard-operable Tk dialogs for the desktop app notice and About view.

OpenAI-Codex
"""

# Signature: OpenAI-Codex_AppLinux

from __future__ import annotations

from datetime import datetime

from shadowplayer_worker.app import display_language as language
from shadowplayer_worker.app import display_language_ui as language_ui
from shadowplayer_worker.app.desktop_theme import COLORS

try:
    from shadowplayer_worker.privacy.privacy_notice import (
        DEPENDENCY_LINKS, LEGAL_LINKS, PRODUCT_VERSION_LABEL,
        NOTICE_LAST_UPDATED, NOTICE_VERSION, build_identity_label,
        build_disclosure_text,
        notice_dialog_geometry, scaled_font_size,
    )
except ImportError:
    from shadowplayer_worker.privacy.privacy_notice import (
        DEPENDENCY_LINKS, LEGAL_LINKS, PRODUCT_VERSION_LABEL,
        NOTICE_LAST_UPDATED, NOTICE_VERSION, build_identity_label,
        build_disclosure_text,
        notice_dialog_geometry, scaled_font_size,
    )


_DISPLAY_LANGUAGE_CODES = ("en-GB", "en-US", "zh-HK", "zh-TW", "zh-CN")


# OpenAI-Codex_SourceCode03
class StartupNoticeWindowError(RuntimeError):
    """The startup notice could not obtain a trusted window."""

    def __init__(self, *, display_unavailable=False):
        super().__init__("The startup notice could not obtain a trusted window.")
        self.display_unavailable = display_unavailable


def _localized_template(template, code, *values):
    return language.text(template, code).format(*values)


# OpenAI-Codex_SourceCode05: distinguish this build from the retained AI disclosure.
_AI_BUILD_NOTICE = {
    "en-US": "AI assist is coming soon in this build. The following describes AI-enabled versions only. No local or cloud model requests are sent.",
    "en-GB": "AI assist is coming soon in this build. The following describes AI-enabled versions only. No local or cloud model requests are sent.",
    "zh-HK": "此版本的 AI 輔助即將推出。以下內容僅適用於已啟用 AI 的版本。此版本不會傳送本機或雲端模型要求。",
    "zh-TW": "此版本的 AI 輔助即將推出。以下內容僅適用於已啟用 AI 的版本。此版本不會傳送本機或雲端模型請求。",
    "zh-CN": "此版本的 AI 辅助即将推出。以下内容仅适用于已启用 AI 的版本。此版本不会发送本地或云端模型请求。",
}

def _localized_disclosure_text(current_year, code=None):
    selected_code = language.current() if code is None else code
    source = build_disclosure_text(current_year)
    rendered = []
    identity = build_identity_label()
    for line in source.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        ending = line[len(content):]
        if content.startswith("Notice version: "):
            translated = _localized_template(
                "Notice version: {0} · Last updated: {1}",
                selected_code,
                NOTICE_VERSION,
                NOTICE_LAST_UPDATED,
            )
        elif content.startswith("Build: "):
            translated = _localized_template("Build: {0}", selected_code, identity)
        elif content.startswith(f"© {current_year} Kingsley."):
            template = content.replace(
                f"© {current_year} Kingsley.", "© {0} Kingsley.", 1,
            )
            translated = _localized_template(template, selected_code, current_year)
        else:
            translated = language.text(content, selected_code)
        rendered.append(translated + ending)
        if content == "OPTIONAL AI AND DATA SHARING" and ending:
            rendered.append(_AI_BUILD_NOTICE.get(selected_code, _AI_BUILD_NOTICE["en-US"]) + ending)
    return "".join(rendered)


def _install_language_ui(window):
    if getattr(window, "tk", None) is None:
        return None
    return language_ui.install(window)


def _geometry(window, tk, width, height):
    fitted_width, fitted_height, x, y = notice_dialog_geometry(width, height)
    window.geometry(f"{fitted_width}x{fitted_height}+{x}+{y}")
    window.minsize(min(640, fitted_width), min(500, fitted_height))
    window.resizable(True, True)


def _register_startup_window(tk, window):
    register_window = getattr(tk, "register_tk_window", None)
    if not callable(register_window):
        return True
    try:
        title = window.title()
        if type(title) is not str or not title:
            return False
        return register_window(window, title) is True
    except Exception:
        return False


def _text_area(parent, tk, ttk, text, font, *, label="Scrollable disclosure", row=1, height=None):
    group = ttk.LabelFrame(parent, text=label, padding=6)
    group.grid(row=row, column=0, sticky="nsew", padx=12, pady=6)
    group.rowconfigure(0, weight=1)
    group.columnconfigure(0, weight=1)
    reader = tk.Text(
        group, wrap="word", font=font, padx=8, pady=8, takefocus=True,
        **({"height": height} if height is not None else {}),
        background="#111516", foreground="#E3ECEE", insertbackground="#FFFFFF",
        selectbackground="#315778", relief="flat", borderwidth=0,
    )
    scrollbar = ttk.Scrollbar(group, orient="vertical", command=reader.yview)
    reader.configure(yscrollcommand=scrollbar.set)
    reader.grid(row=0, column=0, sticky="nsew")
    scrollbar.grid(row=0, column=1, sticky="ns")
    reader.insert("1.0", text)
    reader.configure(state="disabled")

    def focus_next(_event=None):
        reader.tk_focusNext().focus_set()
        return "break"

    def focus_previous(_event=None):
        reader.tk_focusPrev().focus_set()
        return "break"

    reader.bind("<Tab>", focus_next)
    reader.bind("<Shift-Tab>", focus_previous)
    return reader


def _font_controls(parent, ttk, font, base_size, scale_state):
    controls = ttk.Frame(parent)
    ttk.Label(controls, text="Text size:").pack(side="left", padx=(0, 4))

    def adjust(delta):
        minimum_step = -((base_size - 9) // 2)
        maximum_step = (26 - base_size + 1) // 2
        scale_state[0] = max(minimum_step, min(maximum_step, scale_state[0] + delta))
        font.configure(size=scaled_font_size(base_size, scale_state[0]))

    ttk.Button(controls, text="A−", takefocus=True,
               command=lambda: adjust(-1)).pack(side="left", padx=2)
    ttk.Button(controls, text="A+", takefocus=True,
               command=lambda: adjust(1)).pack(side="left", padx=2)
    return controls


def _add_links(parent, ttk, link_open, *, row=2, columns=3):
    links = ttk.Frame(parent)
    links.grid(row=row, column=0, sticky="ew", padx=12, pady=(2, 6))
    for index, (label, url) in enumerate((*LEGAL_LINKS, *DEPENDENCY_LINKS)):
        button = ttk.Button(links, text=label, takefocus=True,
                            command=lambda address=url: link_open(address))
        button.grid(row=index // columns, column=index % columns, sticky="ew", padx=3, pady=2)
    for column in range(columns):
        links.columnconfigure(column, weight=1)
    return links


# The summary supplements the full, unchanged disclosure and linked terms.
_NOTICE_GUIDANCE = {
    "en-US": (
        "Key points",
        "Local capture requires your authorization. A selected screen region may include overlapping windows. Black masks replace excluded pixels.\n"
        "AI assist is unavailable. No local or cloud model requests are sent.\n"
        "A separately confirmed selected-window action can send one direction key. The app cannot verify that a game acted on it.\n"
        "Learning files and exports stay at the locations you choose. Logs may contain provider names and review reasons. Inspect files before sharing.",
        "Show full notice", "Hide full notice",
    ),
    "en-GB": (
        "Key points",
        "Local capture requires your authorisation. A selected screen region may include overlapping windows. Black masks replace excluded pixels.\n"
        "AI assist is unavailable. No local or cloud model requests are sent.\n"
        "A separately confirmed selected-window action can send one direction key. The app cannot verify that a game acted on it.\n"
        "Learning files and exports stay at the locations you choose. Logs may contain provider names and review reasons. Inspect files before sharing.",
        "Show full notice", "Hide full notice",
    ),
    "zh-HK": (
        "重點摘要",
        "本機擷取須由你授權。所選螢幕區域可能包含重疊視窗。黑色遮罩會取代排除範圍的像素。\n"
        "AI 輔助尚未開放，不會傳送本機或雲端模型要求。\n"
        "另行確認的指定視窗操作可傳送一次方向鍵。程式無法核實遊戲是否執行該動作。\n"
        "學習檔案及匯出資料留在你選擇的位置。記錄可能包含供應商名稱及覆核理由。分享前請檢查檔案。",
        "顯示完整告知", "收起完整告知",
    ),
    "zh-TW": (
        "重點摘要",
        "本機擷取須經你授權。所選螢幕區域可能包含重疊視窗。黑色遮罩會取代排除範圍的像素。\n"
        "AI 輔助尚未開放，不會傳送本機或雲端模型請求。\n"
        "另行確認的指定視窗操作可傳送一次方向鍵。程式無法驗證遊戲是否執行該動作。\n"
        "學習檔案及匯出資料留在你選擇的位置。紀錄可能包含供應商名稱及覆核理由。分享前請檢查檔案。",
        "顯示完整告知", "收合完整告知",
    ),
    "zh-CN": (
        "重点摘要",
        "本机捕获需要你授权。所选屏幕区域可能包含重叠窗口。黑色遮罩会替换排除范围的像素。\n"
        "AI 辅助暂未开放，不会发送本地或云端模型请求。\n"
        "单独确认的指定窗口操作可发送一次方向键。程序无法验证游戏是否执行该动作。\n"
        "学习文件和导出数据保存在你选择的位置。记录可能包含提供商名称和审核理由。分享前请检查文件。",
        "显示完整告知", "收起完整告知",
    ),
}


def _notice_guidance(code):
    return _NOTICE_GUIDANCE.get(code, _NOTICE_GUIDANCE["en-US"])


def _notice_action_labels(code):
    return tuple(language.text(key, code) for key in (
        "I have read and agree to the linked terms and privacy notice",
        "Remember this decision on this device",
        "Continue",
        "Cancel",
    ))


_NOTICE_STORAGE_UNAVAILABLE = {
    "en-US": "Storage is unavailable. Your choice and display language apply only to this session.",
    "en-GB": "Storage is unavailable. Your choice and display language apply only to this session.",
    "zh-HK": "儲存功能無法使用。你的選擇和顯示語言只適用於本次工作階段。",
    "zh-TW": "儲存功能無法使用。你的選擇和顯示語言只適用於本次工作階段。",
    "zh-CN": "存储功能无法使用。你的选择和显示语言仅适用于本次会话。",
}


def _notice_language_note(code, can_remember):
    if not can_remember:
        return _NOTICE_STORAGE_UNAVAILABLE.get(code, _NOTICE_STORAGE_UNAVAILABLE["en-US"])
    return language.text(
        "To remember this language, enable preference storage in Settings and select Save. "
        "Otherwise, it applies only to this session.", code,
    )


def _apply_notice_theme(window, code):
    from shadowplayer_worker.app.desktop_theme import apply_desktop_theme

    return apply_desktop_theme(window, code)["family"]


def _notice_scroller(window, tk, ttk):
    container = ttk.Frame(window)
    container.grid(row=0, column=0, sticky="nsew")
    container.rowconfigure(0, weight=1)
    container.columnconfigure(0, weight=1)
    # OpenAI-Codex_SourceCode03: make the outer notice an independent keyboard scroll target.
    focus_inset = 2
    canvas = tk.Canvas(
        container, highlightthickness=focus_inset, borderwidth=0,
        highlightcolor=COLORS["focus"], highlightbackground=COLORS["background"],
        background=COLORS["background"], takefocus=True, width=1, height=1,
    )
    scrollbar = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.grid(row=0, column=0, sticky="nsew")
    scrollbar.grid(row=0, column=1, sticky="ns")
    body = ttk.Frame(canvas)
    body.columnconfigure(0, weight=1)
    body_id = canvas.create_window(0, 0, window=body, anchor="nw")
    wrapped = []

    def resize(event):
        width = max(1, event.width - 2 * focus_inset)
        canvas.itemconfigure(body_id, width=width)
        for label in wrapped:
            label.configure(wraplength=max(100, width - 40))

    def scroll_notice(event):
        if event.keysym in ("Prior", "Next"):
            canvas.yview_scroll(-1 if event.keysym == "Prior" else 1, "pages")
        else:
            canvas.yview_moveto(0.0 if event.keysym == "Home" else 1.0)
        return "break"

    def reveal(event):
        try:
            widget = event.widget
            if not widget.winfo_exists() or not canvas.winfo_exists():
                return
            top = widget.winfo_rooty() - body.winfo_rooty()
            bottom = top + widget.winfo_height()
            visible_top = canvas.canvasy(focus_inset)
            height = max(1, canvas.winfo_height() - 2 * focus_inset)
            total = max(1, body.winfo_height())
            if top < visible_top:
                canvas.yview_moveto(max(0, top) / total)
            elif bottom > visible_top + height:
                canvas.yview_moveto(max(0, bottom - height) / total)
        except Exception:
            return

    canvas.bind("<Configure>", resize)
    for key in ("Prior", "Next", "Home", "End"):
        canvas.bind(f"<{key}>", scroll_notice)
    body.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
    return body, wrapped, reveal


def _bind_notice_focus(parent, reveal):
    for child in parent.winfo_children():
        child.bind("<FocusIn>", reveal, add="+")
        _bind_notice_focus(child, reveal)


def run_startup_notice(tk, ttk, link_open, *, storage_available=True):
    """Show the first-run notice in its own window before the app shell exists."""
    from tkinter import font as tkfont

    can_remember = storage_available is True
    result = {"accepted": False, "remember": False}
    try:
        window = tk.Tk()
    except tk.TclError:
        if not callable(getattr(tk, "register_tk_window", None)):
            raise
        raise StartupNoticeWindowError(display_unavailable=True) from None
    selected_code = language.current()
    window.title(_localized_template(
        "{0} — Terms, privacy and data use", selected_code, PRODUCT_VERSION_LABEL,
    ))
    _geometry(window, tk, window.winfo_screenwidth(), window.winfo_screenheight())
    if not _register_startup_window(tk, window):
        try:
            window.withdraw()
        except Exception:
            pass
        try:
            window.destroy()
        except Exception:
            pass
        raise StartupNoticeWindowError() from None
    language_controller = _install_language_ui(window)
    family = _apply_notice_theme(window, selected_code)
    window.columnconfigure(0, weight=1)
    window.rowconfigure(0, weight=1)
    body, wrapped, reveal = _notice_scroller(window, tk, ttk)

    header = ttk.Frame(body, padding=(12, 10, 12, 4))
    header.grid(row=0, column=0, sticky="ew")
    header.columnconfigure(0, weight=1)
    ttk.Label(header, text=PRODUCT_VERSION_LABEL, style="Title.TLabel").grid(
        row=0, column=0, sticky="w",
    )
    version_label = ttk.Label(
        header,
        text=_localized_template(
            "Notice version {0} · Last updated {1} · {2}", selected_code,
            NOTICE_VERSION, NOTICE_LAST_UPDATED, build_identity_label(),
        ),
        style="Muted.TLabel", justify="left",
    )
    version_label.grid(row=1, column=0, sticky="ew", pady=(4, 0))
    wrapped.append(version_label)
    base_size = 11
    scale_state = [0]
    reader_font = tkfont.Font(window, family=family, size=base_size)
    controls = _font_controls(header, ttk, reader_font, base_size, scale_state)
    controls.grid(row=2, column=0, sticky="w", pady=(4, 0))

    heading, summary, show_label, hide_label = _notice_guidance(selected_code)
    overview = ttk.Frame(body, padding=(12, 6, 12, 6))
    overview.grid(row=1, column=0, sticky="ew")
    overview.columnconfigure(0, weight=1)
    summary_heading = ttk.Label(overview, text=heading, style="Section.TLabel")
    summary_heading.grid(row=0, column=0, sticky="w")
    summary_label = ttk.Label(
        overview, text=summary, font=reader_font, justify="left", anchor="w",
    )
    summary_label.grid(row=1, column=0, sticky="ew", pady=(4, 6))
    wrapped.append(summary_label)
    details = ttk.Frame(overview)
    details.grid(row=3, column=0, sticky="ew")
    details.columnconfigure(0, weight=1)
    reader = _text_area(
        details, tk, ttk, _localized_disclosure_text(datetime.now().year, selected_code),
        reader_font, label="Offline notice — scroll to read", row=0, height=10,
    )
    details.grid_remove()
    details_visible = False

    def toggle_details():
        nonlocal details_visible
        details_visible = not details_visible
        if details_visible:
            details.grid()
        else:
            details.grid_remove()
        guidance = _notice_guidance(selected_code)
        details_button.configure(text=guidance[3 if details_visible else 2])

    details_button = ttk.Button(overview, text=show_label, command=toggle_details, takefocus=True)
    details_button.grid(row=2, column=0, sticky="w", pady=(0, 4))

    consent = tk.BooleanVar(master=window, value=False)
    remember = tk.BooleanVar(master=window, value=False)
    consent_label, remember_label, continue_label, cancel_label = _notice_action_labels(selected_code)
    choices = ttk.Frame(body, padding=(12, 0, 12, 4))
    choices.grid(row=2, column=0, sticky="ew")
    choices.columnconfigure(0, weight=1)
    combobox_factory = getattr(ttk, "Combobox", None)
    if combobox_factory is not None:
        language_row = ttk.Frame(choices)
        language_row.grid(row=0, column=0, sticky="ew", pady=(2, 2))
        ttk.Label(language_row, text="Display language").pack(anchor="w")
        language_names = tuple(language.LANGUAGE_NAMES[code] for code in _DISPLAY_LANGUAGE_CODES)
        code_by_name = dict(zip(language_names, _DISPLAY_LANGUAGE_CODES))
        language_selector = combobox_factory(
            language_row, name="display_language", state="readonly",
            values=language_names, width=20,
        )
        language_selector.pack(anchor="w", fill="x")
        if selected_code in _DISPLAY_LANGUAGE_CODES:
            language_selector.current(_DISPLAY_LANGUAGE_CODES.index(selected_code))

        def change_display_language(_event=None):
            nonlocal selected_code
            code = code_by_name.get(language_selector.get())
            if code is None:
                return "break"
            language.select(code)
            selected_code = code
            if language_controller is not None:
                language_controller.refresh()
            for widget, label in zip(
                    (agree, remember_check, continue_button, cancel_button),
                    _notice_action_labels(code)):
                widget.configure(text=label)
            reader_font.configure(family=_apply_notice_theme(window, code))
            heading, summary, show_label, hide_label = _notice_guidance(code)
            summary_heading.configure(text=heading)
            summary_label.configure(text=summary)
            details_button.configure(text=hide_label if details_visible else show_label)
            language_note.configure(text=_notice_language_note(code, can_remember))
            window.title(_localized_template(
                "{0} — Terms, privacy and data use", code, PRODUCT_VERSION_LABEL,
            ))
            version_label.configure(text=_localized_template(
                "Notice version {0} · Last updated {1} · {2}", code,
                NOTICE_VERSION, NOTICE_LAST_UPDATED, build_identity_label(),
            ))
            reader.configure(state="normal")
            reader.delete("1.0", "end")
            reader.insert("1.0", _localized_disclosure_text(datetime.now().year, code))
            reader.configure(state="disabled")
            return "break"

        language_selector.bind("<<ComboboxSelected>>", change_display_language)

    if combobox_factory is not None or not can_remember:
        language_note = ttk.Label(
            choices, text=_notice_language_note(selected_code, can_remember), justify="left",
        )
        language_note.grid(row=1, column=0, sticky="ew", pady=(0, 4))
        wrapped.append(language_note)

    agree = ttk.Checkbutton(
        choices, text=consent_label, variable=consent, takefocus=True,
    )
    agree.grid(row=2, column=0, sticky="w", pady=(2, 3))
    remember_check = ttk.Checkbutton(
        choices, text=remember_label, variable=remember, takefocus=True,
    )
    if not can_remember:
        remember_check.configure(state="disabled", takefocus=False)
    remember_check.grid(row=3, column=0, sticky="w", pady=(0, 4))
    _add_links(body, ttk, link_open, row=3, columns=1)
    _bind_notice_focus(body, reveal)

    actions = ttk.Frame(window, padding=(12, 4, 12, 12))
    actions.grid(row=1, column=0, sticky="ew")
    actions.columnconfigure(0, weight=1)
    actions.columnconfigure(1, weight=1)
    continue_button = ttk.Button(actions, text=continue_label, takefocus=True, state="disabled")
    cancel_button = ttk.Button(actions, text=cancel_label, takefocus=True)
    continue_button.grid(row=0, column=0, sticky="ew", padx=(0, 4))
    cancel_button.grid(row=0, column=1, sticky="ew", padx=(4, 0))

    def cancel(_event=None):
        result["accepted"] = False
        result["remember"] = False
        window.destroy()
        return "break"

    def accept():
        if not consent.get():
            return
        result["accepted"] = True
        result["remember"] = can_remember and bool(remember.get())
        window.destroy()

    def update_continue(*_args):
        continue_button.configure(state="normal" if consent.get() else "disabled")

    consent.trace_add("write", update_continue)
    continue_button.configure(command=accept)
    cancel_button.configure(command=cancel)
    window.protocol("WM_DELETE_WINDOW", cancel)
    window.bind("<Escape>", cancel)
    window.after(0, cancel_button.focus_set)
    window.mainloop()
    return result["accepted"], result["remember"]

def _bind_header_wrap(header, *labels):
    """Wrap header text to the available width after its horizontal padding."""
    last_width = None

    def resize(event):
        nonlocal last_width
        width = max(1, event.width - 24)
        if width == last_width:
            return
        last_width = width
        for label in labels:
            label.configure(wraplength=width)

    header.bind("<Configure>", resize, add="+")


def open_about_dialog(parent, tk, ttk, link_open, revoke_callback):
    """Open a resizable, scrollable About view with explicit local-decision reset."""
    from tkinter import font as tkfont

    dialog = tk.Toplevel(parent)
    language_controller = _install_language_ui(dialog)
    if language_controller is not None:
        dialog._display_language_controller = language_controller
    selected_code = language.current()
    family = _apply_notice_theme(dialog, selected_code)
    dialog.title(_localized_template(
        "{0} — About, license and privacy", selected_code, PRODUCT_VERSION_LABEL,
    ))
    dialog.transient(parent)
    _geometry(dialog, tk, dialog.winfo_screenwidth(), dialog.winfo_screenheight())
    dialog.columnconfigure(0, weight=1)
    dialog.rowconfigure(1, weight=1)
    header = ttk.Frame(dialog, padding=(12, 10, 12, 4))
    header.grid(row=0, column=0, sticky="ew")
    header.columnconfigure(0, weight=1)
    title_label = ttk.Label(
        header, text=_localized_template("About, license and privacy", selected_code),
        style="Title.TLabel", justify="left", anchor="w", wraplength=1,
    )
    title_label.grid(row=0, column=0, sticky="ew")
    version_label = ttk.Label(
        header,
        text=_localized_template(
            "{0} · Notice version {1} · Last updated {2} · {3}",
            selected_code,
            PRODUCT_VERSION_LABEL,
            NOTICE_VERSION,
            NOTICE_LAST_UPDATED,
            build_identity_label(),
        ),
        style="Muted.TLabel", justify="left", anchor="w", wraplength=1,
    )
    version_label.grid(row=1, column=0, sticky="ew", pady=(3, 0))
    _bind_header_wrap(header, title_label, version_label)
    base_size = 11
    reader_font = tkfont.Font(dialog, family=family, size=base_size)
    controls = _font_controls(header, ttk, reader_font, base_size, [0])
    controls.grid(row=2, column=0, sticky="w", pady=(4, 0))
    reader = _text_area(
        dialog, tk, ttk, _localized_disclosure_text(datetime.now().year, selected_code), reader_font,
        label="About and local data practices — scroll to read",
    )
    _add_links(dialog, ttk, link_open)
    actions = ttk.Frame(dialog, padding=(12, 4, 12, 12))
    actions.grid(row=3, column=0, sticky="ew")
    ttk.Button(actions, text="Withdraw notice acceptance and close app",
               takefocus=True, command=revoke_callback).pack(side="left")
    ttk.Button(actions, text="Close", takefocus=True,
               command=dialog.destroy).pack(side="right")
    dialog.bind("<Escape>", lambda _event: dialog.destroy())
    dialog.after(0, reader.focus_set)
    return dialog


def build_settings_data_summary(current_year: int) -> str:
    """Return settings text with current copyright year and local retention facts."""
    selected_code = language.current()
    body = _localized_disclosure_text(current_year, selected_code)
    return "\n\n".join((
        language.text("Home panel selection is session-only unless you separately enable preference storage.", selected_code),
        language.text(
            "With preference storage enabled, the file can store your selected home panel, "
            "the display language you save in Settings, and up to ten local ZIP paths, "
            "names, sample counts, and dates.",
            selected_code,
        ),
        _localized_template(
            "Notice acceptance is a separate decision. The app stores only notice version {0} when you explicitly choose to remember it.",
            selected_code,
            NOTICE_VERSION,
        ),
        language.text(
            "Use ‘Withdraw notice acceptance and close app’ in About to invalidate that version. This does not delete projects or modify preference settings.",
            selected_code,
        ),
        body,
    ))


# OpenAI-Codex
# Signature: OpenAI-Codex_LinuxCore

# Signature: OpenAI-Codex_SourceCode01

# Signature: OpenAI-Codex_ConsentRev49

# Signature: OpenAI-Codex_SC01
# Signature: OpenAI-Codex_SC04n
