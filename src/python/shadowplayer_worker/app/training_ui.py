"""Presentation and responsive layout for the embedded training pages.

Signatures: OpenAI-Codex_Training49, OpenAI-Codex_SourceCode04, OpenAI-Codex_SourceCode01
"""

import re

from shadowplayer_worker.app.locale_practice import TRAINING_ENGLISH_COPY

# Exact app-owned labels only. Other messages use the shared display dictionary.
_TRAINING_MESSAGES = {
    # OpenAI-Codex_SourceCode01: preserve actionable ZIP guidance across display languages.
    "Wait for the current learning operation to finish before exporting a ZIP.": (
        "Wait for the current learning operation to finish before exporting a ZIP.",
        "請等待目前的學習作業完成，再匯出 ZIP。",
        "請等待目前的學習作業完成，再匯出 ZIP。",
        "请等待当前的学习操作完成，再导出 ZIP。",
    ),
    "Train a PlayStyle model in Teach, or load a compatible learning ZIP.": (
        "Train a PlayStyle model in Teach, or load a compatible learning ZIP.",
        "請在「示範教學」訓練 PlayStyle 模型，或載入相容的學習 ZIP。",
        "請在「示範教學」訓練 PlayStyle 模型，或載入相容的學習 ZIP。",
        "请在“示范教学”训练 PlayStyle 模型，或加载兼容的学习 ZIP。",
    ),
    "Select Learning data or Model to include PlayStyle in the ZIP.": (
        "Select Learning data or Model to include PlayStyle in the ZIP.",
        "請勾選「學習資料」或「模型」，將 PlayStyle 納入 ZIP。",
        "請勾選「學習資料」或「模型」，將 PlayStyle 納入 ZIP。",
        "请勾选“学习数据”或“模型”，将 PlayStyle 纳入 ZIP。",
    ),
    "There is no monitor or AI review activity to export.": (
        "There is no monitor or AI review activity to export.",
        "沒有可匯出的監控或 AI 審閱活動。",
        "沒有可匯出的監控或 AI 檢閱活動。",
        "没有可导出的监控或 AI 审阅活动。",
    ),
    "Load a compatible Temporal ZIP, or manually select PlayStyle in Imitate before exporting.": (
        "Load a compatible Temporal ZIP, or manually select PlayStyle in Imitate before exporting.",
        "請載入相容的 Temporal ZIP，或在「模仿」手動選擇 PlayStyle 後再匯出。",
        "請載入相容的 Temporal ZIP，或在「模仿」手動選擇 PlayStyle 後再匯出。",
        "请加载兼容的 Temporal ZIP，或在“模仿”手动选择 PlayStyle 后再导出。",
    ),
    "No recorded round status or AI mode is available. Clear the option to export the ordinary ZIP.": (
        "No recorded round status or AI mode is available. Clear the option to export the ordinary ZIP.",
        "沒有已記錄的回合狀態或 AI 模式。取消勾選該選項可匯出一般 ZIP。",
        "沒有已記錄的回合狀態或 AI 模式。取消勾選該選項可匯出一般 ZIP。",
        "没有已记录的回合状态或 AI 模式。取消勾选该选项可导出普通 ZIP。",
    ),
    "The current PlayStyle samples could not be verified for export.": (
        "The current PlayStyle samples could not be verified for export.",
        "無法核實目前的 PlayStyle 樣本是否可匯出。",
        "無法驗證目前的 PlayStyle 樣本是否可匯出。",
        "无法验证当前的 PlayStyle 样本是否可导出。",
    ),
    "Review the selected visual projects before exporting.": (
        "Review the selected visual projects before exporting.",
        "所選的視覺專案無效。請檢查選擇後再匯出。",
        "所選的視覺專案無效。請檢查選擇後再匯出。",
        "所选的视觉项目无效。请检查选择后再导出。",
    ),
    "Start Teach": ("Start Teach", "開始示範教學", "開始示範教學", "开始示范教学"),
    "Keyboard arrows are available. Additional device inputs are off.": (
        "Keyboard arrows are available. Additional device inputs are off.",
        "可使用鍵盤方向鍵。其他輸入裝置已關閉。",
        "可使用鍵盤方向鍵。其他輸入裝置已關閉。",
        "可使用键盘方向键。其他输入设备已关闭。",
    ),
}


def training_text(source, code=None):
    from shadowplayer_worker.app import display_language as language

    code = language.current() if code is None else code
    index = {"en-GB": 0, "zh-HK": 1, "zh-TW": 2, "zh-CN": 3}.get(code)
    parts = re.split(r"(\r\n|\r|\n)", source)
    for position in range(0, len(parts), 2):
        line = parts[position]
        translations = _TRAINING_MESSAGES.get(line)
        if code == "en-US" and line in TRAINING_ENGLISH_COPY:
            parts[position] = TRAINING_ENGLISH_COPY[line]
        elif translations is None:
            parts[position] = language.text(line, code)
        elif index is not None:
            parts[position] = translations[index]
    return "".join(parts)


def training_palette():
    from shadowplayer_worker.app.desktop_theme import COLORS

    return COLORS


def training_font(root, role="body", code=None):
    from shadowplayer_worker.app import display_language as language
    from shadowplayer_worker.app.desktop_theme import FONT_POINTS, font_family_for_locale

    code = language.current() if code is None else code
    return (font_family_for_locale(root, code), FONT_POINTS[role],
            "bold" if role in ("title", "section") else "normal")


def training_score_text(source, code=None):
    """Translate only the fixed score labels, leaving measured values unchanged."""
    labels = {"Human": "Manual", "Teach": "Teach", "Visual": "Visual rule", "Imitation": "Imitate"}
    lines = []
    for line in source.split("\n"):
        name, separator, value = line.partition("    ")
        if separator and name in labels:
            label = training_text(labels[name], code)
            value = training_text(value, code) if value == "No completed round" else value
            lines.append(label + separator + value)
        else:
            lines.append(line)
    return "\n".join(lines)


def bind_training_text(widget, source, *, font_role=None):
    """Keep the English source when the shared language controller refreshes."""
    def refresh(code=None):
        options = {"text": training_text(source, code)}
        if font_role is not None:
            options["font"] = training_font(widget.winfo_toplevel(), font_role, code)
        widget.configure(**options)

    widget._shadowplayer_refresh_choice_labels = refresh
    refresh()
    return widget


def bind_training_variable(widget, source, role="body", renderer=training_text):
    """Render local text without changing the English source variable."""
    display = type(source)(master=widget, value=renderer(source.get()))
    widget.configure(textvariable=display)

    def refresh(code=None):
        display.set(renderer(source.get(), code))
        widget.configure(font=training_font(widget.winfo_toplevel(), role, code))

    def changed(*_args):
        display.set(renderer(source.get()))

    trace = source.trace_add("write", changed)

    def dispose(event):
        if event.widget is widget:
            source.trace_remove("write", trace)

    widget.bind("<Destroy>", dispose, add="+")
    widget._shadowplayer_training_display = display
    widget._shadowplayer_refresh_choice_labels = refresh
    refresh()


def bind_training_wrap(widget, viewport, *, inset=32):
    """Wrap to the actual viewport, including at high display scales."""
    def resize(_event=None):
        width = max(1, viewport.winfo_width() - inset)
        if int(widget.cget("wraplength") or 0) != width:
            widget.configure(wraplength=width)

    viewport.bind("<Configure>", resize, add="+")
    widget.bind("<Map>", resize, add="+")
    return widget


def training_input_columns(width, requested_widths=(), *, gap=12, maximum=4):
    """Fit complete controls using their requested pixel widths."""
    if (type(width) is not int or width <= 0 or not requested_widths
            or any(type(value) is not int or value <= 0 for value in requested_widths)):
        return 1
    return max(1, min(maximum, (width + gap) // (max(requested_widths) + gap)))


def bind_training_columns(viewport, controls, *, maximum=4, inset=32, on_layout=None):
    """Regrid the same widgets; do not recreate controls or change their focus."""
    controls = tuple(controls)
    state = {"pending": False, "columns": None}

    def layout():
        state["pending"] = False
        if not viewport.winfo_exists() or not controls:
            return
        width = max(1, viewport.winfo_width() - inset)
        columns = training_input_columns(
            width, tuple(widget.winfo_reqwidth() for widget in controls), maximum=maximum,
        )
        if columns == state["columns"]:
            return
        state["columns"] = columns
        for index, widget in enumerate(controls):
            widget.grid(row=index // columns, column=index % columns, sticky="w", padx=6, pady=2)
        if on_layout is not None:
            on_layout(columns)

    def schedule(_event=None):
        if not state["pending"]:
            state["pending"] = True
            viewport.after_idle(layout)

    viewport.bind("<Configure>", schedule, add="+")
    for widget in controls:
        widget.bind("<Configure>", schedule, add="+")
    schedule()


def training_canvas_frame(parent, tk):
    """Keep the focus indicator outside the fixed-size, capturable canvas."""
    frame = tk.Frame(parent, bg=training_palette()["panel"], padx=3, pady=3, takefocus=False)
    frame.pack(anchor="w")
    return frame


def bind_training_canvas_focus(canvas, frame):
    """Preserve existing focus handlers, including the stop-on-focus-loss guard."""
    def focused(_event):
        frame.configure(bg=training_palette()["focus"])

    def unfocused(_event):
        frame.configure(bg=training_palette()["panel"])

    canvas.bind("<FocusIn>", focused, add="+")
    canvas.bind("<FocusOut>", unfocused, add="+")


def training_scroll_units(event):
    """Convert local Tk wheel events to bounded scroll units."""
    number = getattr(event, "num", None)
    if number == 4:
        return -1
    if number == 5:
        return 1
    delta = getattr(event, "delta", 0)
    if not isinstance(delta, int) or not delta:
        return 0
    amount = min(3, max(1, abs(delta) // 120))
    return -amount if delta > 0 else amount


def bind_training_scroll(canvas, content):
    """Scroll only this settings viewport, without changing focused input values."""
    # OpenAI-Codex_SourceCode03: let focus reveal align to an exact pixel.
    canvas.configure(yscrollincrement=1)

    def wheel(event):
        units = training_scroll_units(event)
        if not units:
            return None
        previous_top = canvas.yview()[0]
        canvas.yview_scroll(units * 24, "units")
        # OpenAI-Codex_SourceCode03: suppress class wheel edits even at a scroll boundary.
        if (canvas.yview()[0] != previous_top
                or event.widget.winfo_class() in ("TCombobox", "TSpinbox", "Spinbox")):
            return "break"
        return None

    pending = [canvas, content]
    while pending:
        widget = pending.pop()
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            widget.bind(sequence, wheel, add="+")
        if widget is not canvas:
            pending.extend(widget.winfo_children())
