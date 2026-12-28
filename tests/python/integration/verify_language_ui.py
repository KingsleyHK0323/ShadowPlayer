"""Verify localized startup and settings behavior on a disposable hosted Windows runner.

The check uses real Tk widgets. It confines app paths to a fresh RUNNER_TEMP
profile and denies browser, network, provider, device, file-picker, and window actions.
Its preference fixture is synthetic; the notice flow is cancelled and never accepted.

OpenAI-Codex_qa_language_windows
"""

# OpenAI-Codex_SourceCode01

from __future__ import annotations

from contextlib import ExitStack
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import urllib.request


EXPECTED_LANGUAGES = (
    ("en-GB", "English (UK)"),
    ("en-US", "English (US)"),
    ("zh-HK", "繁體中文（香港）"),
    ("zh-TW", "繁體中文（台灣）"),
    ("zh-CN", "简体中文"),
)
EXPECTED_NAVIGATION = {
    "en-GB": ("Home", "Game Monitor", "Teach", "Imitate", "AI assist", "Learning data"),
    "en-US": ("Home", "Game Monitor", "Teach", "Imitate", "AI assist", "Learning data"),
    "zh-HK": ("首頁", "遊戲監察", "示範教學", "模仿", "AI 輔助", "學習資料"),
    "zh-TW": ("首頁", "遊戲監控", "示範教學", "模仿", "AI 輔助", "學習資料"),
    "zh-CN": ("首页", "游戏监控", "示范教学", "模仿", "AI 辅助", "学习数据"),
}
SETTINGS_LABELS = {
    "en-GB": "Settings",
    "en-US": "Settings",
    "zh-HK": "設定",
    "zh-TW": "設定",
    "zh-CN": "设置",
}
SAVE_LABELS = {
    "en-GB": "Save",
    "en-US": "Save",
    "zh-HK": "儲存",
    "zh-TW": "儲存",
    "zh-CN": "保存",
}
CLOSE_LABELS = {
    "en-GB": "Close",
    "en-US": "Close",
    "zh-HK": "關閉",
    "zh-TW": "關閉",
    "zh-CN": "关闭",
}
CONTINUE_LABELS = {
    "en-GB": "Continue",
    "en-US": "Continue",
    "zh-HK": "繼續",
    "zh-TW": "繼續",
    "zh-CN": "继续",
}
CANCEL_LABELS = {
    "en-GB": "Cancel",
    "en-US": "Cancel",
    "zh-HK": "取消",
    "zh-TW": "取消",
    "zh-CN": "取消",
}
REMEMBER_LABELS = {
    "en-GB": "Remember this decision on this device",
    "en-US": "Remember this decision on this device",
    "zh-HK": "在此裝置記住此決定",
    "zh-TW": "在此裝置記住此決定",
    "zh-CN": "在此设备记住此决定",
}
AGREEMENT_LABELS = {
    "en-GB": "I have read and agree to the linked terms and privacy notice",
    "en-US": "I have read and agree to the linked terms and privacy notice",
    "zh-HK": "我已閱讀並同意連結中的條款及私隱告知",
    "zh-TW": "我已閱讀並同意連結中的條款及隱私告知",
    "zh-CN": "我已阅读并同意链接中的条款和隐私告知",
}
NOTICE_OVERVIEW = {
    "en-GB": ("Key points", "Local capture requires your authorisation.",
              "Show full notice", "Hide full notice"),
    "en-US": ("Key points", "Local capture requires your authorization.",
              "Show full notice", "Hide full notice"),
    "zh-HK": ("重點摘要", "本機擷取須由你授權。", "顯示完整告知", "收起完整告知"),
    "zh-TW": ("重點摘要", "本機擷取須經你授權。", "顯示完整告知", "收合完整告知"),
    "zh-CN": ("重点摘要", "本机捕获需要你授权。", "显示完整告知", "收起完整告知"),
}
DISPLAY_LANGUAGE_LABELS = {
    "en-GB": "Display language",
    "en-US": "Display language",
    "zh-HK": "顯示語言",
    "zh-TW": "顯示語言",
    "zh-CN": "显示语言",
}
STORAGE_LABELS = {
    "en-GB": "Save home and display language preferences and recent local ZIP metadata on this device",
    "en-US": "Save home and display language preferences and recent local ZIP metadata on this device",
    "zh-HK": "在此裝置儲存首頁及顯示語言偏好設定，以及最近的本機 ZIP 中繼資料",
    "zh-TW": "在此裝置儲存首頁及顯示語言偏好設定，以及最近的本機 ZIP 中繼資料",
    "zh-CN": "在此设备保存首页和显示语言偏好设置，以及最近的本地 ZIP 元数据",
}
WORKSPACE_SCOPE_CHOICES = {
    "en-GB": ("Current root", "All open roots"),
    "en-US": ("Current root", "All open roots"),
    "zh-HK": ("目前根目錄", "所有已開啟的根目錄"),
    "zh-TW": ("目前根目錄", "所有已開啟的根目錄"),
    "zh-CN": ("当前根目录", "所有已打开的根目录"),
}
AI_CONFIGURATION_LABELS = {
    "en-GB": "Configure AI…",
    "en-US": "Configure AI…",
    "zh-HK": "設定 AI…",
    "zh-TW": "設定 AI…",
    "zh-CN": "配置 AI…",
}
RECORD_EXAMPLE_LABELS = {
    "en-GB": "Record shown example",
    "en-US": "Record shown example",
    "zh-HK": "記錄目前畫面示範",
    "zh-TW": "紀錄目前畫面示範",
    "zh-CN": "记录当前画面示范",
}
DIGIT_STRIP_LABELS = {
    "en-GB": (
        "Read digit strip locally", "Hide digit strip", "Select digit region…",
        "Region: not selected", "Apply region", "Confirm sample", "Read digits",
        "Compare values",
    ),
    "en-US": (
        "Read digit strip locally", "Hide digit strip", "Select digit region…",
        "Region: not selected", "Apply region", "Confirm sample", "Read digits",
        "Compare values",
    ),
    "zh-HK": (
        "在本機讀取數字列", "隱藏數字列", "選取數字區域…", "區域：尚未選取",
        "套用區域", "確認樣本", "讀取數字", "比較數值",
    ),
    "zh-TW": (
        "在本機讀取數字列", "隱藏數字列", "選取數字區域…", "區域：尚未選取",
        "套用區域", "確認樣本", "讀取數字", "比較數值",
    ),
    "zh-CN": (
        "在本地读取数字带", "隐藏数字带", "选择数字区域…", "区域：尚未选择",
        "应用区域", "确认样本", "读取数字", "比较数值",
    ),
}
UNDO_LAST_SAMPLE_LABELS = {
    "en-GB": "Undo last sample",
    "en-US": "Undo last sample",
    "zh-HK": "撤回最後一筆樣本",
    "zh-TW": "撤回最後一筆樣本",
    "zh-CN": "撤销最后一条样本",
}
DIRECTION_LABELS = {
    "en-GB": ("Left to right", "Right to left"),
    "en-US": ("Left to right", "Right to left"),
    "zh-HK": ("由左至右", "由右至左"),
    "zh-TW": ("由左至右", "由右至左"),
    "zh-CN": ("从左到右", "从右到左"),
}
UI_TIMEOUT_MS = 90_000
SCREEN_DATA_SENTINEL = "ScreenData:ModelLabel_42"
SYNTHETIC_SAVED_LANGUAGE = "zh-HK"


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


def _emit_failure(stage: str, code: str, line: int) -> int:
    print(f"LANGUAGE_UI_FAILED stage={stage} code={code} line={line}", file=sys.stderr)
    return 1


def _validate_host() -> Path:
    _check(sys.platform == "win32", "HOST", "WINDOWS_REQUIRED")
    _check(len(sys.argv) == 1, "HOST", "ARGUMENTS_NOT_ALLOWED")
    _check(sys.flags.isolated == 1, "HOST", "ISOLATED_MODE_REQUIRED")
    _check(sys.flags.dont_write_bytecode == 1, "HOST", "NO_BYTECODE_MODE_REQUIRED")

    expected_environment = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer",
        "GITHUB_REF": "refs/heads/Source_Code",
        "RUNNER_ENVIRONMENT": "github-hosted",
        "RUNNER_OS": "Windows",
        "SHADOWPLAYER_HOSTED_UI": "1",
    }
    for name, value in expected_environment.items():
        _check(os.environ.get(name) == value, "HOST", "RUNNER_IDENTITY_MISMATCH")

    runner_temp_value = os.environ.get("RUNNER_TEMP")
    _check(isinstance(runner_temp_value, str) and bool(runner_temp_value),
           "HOST", "RUNNER_TEMP_REQUIRED")
    runner_temp_input = Path(runner_temp_value)
    _check(not runner_temp_input.is_symlink(), "HOST", "RUNNER_TEMP_REPARSE_POINT")
    runner_temp_info = runner_temp_input.stat()
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    _check((getattr(runner_temp_info, "st_file_attributes", 0) & reparse_flag) == 0,
           "HOST", "RUNNER_TEMP_REPARSE_POINT")
    runner_temp = runner_temp_input.resolve(strict=True)
    _check(runner_temp.is_dir(), "HOST", "RUNNER_TEMP_UNAVAILABLE")
    _check(not runner_temp.is_symlink(), "HOST", "RUNNER_TEMP_REPARSE_POINT")

    profile_value = tempfile.mkdtemp(prefix="shadowplayer-language-ui-", dir=str(runner_temp))
    profile = Path(profile_value).resolve(strict=True)
    _check(profile.parent == runner_temp, "HOST", "PROFILE_OUTSIDE_RUNNER_TEMP")
    _check(not profile.is_symlink(), "HOST", "PROFILE_REPARSE_POINT")
    _check(not any(profile.iterdir()), "HOST", "PROFILE_NOT_EMPTY")
    return profile


def _widgets(parent):
    pending = list(parent.winfo_children())
    while pending:
        widget = pending.pop()
        yield widget
        pending.extend(widget.winfo_children())


def _buttons(parent, label: str, *, mapped: bool = False):
    result = []
    for widget in _widgets(parent):
        if widget.winfo_class() != "TButton":
            continue
        if str(widget.cget("text")) != label:
            continue
        if mapped and widget.winfo_ismapped() != 1:
            continue
        result.append(widget)
    return result


def _one_button(parent, label: str, stage: str, code: str, *, mapped: bool = True):
    matches = _buttons(parent, label, mapped=mapped)
    _check(len(matches) == 1, stage, code)
    return matches[0]


def _displayed_widget_text(root, widget) -> str:
    variable_name = str(widget.cget("textvariable"))
    if variable_name:
        return str(root.getvar(variable_name))
    return str(widget.cget("text"))


def _one_digit_strip_button(parent, root, label: str, code: str):
    matches = [
        widget for widget in _widgets(parent)
        if widget.winfo_class() == "TButton"
        and widget.winfo_ismapped() == 1
        and _displayed_widget_text(root, widget) == label
    ]
    _check(len(matches) == 1, "DIGIT_STRIP", code)
    return matches[0]


def _verify_digit_strip_panel(root, code: str, data_entry) -> None:
    (expand_label, collapse_label, select_label, region_label, apply_label,
     confirm_label, read_label, compare_label) = DIGIT_STRIP_LABELS[code]
    stage = "DIGIT_STRIP"
    expand = _one_digit_strip_button(root, root, expand_label, "EXPAND_BUTTON_NOT_UNIQUE")
    _check(str(expand.cget("state")) == "normal", stage, "PANEL_NOT_AVAILABLE")
    expand.invoke()
    root.update_idletasks()
    panel = expand.master

    _one_digit_strip_button(panel, root, collapse_label, "COLLAPSE_BUTTON_NOT_UNIQUE")
    undo = _one_digit_strip_button(
        panel, root, UNDO_LAST_SAMPLE_LABELS[code], "UNDO_BUTTON_NOT_UNIQUE",
    )
    _check(str(undo.cget("state")) == "disabled",
           stage, "UNDO_ENABLED_WITHOUT_SAMPLE")
    region_matches = [
        widget for widget in _widgets(root)
        if widget.winfo_class() == "TLabel"
        and widget.winfo_ismapped() == 1
        and _displayed_widget_text(root, widget) == region_label
    ]
    _check(len(region_matches) == 1, stage, "REGION_LABEL_NOT_UNIQUE")
    select = _one_digit_strip_button(panel, root, select_label, "SELECT_REGION_BUTTON_NOT_UNIQUE")
    apply = _one_digit_strip_button(panel, root, apply_label, "APPLY_REGION_BUTTON_NOT_UNIQUE")
    confirm = _one_digit_strip_button(panel, root, confirm_label, "CONFIRM_BUTTON_NOT_UNIQUE")
    read = _one_digit_strip_button(panel, root, read_label, "READ_BUTTON_NOT_UNIQUE")
    compare = _one_digit_strip_button(panel, root, compare_label, "COMPARE_BUTTON_NOT_UNIQUE")
    direction_values = DIRECTION_LABELS[code]
    direction_choices = [
        widget for widget in _widgets(panel)
        if widget.winfo_class() == "TCombobox"
        and widget.winfo_ismapped() == 1
        and tuple(str(value) for value in widget.cget("values")) == direction_values
    ]
    _check(len(direction_choices) == 1,
           stage, "DIRECTION_CHOICES_NOT_UNIQUE_OR_ORDERED")
    direction_choice = direction_choices[0]
    _check(str(direction_choice.cget("state")) == "readonly",
           stage, "DIRECTION_CHOICE_NOT_READONLY")
    _check(direction_choice.current() == -1,
           stage, "DIRECTION_CHOICE_SELECTED_WITHOUT_USER_INPUT")
    _check(str(select.cget("state")) == "normal", stage, "SELECT_CONTROL_UNAVAILABLE")
    _check(str(apply.cget("state")) == "normal", stage, "APPLY_CONTROL_UNAVAILABLE")
    _check(str(confirm.cget("state")) == "disabled", stage, "CONFIRM_ENABLED_WITHOUT_FRAME")
    _check(str(read.cget("state")) == "disabled", stage, "READ_ENABLED_WITHOUT_SAMPLES")
    _check(str(compare.cget("state")) == "disabled", stage, "COMPARE_ENABLED_WITHOUT_READINGS")
    _check(str(data_entry.get()) == SCREEN_DATA_SENTINEL,
           stage, "DATA_ENTRY_CHANGED_WHILE_EXPANDING")

    _one_digit_strip_button(panel, root, collapse_label, "COLLAPSE_BUTTON_NOT_UNIQUE").invoke()
    root.update_idletasks()
    _one_digit_strip_button(root, root, expand_label, "REOPEN_BUTTON_NOT_UNIQUE")
    _check(not [widget for widget in _widgets(panel)
                if widget.winfo_class() == "TButton"
                and widget.winfo_ismapped() == 1
                and _displayed_widget_text(root, widget) == collapse_label],
           stage, "PANEL_DID_NOT_COLLAPSE")
    _check(not [widget for widget in _widgets(panel)
                if widget.winfo_class() == "TButton"
                and widget.winfo_ismapped() == 1
                and _displayed_widget_text(root, widget) == select_label],
           stage, "PANEL_CONTENT_REMAINS_MAPPED")
    _check(str(data_entry.get()) == SCREEN_DATA_SENTINEL,
           stage, "DATA_ENTRY_CHANGED_WHILE_COLLAPSING")


def _top_levels(root):
    return tuple(widget for widget in root.winfo_children()
                 if widget.winfo_class() == "Toplevel")


def _new_top_level(root, before, stage: str, code: str):
    after = tuple(widget for widget in _top_levels(root) if widget not in before)
    _check(len(after) == 1, stage, code)
    return after[0]


def _display_language_combo(parent, stage: str):
    matches = [
        widget for widget in _widgets(parent)
        if widget.winfo_class() == "TCombobox" and widget.winfo_name() == "display_language"
    ]
    _check(len(matches) == 1, stage, "LANGUAGE_COMBO_NOT_UNIQUE")
    combo = matches[0]
    _check(str(combo.cget("state")) == "readonly", stage, "LANGUAGE_COMBO_NOT_READONLY")
    return combo


def _set_language_combo(root, combo, language, code: str, stage: str) -> None:
    expected_names = tuple(name for _, name in EXPECTED_LANGUAGES)
    values = tuple(combo.cget("values"))
    _check(values == expected_names, stage, "LANGUAGE_OPTIONS_MISMATCH")
    expected_name = dict(EXPECTED_LANGUAGES)[code]
    combo.set(expected_name)
    combo.event_generate("<<ComboboxSelected>>")
    root.update()
    _check(combo.get() == expected_name, stage, "LANGUAGE_SELECTION_NOT_VISIBLE")


def _workspace_choice_fixture(root, tk, ttk, display_choices, code: str):
    # Exercise the actual localized combobox binding without opening workspace roots.
    parent = ttk.Frame(root, padding=1)
    parent.place(relx=1.0, rely=1.0, anchor="se", x=-3, y=-3, width=224, height=32)
    source_var = tk.StringVar(master=root, value="Current root")
    source_values = ("Current root", "All open roots")
    combo = ttk.Combobox(
        parent, state="readonly", textvariable=source_var, values=source_values,
    )
    combo.pack(fill="both", expand=True)
    _check(display_choices.bind_display_choices(combo, source_var) is True,
           "WORKSPACE_CHOICES", "CHOICE_BINDING_FAILED")
    root.update_idletasks()
    _check(parent.winfo_ismapped() == 1, "WORKSPACE_CHOICES", "FIXTURE_ROW_NOT_MAPPED")
    _check(combo.winfo_ismapped() == 1, "WORKSPACE_CHOICES", "FIXTURE_COMBO_NOT_MAPPED")
    _check(str(combo.cget("state")) == "readonly",
           "WORKSPACE_CHOICES", "CHOICE_NOT_READONLY")
    _check(str(combo.cget("textvariable")) == "",
           "WORKSPACE_CHOICES", "SOURCE_VARIABLE_NOT_ISOLATED")
    _assert_workspace_choice(combo, source_var, code, "Current root")
    return combo, source_var


def _assert_workspace_choice(combo, source_var, code: str, source_value: str) -> None:
    expected_values = WORKSPACE_SCOPE_CHOICES[code]
    selected_index = 0 if source_value == "Current root" else 1
    actual_values = tuple(str(value) for value in combo.cget("values"))
    _check(actual_values == expected_values,
           "WORKSPACE_CHOICES", "LOCALIZED_VALUES_MISMATCH")
    _check(source_var.get() == source_value,
           "WORKSPACE_CHOICES", "BUSINESS_VALUE_CHANGED")
    _check(combo.current() == selected_index,
           "WORKSPACE_CHOICES", "SELECTION_ID_MISMATCH")
    _check(combo.get() == expected_values[selected_index],
           "WORKSPACE_CHOICES", "VISIBLE_SELECTION_MISMATCH")


def _select_workspace_choice(root, combo, source_var, source_value: str) -> None:
    source_values = ("Current root", "All open roots")
    _check(source_value in source_values, "WORKSPACE_CHOICES", "INVALID_FIXTURE_VALUE")
    combo.current(source_values.index(source_value))
    combo.event_generate("<<ComboboxSelected>>")
    root.update()
    _check(source_var.get() == source_value,
           "WORKSPACE_CHOICES", "SELECTED_BUSINESS_VALUE_MISMATCH")


def _variable_is_false(parent, widget, stage: str, code: str) -> None:
    variable_name = str(widget.cget("variable"))
    _check(bool(variable_name), stage, code)
    value = parent.getvar(variable_name)
    _check(value in (0, "0", False), stage, code)


def _invoke_window_close(window, stage: str, code: str) -> None:
    callback = window.tk.call("wm", "protocol", window._w, "WM_DELETE_WINDOW")
    _check(bool(callback), stage, code)
    window.tk.call(callback)


def _watch_destroy(root, state, key: str) -> None:
    def on_destroy(event) -> None:
        if event.widget is root:
            state[key] = True

    root.bind("<Destroy>", on_destroy, add="+")


def _destroy_safely(root, tk) -> None:
    try:
        root.destroy()
    except tk.TclError:
        pass


def _safe_driver(root, tk, state, phase: str, driver) -> None:
    try:
        driver(root)
    except _CheckFailure as error:
        state[phase + "_failure"] = error
        _destroy_safely(root, tk)
    except BaseException as error:
        state[phase + "_failure"] = _CheckFailure(
            "CALLBACK", "UNEXPECTED_EXCEPTION", _last_traceback_line(error.__traceback__),
        )
        _destroy_safely(root, tk)


def _profile_files(profile: Path):
    files = []
    for path in profile.rglob("*"):
        if path.is_symlink():
            raise _CheckFailure("PROFILE", "PROFILE_REPARSE_POINT", sys._getframe(0).f_lineno)
        if path.is_file():
            files.append(path)
    return tuple(files)


def _assert_language_not_persisted(profile: Path) -> None:
    for path in _profile_files(profile):
        payload = path.read_bytes()
        _check(b'"display_language"' not in payload,
               "PERSISTENCE", "LANGUAGE_WRITTEN_WITHOUT_CONSENT")


def _assert_identity(root, code: str) -> None:
    from verify_shell_common import button, open_navigation

    labels = [widget for widget in _widgets(root)
              if widget.winfo_class() == "TLabel" and str(widget.cget("text")) == "SHADOWPLAYER"]
    _check(len(labels) == 1, "IMMUTABLE", "BRAND_VALUE_CHANGED")
    home = _navigation_buttons(root, code)[EXPECTED_NAVIGATION[code][0]]
    open_navigation(root, home)
    identity = button(home.master, "KingsleyHK0323  ↗", direct=True)
    _check(identity.winfo_viewable() == 1, "IMMUTABLE", "ACCOUNT_IDENTITY_CHANGED")


def _navigation_buttons(root, code: str):
    from verify_shell_common import navigation

    return navigation(root, EXPECTED_NAVIGATION[code])


def _visit_navigation(root, code: str) -> None:
    from verify_shell_common import SELECTED_STYLE, open_navigation, reveal

    buttons = _navigation_buttons(root, code)
    for label, button in buttons.items():
        open_navigation(root, button)
        reveal(root, button)
        button.invoke()
        root.update()
        selected = tuple(
            page for page, candidate in buttons.items()
            if str(candidate.cget("style")) == SELECTED_STYLE
        )
        _check(selected == (label,), "NAVIGATION", "PAGE_SELECTION_MISMATCH")


def _open_settings(root, code: str):
    from verify_shell_common import button, check_update_settings, open_navigation, reveal

    before = _top_levels(root)
    home = _navigation_buttons(root, code)[EXPECTED_NAVIGATION[code][0]]
    open_navigation(root, home)
    settings = button(home.master, SETTINGS_LABELS[code], direct=True)
    reveal(root, settings)
    settings.invoke()
    root.update()
    dialog = _new_top_level(root, before, "SETTINGS", "SETTINGS_DIALOG_NOT_OPENED")
    check_update_settings(dialog, code)
    return dialog


def _check_display_language_label(dialog, code: str) -> None:
    expected = DISPLAY_LANGUAGE_LABELS[code]
    matches = [
        widget for widget in _widgets(dialog)
        if widget.winfo_class() == "TLabel"
        and str(widget.cget("text")).rstrip(":：") == expected
    ]
    _check(len(matches) == 1, "SETTINGS", "DISPLAY_LANGUAGE_LABEL_MISMATCH")


def _storage_checks(dialog, code: str):
    choices = [
        widget for widget in _widgets(dialog)
        if widget.winfo_class() == "TCheckbutton"
        and str(widget.cget("text")) == STORAGE_LABELS[code]
    ]
    _check(len(choices) == 1, "CONSENT", "STORAGE_CHOICE_COUNT_MISMATCH")
    _check(str(choices[0].cget("text")) == STORAGE_LABELS[code],
           "CONSENT", "STORAGE_CHOICE_TEXT_MISMATCH")
    return choices


def _storage_checks_are_unselected(dialog, code: str) -> None:
    choices = _storage_checks(dialog, code)
    for widget in choices:
        _variable_is_false(dialog, widget, "CONSENT", "STORAGE_CHOICE_SELECTED")


def _turn_off_synthetic_storage_consent(dialog, code: str) -> None:
    choices = _storage_checks(dialog, code)
    widget = choices[0]
    variable = str(widget.cget("variable"))
    _check(bool(variable), "CONSENT", "STORAGE_CHOICE_VARIABLE_MISSING")
    try:
        selected = dialog.getvar(variable)
    except Exception:
        raise _CheckFailure("CONSENT", "STORAGE_CHOICE_READ_FAILED", sys._getframe(0).f_lineno)
    _check(selected in (1, "1", True), "CONSENT", "SYNTHETIC_STORAGE_CONSENT_NOT_LOADED")
    widget.invoke()
    dialog.update_idletasks()
    _variable_is_false(dialog, widget, "CONSENT", "STORAGE_CHOICE_COULD_NOT_BE_CLEARED")


def _check_regional_heading(dialog, code: str, state) -> None:
    if code == "en-GB":
        expected = "Settings · About, licence and privacy"
        other = "Settings · About, license and privacy"
    elif code == "en-US":
        expected = "Settings · About, license and privacy"
        other = "Settings · About, licence and privacy"
    else:
        return

    visible_text = tuple(
        str(widget.cget("text")) for widget in _widgets(dialog)
        if widget.winfo_class() == "TLabel" and widget.winfo_ismapped() == 1
    )
    title = str(dialog.title())
    _check(expected in visible_text or expected.replace("·", "—") in title,
           "REGIONAL", "ENGLISH_VARIANT_NOT_VISIBLE")
    _check(other not in visible_text and other.replace("·", "—") not in title,
           "REGIONAL", "WRONG_ENGLISH_VARIANT_VISIBLE")
    state[code + "_settings_heading"] = expected


def _notice_text_signature(root):
    signature = []
    for widget in _widgets(root):
        if widget.winfo_name() == "display_language":
            continue
        widget_class = widget.winfo_class()
        if widget_class in ("TLabel", "TButton", "TCheckbutton", "TLabelframe"):
            value = str(widget.cget("text"))
            if value:
                signature.append(value)
        elif widget_class == "Text":
            value = str(widget.get("1.0", "end-1c"))
            if value:
                signature.append(value)
    return tuple(signature)


def _notice_widget_visible(widget) -> bool:
    """Require positive area within the notice's mapped viewport and ancestors."""
    left, top = widget.winfo_rootx(), widget.winfo_rooty()
    right = left + widget.winfo_width()
    bottom = top + widget.winfo_height()
    ancestor = widget
    while ancestor is not None:
        if not ancestor.winfo_viewable():
            return False
        x, y = ancestor.winfo_rootx(), ancestor.winfo_rooty()
        left, top = max(left, x), max(top, y)
        right = min(right, x + ancestor.winfo_width())
        bottom = min(bottom, y + ancestor.winfo_height())
        ancestor = ancestor.master
    return left < right and top < bottom


def _check_notice_overview(root, code: str) -> None:
    heading, summary_start, show_details, hide_details = NOTICE_OVERVIEW[code]
    labels = [widget for widget in _widgets(root)
              if widget.winfo_class() == "TLabel" and _notice_widget_visible(widget)]
    _check(any(str(widget.cget("text")) == heading for widget in labels),
           "NOTICE", "NOTICE_SUMMARY_HEADING_NOT_VISIBLE")
    _check(any(str(widget.cget("text")).startswith(summary_start) for widget in labels),
           "NOTICE", "NOTICE_SUMMARY_BODY_NOT_VISIBLE")
    readers = [widget for widget in _widgets(root) if widget.winfo_class() == "Text"]
    _check(len(readers) == 1, "NOTICE", "NOTICE_FULL_TEXT_NOT_UNIQUE")
    reader = readers[0]
    _check(not reader.winfo_viewable(), "NOTICE", "NOTICE_FULL_TEXT_NOT_FOLDED")
    toggle = _one_button(root, show_details, "NOTICE", "NOTICE_EXPAND_BUTTON_NOT_UNIQUE")
    _check(_notice_widget_visible(toggle), "NOTICE", "NOTICE_EXPAND_BUTTON_NOT_VISIBLE")

    toggle.invoke()
    root.update()
    _check(_notice_widget_visible(reader), "NOTICE", "NOTICE_FULL_TEXT_NOT_VISIBLE")
    _check(str(reader.cget("state")) == "disabled" and bool(reader.get("1.0", "end-1c").strip()),
           "NOTICE", "NOTICE_FULL_TEXT_EMPTY_OR_EDITABLE")
    _check(str(toggle.cget("text")) == hide_details, "NOTICE", "NOTICE_COLLAPSE_LABEL_MISMATCH")

    toggle.invoke()
    root.update()
    _check(not reader.winfo_viewable(), "NOTICE", "NOTICE_FULL_TEXT_NOT_REFOLDED")
    _check(str(toggle.cget("text")) == show_details, "NOTICE", "NOTICE_EXPAND_LABEL_NOT_RESTORED")
    _check(any(str(widget.cget("text")) == heading and _notice_widget_visible(widget)
               for widget in labels),
           "NOTICE", "NOTICE_SUMMARY_HIDDEN_AFTER_COLLAPSE")


def _check_notice_controls(root, code: str):
    continue_button = _one_button(
        root, CONTINUE_LABELS[code], "NOTICE", "CONTINUE_BUTTON_NOT_UNIQUE",
    )
    _check(str(continue_button.cget("state")) == "disabled",
           "NOTICE", "CONTINUE_NOT_DISABLED")
    cancel_button = _one_button(root, CANCEL_LABELS[code], "NOTICE", "CANCEL_BUTTON_NOT_UNIQUE")
    _check(str(cancel_button.cget("state")) != "disabled", "NOTICE", "CANCEL_NOT_AVAILABLE")

    consent_choices = [widget for widget in _widgets(root)
                       if widget.winfo_class() == "TCheckbutton"]
    _check(len(consent_choices) == 2, "NOTICE", "CONSENT_CHOICE_COUNT_MISMATCH")
    choice_texts = tuple(str(widget.cget("text")) for widget in consent_choices)
    _check(set(choice_texts) == {REMEMBER_LABELS[code], AGREEMENT_LABELS[code]},
           "NOTICE", "NOTICE_CONSENT_TEXT_MISMATCH")
    for widget in consent_choices:
        _variable_is_false(root, widget, "NOTICE", "CONSENT_SELECTED")
    choices_by_text = dict(zip(choice_texts, consent_choices, strict=True))
    return continue_button, choices_by_text[REMEMBER_LABELS[code]], choices_by_text[AGREEMENT_LABELS[code]]


def _check_notice_remember_only(root, continue_button, remember, agreement, *, reset: bool) -> None:
    _check(remember.instate(("!disabled",)), "NOTICE", "NOTICE_REMEMBER_DISABLED")
    remember.invoke()
    root.update()
    _check(remember.instate(("selected",)), "NOTICE", "NOTICE_REMEMBER_NOT_SELECTED")
    _variable_is_false(root, agreement, "NOTICE", "NOTICE_REMEMBER_GRANTS_AGREEMENT")
    _check(continue_button.instate(("disabled",)), "NOTICE", "NOTICE_REMEMBER_ENABLES_CONTINUE")
    continue_button.invoke()
    root.update()
    _check(bool(root.winfo_exists()), "NOTICE", "NOTICE_REMEMBER_ALONE_CLOSED_NOTICE")
    if reset:
        remember.invoke()
        root.update()
        _variable_is_false(root, remember, "NOTICE", "NOTICE_REMEMBER_NOT_RESET")


def _close_settings(dialog, root, code: str) -> None:
    _one_button(dialog, CLOSE_LABELS[code], "SETTINGS", "CLOSE_BUTTON_NOT_UNIQUE").invoke()
    root.update()


def _open_ai_configuration(root, language, code: str):
    from verify_shell_common import SELECTED_STYLE

    before = _top_levels(root)
    ai_label = EXPECTED_NAVIGATION[code][4]
    navigation = _navigation_buttons(root, code)[ai_label]
    _check(str(navigation.cget("style")) == SELECTED_STYLE,
           "MODEL", "AI_PAGE_NOT_SELECTED")
    title_labels = [
        widget for widget in _widgets(root)
        if widget.winfo_class() == "TLabel"
        and str(widget.cget("text")) == ai_label
        # OpenAI-Codex_SourceCode05: this page registers its existing heading.
        and str(widget.cget("style")) == "ContentHeading.Title.TLabel"
    ]
    _check(len(title_labels) == 1, "MODEL", "AI_PAGE_TITLE_NOT_UNIQUE")
    ai_page = title_labels[0].master.master.master
    configure_label = AI_CONFIGURATION_LABELS[code]
    matches = _buttons(ai_page, configure_label, mapped=True)
    _check(len(matches) == 1, "MODEL", "AI_CONFIGURATION_BUTTON_NOT_UNIQUE")
    matches[0].invoke()
    root.update()
    return _new_top_level(root, before, "MODEL", "AI_CONFIGURATION_DIALOG_NOT_OPENED")


# OpenAI-Codex_SourceCode03: retain provider defaults as an isolated, offline contract.
def _check_ai_coming_soon_language(root, language, ai_assist, code, state):
    from verify_shell_common import check_ai_coming_soon, open_navigation, reveal

    ai_button = _navigation_buttons(root, code)[EXPECTED_NAVIGATION[code][4]]
    open_navigation(root, ai_button)
    reveal(root, ai_button)
    ai_button.invoke()
    root.update()
    check_ai_coming_soon(root, code)
    _check(language.current() == code, "SETTINGS", "AI_LANGUAGE_CHANGED")

    providers = ai_assist.PROVIDER_LABELS
    _check(set(providers) == {
        "deepseek", "anthropic", "openai", "openrouter", "moonshot",
        "ollama_cloud", "ollama_local", "custom",
    } and len(set(providers.values())) == len(providers), "IMMUTABLE", "PROVIDER_VALUES_CHANGED")
    snapshot = []
    for provider, label in providers.items():
        mode, endpoint = ai_assist.provider_defaults(provider)
        model = ai_assist.default_model_selection(provider)
        shown = ai_assist.model_selection_display(provider, model)
        _check(bool(label) and mode in ("local", "cloud") and bool(endpoint)
               and ai_assist.model_selection_value(provider, shown) == model,
               "IMMUTABLE", "PROVIDER_DEFAULT_CHANGED")
        snapshot.append((provider, label, mode, endpoint, model, shown))
    snapshot = tuple(snapshot)
    if state.get("provider_default_snapshot") is None:
        state["provider_default_snapshot"] = snapshot
    else:
        _check(state["provider_default_snapshot"] == snapshot, "IMMUTABLE", "MODEL_OR_PROVIDER_CHANGED_BY_LANGUAGE")


def _read_model_values(root, language, ai_assist, code: str, state) -> None:
    from verify_shell_common import open_navigation, reveal

    ai_label = EXPECTED_NAVIGATION[code][4]
    ai_button = _navigation_buttons(root, code)[ai_label]
    open_navigation(root, ai_button)
    reveal(root, ai_button)
    ai_button.invoke()
    root.update()
    dialog = _open_ai_configuration(root, language, code)
    provider_values = tuple(ai_assist.PROVIDER_LABELS.values())
    combos = [widget for widget in _widgets(dialog) if widget.winfo_class() == "TCombobox"]
    provider_boxes = [widget for widget in combos
                      if tuple(widget.cget("values")) == provider_values]
    _check(len(provider_boxes) == 1, "IMMUTABLE", "PROVIDER_VALUES_CHANGED")
    provider_box = provider_boxes[0]
    provider_label = str(provider_box.get())
    provider_ids = {label: key for key, label in ai_assist.PROVIDER_LABELS.items()}
    _check(provider_label in provider_ids, "IMMUTABLE", "PROVIDER_NAME_CHANGED")
    provider_id = provider_ids[provider_label]

    model_boxes = [widget for widget in combos
                   if str(widget.cget("state")) == "normal"
                   and tuple(widget.cget("values")) != provider_values]
    _check(len(model_boxes) == 1, "IMMUTABLE", "MODEL_FIELD_NOT_UNIQUE")
    model_value = str(model_boxes[0].get())
    expected_model = ai_assist.model_selection_display(
        provider_id, ai_assist.default_model_selection(provider_id),
    )
    _check(model_value == expected_model, "IMMUTABLE", "MODEL_VALUE_TRANSLATED")

    endpoint_entries = [
        widget for widget in _widgets(dialog)
        if widget.winfo_class() == "TEntry"
        and str(widget.cget("state")) == "normal"
        and str(widget.cget("width")) == "52"
        and not str(widget.cget("show"))
    ]
    _check(len(endpoint_entries) == 1, "IMMUTABLE", "ENDPOINT_FIELD_NOT_UNIQUE")
    endpoint_value = str(endpoint_entries[0].get())
    expected_endpoint = ai_assist.provider_defaults(provider_id)[1]
    _check(endpoint_value == expected_endpoint, "IMMUTABLE", "ENDPOINT_VALUE_TRANSLATED")

    actual_pair = (provider_label, model_value, endpoint_value)
    if state.get("model_values") is None:
        state["model_values"] = actual_pair
    else:
        _check(state["model_values"] == actual_pair,
               "IMMUTABLE", "MODEL_OR_PROVIDER_CHANGED_BY_LANGUAGE")
    _invoke_window_close(dialog, "MODEL", "MODEL_DIALOG_CLOSE_PROTOCOL_MISSING")
    root.update()


def _monitor_data_entry(root, language, code: str, state) -> None:
    from verify_shell_common import open_navigation, reveal

    monitor_label = EXPECTED_NAVIGATION[code][1]
    monitor_button = _navigation_buttons(root, code)[monitor_label]
    open_navigation(root, monitor_button)
    reveal(root, monitor_button)
    monitor_button.invoke()
    root.update()
    record_label = RECORD_EXAMPLE_LABELS[code]
    record_button = _one_button(root, record_label, "DATA", "RECORD_BUTTON_NOT_UNIQUE")
    _check(str(record_button.cget("state")) == "disabled",
           "CONSENT", "VISUAL_RECORD_ENABLED_WITHOUT_CONSENT")
    preview_click_labels = {
        "en-GB": "Record next preview click",
        "en-US": "Record next preview click",
        "zh-HK": "記錄下次預覽點擊",
        "zh-TW": "紀錄下次預覽點擊",
        "zh-CN": "记录下次预览点击",
    }
    expected_preview_click_hints = {
        "en-GB": "Click once inside the teaching box. Left −100%, center 0%, right +100%. Only strength is saved.",
        "en-US": "Click once inside the teaching box. Left −100%, center 0%, right +100%. Only strength is saved.",
        "zh-HK": "請在教學方框內點擊一次。左側 −100%、中央 0%、右側 +100%。只會儲存力度。",
        "zh-TW": "請在教學方框內點擊一次。左側 −100%、中央 0%、右側 +100%。只會儲存力度。",
        "zh-CN": "请在教学框内点击一次。左侧 −100%、中央 0%、右侧 +100%。只保存力度。",
    }
    preview_click_buttons = [
        widget for widget in _widgets(root)
        if widget.winfo_class() == "TButton"
        and widget.winfo_ismapped() == 1
        and _displayed_widget_text(root, widget) == preview_click_labels[code]
    ]
    _check(len(preview_click_buttons) == 1,
           "MONITOR", "PREVIEW_CLICK_BUTTON_NOT_UNIQUE")
    preview_click_button = preview_click_buttons[0]
    _check(str(preview_click_button.cget("state")) == "disabled",
           "CONSENT", "PREVIEW_CLICK_BUTTON_ENABLED_WITHOUT_CONSENT")
    preview_click_hint_matches = [
        widget for widget in _widgets(root)
        if widget.winfo_class() == "TLabel"
        and widget.winfo_ismapped() == 1
        and _displayed_widget_text(root, widget) == expected_preview_click_hints[code]
    ]
    _check(len(preview_click_hint_matches) == 1,
           "MONITOR", "PREVIEW_CLICK_HINT_NOT_UNIQUE")
    candidates = [
        widget for widget in _widgets(root)
        if widget.winfo_class() == "TEntry"
        and widget.winfo_ismapped() == 1
        and str(widget.cget("state")) == "normal"
        and str(widget.cget("width")) == "16"
        and not str(widget.cget("show"))
    ]
    _check(len(candidates) == 1, "DATA", "MONITOR_DATA_FIELD_NOT_UNIQUE")
    entry = candidates[0]
    if state.get("data_sentinel_set") is not True:
        _check(str(entry.get()) == "", "DATA", "DATA_FIXTURE_NOT_EMPTY")
        entry.insert(0, SCREEN_DATA_SENTINEL)
        state["data_sentinel_set"] = True
    _check(str(entry.get()) == SCREEN_DATA_SENTINEL,
           "DATA", "USER_DATA_CHANGED_BY_LANGUAGE")
    _verify_digit_strip_panel(root, code, entry)


# OpenAI-Codex_SourceCode04
# OpenAI-Codex_SourceCode02
def _verify_isolated_synthetic_digit_strip_controls(root) -> None:
    """Exercise real Tk digit controls with borrowed in-memory frames only."""
    from PIL import Image, ImageDraw
    from tkinter import ttk
    from shadowplayer_worker.app.digit_strip_ui import DigitFrame, DigitStripPanel

    stage = "DIGIT_STRIP"
    glyph = (
        "01110",
        "11011",
        "11011",
        "11011",
        "11011",
        "11011",
        "01110",
    )
    images = []
    current = {"frame": None}
    selection_requests = []
    parent = None
    panel = None

    def make_frame(frame_id: int, captured_at_ms: int):
        image = Image.new("RGB", (24, 32), (238, 238, 238))
        draw = ImageDraw.Draw(image)
        scale = 4
        for row_index, row in enumerate(glyph):
            for column_index, pixel in enumerate(row):
                if pixel == "1":
                    left = 2 + column_index * scale
                    top = 2 + row_index * scale
                    draw.rectangle(
                        (left, top, left + scale - 1, top + scale - 1),
                        fill=(20, 20, 20),
                    )
        images.append(image)
        return DigitFrame(
            ("hosted-synthetic-digit-strip",), frame_id, captured_at_ms, image, (),
        )

    def request_region_selection() -> bool:
        selection_requests.append(True)
        return False

    def set_entry(entry, value: str) -> None:
        entry.delete(0, "end")
        entry.insert(0, value)

    try:
        parent = ttk.Frame(root)
        parent.place(relx=0.0, rely=0.0, relwidth=1.0, relheight=1.0)
        current["frame"] = make_frame(1, 100)
        panel = DigitStripPanel(
            parent,
            context_provider=lambda: current["frame"],
            begin_selection=request_region_selection,
        )
        root.update_idletasks()
        _check(panel.toggle_button.winfo_exists() == 1,
               stage, "SYNTHETIC_PANEL_NOT_CREATED")
        panel.toggle_button.invoke()
        root.update_idletasks()
        _check(panel.body.winfo_ismapped() == 1,
               stage, "SYNTHETIC_PANEL_DID_NOT_EXPAND")

        panel.count_choice.current(0)
        panel.count_choice.event_generate("<<ComboboxSelected>>", when="now")
        panel.direction_choice.current(0)
        panel.direction_choice.event_generate("<<ComboboxSelected>>", when="now")
        root.update_idletasks()
        for entry, value in zip(panel.coordinate_entries, ("0", "0", "24", "32")):
            set_entry(entry, value)
        panel.apply_region_button.invoke()
        _check(panel._coordinates_match_region() is True,
               stage, "SYNTHETIC_REGION_NOT_APPLIED")
        _check(str(panel.sample_button.cget("state")) == "normal",
               stage, "SYNTHETIC_SAMPLE_BUTTON_NOT_ENABLED")
        _check(str(panel.read_button.cget("state")) == "disabled",
               stage, "SYNTHETIC_READ_ENABLED_WITHOUT_SAMPLES")
        _check(str(panel.undo_button.cget("state")) == "disabled",
               stage, "SYNTHETIC_UNDO_ENABLED_WITHOUT_SAMPLES")

        panel.digits_entry.insert(0, "0")
        panel.sample_button.invoke()
        _check(panel._sample_frame_ids == (1,),
               stage, "FIRST_SYNTHETIC_SAMPLE_NOT_RECORDED")
        _check(str(panel.read_button.cget("state")) == "disabled",
               stage, "SYNTHETIC_READ_ENABLED_AFTER_ONE_FRAME")

        current["frame"] = make_frame(2, 200)
        panel.frame_changed()
        panel.digits_entry.insert(0, "0")
        panel.sample_button.invoke()
        _check(panel._sample_frame_ids == (1, 2),
               stage, "SECOND_SYNTHETIC_FRAME_NOT_RECORDED")
        _check(str(panel.read_button.cget("state")) == "normal",
               stage, "SYNTHETIC_READ_NOT_ENABLED_AFTER_TWO_FRAMES")

        current["frame"] = make_frame(3, 300)
        panel.frame_changed()
        panel.read_button.invoke()
        result = panel._result_text_var.get()
        latest_reading = panel._latest_reading
        _check(type(result) is str and bool(result),
               stage, "THIRD_SYNTHETIC_RESULT_NOT_VISIBLE")
        _check(type(getattr(latest_reading, "value", None)) is str
               and latest_reading.value == "0",
               stage, "THIRD_SYNTHETIC_FRAME_NOT_READ")

        set_entry(panel.coordinate_entries[0], "1")
        _check(panel._result_text_var.get() == "",
               stage, "DIRTY_COORDINATE_DID_NOT_CLEAR_READING")
        _check(str(panel.undo_button.cget("state")) == "disabled",
               stage, "UNDO_ENABLED_FOR_DIRTY_COORDINATES")

        set_entry(panel.coordinate_entries[0], "0")
        _check(panel._coordinates_match_region() is True,
               stage, "ORIGINAL_COORDINATES_NOT_RESTORED")
        _check(str(panel.undo_button.cget("state")) == "normal",
               stage, "UNDO_NOT_REENABLED_FOR_APPLIED_REGION")
        panel.undo_button.invoke()
        _check(panel._sample_frame_ids == (1,),
               stage, "UNDO_DID_NOT_REMOVE_ONLY_NEWEST_SAMPLE")
        _check(str(panel.read_button.cget("state")) == "disabled",
               stage, "READ_ENABLED_WITH_ONE_SAMPLE_REMAINING")
        _check(panel._result_text_var.get() == "",
               stage, "READING_REAPPEARED_AFTER_UNDO")
        _check(not selection_requests,
               stage, "SYNTHETIC_TEST_REQUESTED_SCREEN_SELECTION")
    finally:
        current["frame"] = None
        try:
            if panel is not None:
                panel.clear()
        finally:
            if parent is not None and parent.winfo_exists() == 1:
                parent.destroy()
            for image in images:
                image.close()

def _drive_notice(root, language, state) -> None:
    root.update_idletasks()
    _check(language.current() == "en-US", "NOTICE", "UNEXPECTED_INITIAL_LANGUAGE")
    combo = _display_language_combo(root, "NOTICE")
    signatures = {}
    for code, _native_name in EXPECTED_LANGUAGES:
        _set_language_combo(root, combo, language, code, "NOTICE")
        _check(language.current() == code, "NOTICE", "STARTUP_LANGUAGE_NOT_APPLIED")
        continue_button, remember, agreement = _check_notice_controls(root, code)
        signatures[code] = _notice_text_signature(root)
        _check(bool(signatures[code]), "NOTICE", "NOTICE_TEXT_NOT_VISIBLE")
        _check_notice_overview(root, code)
        _check_notice_remember_only(
            root, continue_button, remember, agreement, reset=code != EXPECTED_LANGUAGES[-1][0],
        )

    for code in ("zh-HK", "zh-TW", "zh-CN"):
        _check(signatures[code] != signatures["en-US"],
               "NOTICE", "LOCALIZED_NOTICE_TEXT_NOT_VISIBLE")
    _check(signatures["zh-HK"] != signatures["zh-TW"],
           "NOTICE", "REGIONAL_TRADITIONAL_NOTICE_TEXT_NOT_VISIBLE")
    _invoke_window_close(root, "NOTICE", "NOTICE_CLOSE_PROTOCOL_MISSING")
    state["notice_completed"] = True


def _drive_main_shell(root, tk, ttk, language, display_choices, ai_assist,
                      profile: Path, state) -> None:
    _verify_isolated_synthetic_digit_strip_controls(root)
    root.update_idletasks()
    _check(language.current() == SYNTHETIC_SAVED_LANGUAGE,
           "STARTUP", "CONSENTED_SAVED_LANGUAGE_NOT_LOADED")
    _assert_identity(root, SYNTHETIC_SAVED_LANGUAGE)
    workspace_combo, workspace_source_var = _workspace_choice_fixture(
        root, tk, ttk, display_choices, language.current(),
    )
    state["workspace_choice_fixture"] = (workspace_combo, workspace_source_var)
    _select_workspace_choice(root, workspace_combo, workspace_source_var, "All open roots")
    _assert_workspace_choice(
        workspace_combo, workspace_source_var, language.current(), "All open roots",
    )

    for code, _native_name in EXPECTED_LANGUAGES:
        if workspace_source_var.get() != "All open roots":
            _select_workspace_choice(root, workspace_combo, workspace_source_var, "All open roots")
        _assert_workspace_choice(
            workspace_combo, workspace_source_var, language.current(), "All open roots",
        )
        dialog = _open_settings(root, language.current())
        _check_display_language_label(dialog, language.current())
        if state.get("storage_opt_out_done") is not True:
            _turn_off_synthetic_storage_consent(dialog, language.current())
            state["storage_opt_out_done"] = True
        else:
            _storage_checks_are_unselected(dialog, language.current())
        selector = _display_language_combo(dialog, "SETTINGS")
        prior_code = language.current()
        _set_language_combo(root, selector, language, code, "SETTINGS")
        _check(language.current() == prior_code, "SETTINGS", "LANGUAGE_APPLIED_BEFORE_SAVE")
        _storage_checks_are_unselected(dialog, prior_code)
        save_button = _one_button(dialog, SAVE_LABELS[language.current()],
                                  "SETTINGS", "SAVE_BUTTON_NOT_UNIQUE")
        save_button.invoke()
        root.update()
        _check(language.current() == code, "SETTINGS", "SAVE_DID_NOT_APPLY_LANGUAGE")
        _assert_workspace_choice(workspace_combo, workspace_source_var, code, "All open roots")
        _select_workspace_choice(root, workspace_combo, workspace_source_var, "Current root")
        _assert_workspace_choice(workspace_combo, workspace_source_var, code, "Current root")
        _assert_language_not_persisted(profile)
        _assert_identity(root, code)

        heading_dialog = _open_settings(root, code)
        _check_display_language_label(heading_dialog, code)
        _storage_checks_are_unselected(heading_dialog, code)
        _check_regional_heading(heading_dialog, code, state)
        _close_settings(heading_dialog, root, code)
        _check(language.current() == code, "SETTINGS", "CLOSE_CHANGED_LANGUAGE")

        _visit_navigation(root, code)
        _assert_identity(root, code)
        _check_ai_coming_soon_language(root, language, ai_assist, code, state)
        _monitor_data_entry(root, language, code, state)

    if "en-GB_settings_heading" in state and "en-US_settings_heading" in state:
        _check(state["en-GB_settings_heading"] != state["en-US_settings_heading"],
               "REGIONAL", "ENGLISH_VARIANTS_NOT_DISTINCT")
    else:
        raise _CheckFailure("REGIONAL", "ENGLISH_VARIANT_NOT_CHECKED", sys._getframe(0).f_lineno)

    preferences_before_close = (profile / "app-preferences.json").read_bytes()
    save_calls_before_close = state["preference_access"]["main"]["save"]
    cancel_dialog = _open_settings(root, language.current())
    prior_code = language.current()
    selector = _display_language_combo(cancel_dialog, "SETTINGS")
    _set_language_combo(root, selector, language, "en-US", "SETTINGS")
    _check(language.current() == prior_code, "SETTINGS", "CLOSE_CANDIDATE_APPLIED_EARLY")
    _storage_checks_are_unselected(cancel_dialog, language.current())
    _close_settings(cancel_dialog, root, prior_code)
    _check(language.current() == prior_code, "SETTINGS", "CLOSE_DID_NOT_CANCEL_LANGUAGE")
    _check(state["preference_access"]["main"]["save"] == save_calls_before_close,
           "SETTINGS", "CLOSE_CANCELLED_BUT_SAVED")
    _check((profile / "app-preferences.json").read_bytes() == preferences_before_close,
           "SETTINGS", "CLOSE_CHANGED_SAVED_PREFERENCES")
    _assert_workspace_choice(workspace_combo, workspace_source_var, prior_code, "Current root")
    _assert_language_not_persisted(profile)

    state["main_completed"] = True
    root.destroy()


def _deny_external(state, category: str, result=None):
    def denied(*_args, **_kwargs):
        state["blocked_calls"].append(category)
        if result is not None:
            return result
        raise RuntimeError("Hosted language UI validation denies external actions")

    return denied


def _blocked_call_failure_code(categories) -> str:
    sources = set()
    for category in categories:
        if not isinstance(category, str):
            sources.add("OTHER_EXTERNAL_ACTION")
        elif category.startswith("input_device:"):
            sources.add("INPUT_DEVICE_ACCESS")
        elif category.startswith("window_api:"):
            sources.add("WINDOW_API_ACCESS")
        elif category == "window_action":
            sources.add("WINDOW_ACTION")
        elif category == "provider_transport":
            sources.add("PROVIDER_TRANSPORT")
        elif category == "dialog":
            sources.add("MESSAGE_DIALOG")
        elif category == "file_dialog":
            sources.add("FILE_DIALOG")
        elif category == "text_dialog":
            sources.add("TEXT_DIALOG")
        elif category == "browser":
            sources.add("BROWSER_ACCESS")
        elif category in ("network_connect", "network_connect_ex", "network_urlopen"):
            sources.add("NETWORK_ACCESS")
        elif category == "subprocess":
            sources.add("SUBPROCESS")
        elif category == "startfile":
            sources.add("EXTERNAL_OPEN")
        else:
            sources.add("OTHER_EXTERNAL_ACTION")
    order = (
        "BROWSER_ACCESS", "FILE_DIALOG", "INPUT_DEVICE_ACCESS", "MESSAGE_DIALOG",
        "NETWORK_ACCESS", "OTHER_EXTERNAL_ACTION", "PROVIDER_TRANSPORT", "SUBPROCESS",
        "TEXT_DIALOG", "WINDOW_ACTION", "WINDOW_API_ACCESS", "EXTERNAL_OPEN",
    )
    ordered = tuple(source for source in order if source in sources)
    if not ordered:
        return "BLOCKED_EXTERNAL_ACTION_ATTEMPT"
    if len(ordered) == 1:
        return "BLOCKED_" + ordered[0]
    return "BLOCKED_MULTIPLE_" + "_AND_".join(ordered)


def _run() -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        profile = _validate_host()
    except _CheckFailure as error:
        return _emit_failure(error.stage, error.code, error.line)
    except BaseException as error:
        return _emit_failure("HOST", "HOST_VALIDATION_EXCEPTION",
                             _last_traceback_line(error.__traceback__))

    source_root = Path(__file__).resolve().parents[3]
    source_python = source_root / "src" / "python"
    try:
        _check(source_python.is_dir(), "IMPORT", "SOURCE_PYTHON_MISSING")
    except _CheckFailure as error:
        return _emit_failure(error.stage, error.code, error.line)
    sys.path.insert(0, str(source_python))

    try:
        import tkinter as tk
        import tkinter.filedialog as filedialog
        import tkinter.messagebox as messagebox
        import tkinter.simpledialog as simpledialog
        from tkinter import ttk
        import webbrowser
        from unittest.mock import patch

        def deny_import_network(*_args, **_kwargs):
            raise RuntimeError("Hosted language UI validation denies network access")

        with ExitStack() as import_guard:
            import_guard.enter_context(patch.object(socket.socket, "connect",
                                                    new=deny_import_network))
            import_guard.enter_context(patch.object(socket.socket, "connect_ex",
                                                    new=deny_import_network))
            import_guard.enter_context(patch.object(socket, "create_connection",
                                                    new=deny_import_network))
            import_guard.enter_context(patch.object(urllib.request, "urlopen",
                                                    new=deny_import_network))
            import_guard.enter_context(patch.object(subprocess, "Popen",
                                                    new=deny_import_network))
            import_guard.enter_context(patch.object(webbrowser, "open",
                                                    new=deny_import_network))

            from shadowplayer_worker.app import display_language as language
            from shadowplayer_worker.app import scope_preview
            from shadowplayer_worker.app import privacy_notice_ui
            from shadowplayer_worker.app import display_choices
            from shadowplayer_worker.providers import ai_assist
            from shadowplayer_worker.providers import ollama_local
            from shadowplayer_worker.privacy import privacy_notice
            from shadowplayer_worker.devices import input_devices, window_action_win32
    except BaseException as error:
        return _emit_failure("IMPORT", "APP_IMPORT_FAILED",
                             _last_traceback_line(error.__traceback__))

    try:
        expected_names = dict(EXPECTED_LANGUAGES)
        _check(isinstance(language.LANGUAGE_NAMES, dict), "IMPORT", "LANGUAGE_NAMES_NOT_A_DICT")
        _check(language.LANGUAGE_NAMES == expected_names, "IMPORT", "LANGUAGE_NAMES_MISMATCH")
    except _CheckFailure as error:
        return _emit_failure(error.stage, error.code, error.line)

    state = {
        "phase": "notice",
        "notice_current": False,
        "notice_completed": False,
        "notice_destroyed": False,
        "notice_failure": None,
        "notice_result": None,
        "main_completed": False,
        "main_destroyed": False,
        "main_failure": None,
        "notice_write_calls": 0,
        "blocked_calls": [],
        "model_values": None,
        "provider_default_snapshot": None,  # OpenAI-Codex_SourceCode03
        "data_sentinel_set": False,
        "preference_access": {
            "notice": {"path": 0, "saved_language": 0, "read": 0, "load": 0, "save": 0},
            "main": {"path": 0, "saved_language": 0, "read": 0, "load": 0, "save": 0},
        },
    }
    notice_path = profile / "notice-acceptance.json"
    preferences_path = profile / "app-preferences.json"
    synthetic_preferences = {
        "schema": "shadowplayer-app-preferences/1",
        "storage_consent": True,
        "sidebar_mode": "quick_links",
        "recent_projects": [],
        "display_language": SYNTHETIC_SAVED_LANGUAGE,
    }
    synthetic_preferences_bytes = json.dumps(
        synthetic_preferences, ensure_ascii=False, allow_nan=False, indent=2,
    ).encode("utf-8")
    preferences_path.write_bytes(synthetic_preferences_bytes)

    real_load_saved_language = scope_preview.load_saved_display_language
    real_read_preferences = scope_preview._read_consented_app_preferences
    real_load_preferences = scope_preview.load_app_preferences
    real_save_preferences = scope_preview.save_app_preferences

    def tracked_preferences_path(*_args, **_kwargs):
        state["preference_access"][state["phase"]]["path"] += 1
        return str(preferences_path)

    def tracked_saved_language(path):
        state["preference_access"][state["phase"]]["saved_language"] += 1
        return real_load_saved_language(path)

    def tracked_preference_read(path):
        state["preference_access"][state["phase"]]["read"] += 1
        return real_read_preferences(path)

    def tracked_load_preferences(path):
        state["preference_access"][state["phase"]]["load"] += 1
        return real_load_preferences(path)

    def tracked_save_preferences(*args, **kwargs):
        state["preference_access"][state["phase"]]["save"] += 1
        return real_save_preferences(*args, **kwargs)

    def forbidden_notice_write(*_args, **_kwargs):
        state["notice_write_calls"] += 1
        raise RuntimeError("Hosted language UI validation never records notice consent")

    real_startup_notice = privacy_notice_ui.run_startup_notice

    def observed_startup_notice(tk_module, ttk_module, link_open):
        result = real_startup_notice(tk_module, ttk_module, link_open)
        state["notice_result"] = result
        return result

    class _EmptyWindowApi:
        def targets(self):
            return ()

        def __getattr__(self, name):
            return _deny_external(state, "window_api:" + name)()

    class _BlockedActionAdapter:
        def __init__(self, selected_window_api):
            self._selected_window_api = selected_window_api
            state["action_adapter_constructed"] = True

        def _deny(self, *_args, **_kwargs):
            state["blocked_calls"].append("window_action")
            return False

        _application_is_foreground = _deny
        _target_is_current = _deny
        _target_scope_is_uncovered = _deny
        _request_target_foreground = _deny
        _target_is_foreground = _deny
        _target_is_visible = _deny
        _post_direction = _deny

    class _BlockedInputDeviceSession:
        def __init__(self, *args, **kwargs):
            self.enabled_sources = frozenset()
            self.bindings = {
                source: input_devices.JoystickBinding(source)
                for source in input_devices.JOYSTICK_SOURCES
            }
            self.pointer_bridge = None
            self.pointers = input_devices.PointerAccumulator()
            self.active = False
            self.status = {}
            self.unavailable_sources = frozenset()
            self.last_control_sources = frozenset()
            self.last_control_values = ()
            self.last_pointer_conflict = False
            self.last_control_value = None
            self.last_control_at = 0.0
            self.pointer_revision = 0
            state["input_session_constructed"] = True

        @property
        def keyboard_enabled(self):
            return input_devices.SOURCE_KEYBOARD in self.enabled_sources

        @property
        def selected_sources_are_unavailable(self):
            return False

        @property
        def only_selected_joystick_sources_unavailable(self):
            return False

        def _deny_device_access(self, operation):
            return _deny_external(state, "input_device:" + operation)()

        def configure(self, *args, **kwargs):
            return self._deny_device_access("configure")

        def poll(self, *args, **kwargs):
            return self._deny_device_access("poll")

        def receive_pointer(self, *args, **kwargs):
            return self._deny_device_access("receive_pointer")

        def record_shared_pointer(self, *args, **kwargs):
            return self._deny_device_access("record_shared_pointer")

        def stop(self):
            self.active = False
            self.last_control_sources = frozenset()
            self.last_control_values = ()
            self.last_pointer_conflict = False
            self.last_control_value = None
            self.unavailable_sources = frozenset()
            self.status = {}

        def clear_pointer(self):
            self.pointers.clear()
            self.last_pointer_conflict = False

        def __getattr__(self, name):
            return _deny_external(state, "input_device:" + name)()

    def blocked_provider(*_args, **_kwargs):
        return _deny_external(state, "provider_transport")()

    def blocked_dialog(*_args, **_kwargs):
        state["blocked_calls"].append("dialog")
        return False

    def blocked_file_dialog(*_args, **_kwargs):
        state["blocked_calls"].append("file_dialog")
        return ""

    def blocked_text_dialog(*_args, **_kwargs):
        state["blocked_calls"].append("text_dialog")
        return None

    state["driver"] = None

    def hooked_driver(root):
        driver = state["driver"]
        _check(callable(driver), "CALLBACK", "UI_DRIVER_MISSING")
        _safe_driver(root, tk, state, state["phase"], driver)

    real_mainloop = tk.Tk.mainloop

    def hooked_mainloop(root, n=0):
        phase = state["phase"]
        _watch_destroy(root, state, phase + "_destroyed")

        def report_callback_exception(exc_type, exc_value, tb) -> None:
            if state.get(phase + "_failure") is None:
                state[phase + "_failure"] = _CheckFailure(
                    "CALLBACK", "TK_CALLBACK_EXCEPTION", _last_traceback_line(tb),
                )
            _destroy_safely(root, tk)

        root.report_callback_exception = report_callback_exception
        root.after(50, lambda: hooked_driver(root))

        def timeout() -> None:
            if state.get(phase + "_completed") is not True:
                state[phase + "_failure"] = _CheckFailure(
                    "TIMEOUT", "UI_TIMEOUT", sys._getframe(0).f_lineno,
                )
                _destroy_safely(root, tk)

        root.after(UI_TIMEOUT_MS, timeout)
        return real_mainloop(root, n)

    try:
        with ExitStack() as stack:
            from verify_shell_common import declined_update_checks

            stack.enter_context(declined_update_checks())
            stack.enter_context(patch.object(tk.Tk, "mainloop", new=hooked_mainloop))
            stack.enter_context(patch.object(privacy_notice, "notice_acceptance_path",
                                             new=lambda: notice_path))
            stack.enter_context(patch.object(privacy_notice, "notice_is_current",
                                             new=lambda _path: state["notice_current"]))
            stack.enter_context(patch.object(privacy_notice, "complete_notice_decision",
                                             new=forbidden_notice_write))
            stack.enter_context(patch.object(privacy_notice_ui, "run_startup_notice",
                                             new=observed_startup_notice))
            stack.enter_context(patch.object(scope_preview, "app_preferences_path",
                                             new=tracked_preferences_path))
            stack.enter_context(patch.object(scope_preview, "load_saved_display_language",
                                             new=tracked_saved_language))
            stack.enter_context(patch.object(scope_preview, "_read_consented_app_preferences",
                                             new=tracked_preference_read))
            stack.enter_context(patch.object(scope_preview, "load_app_preferences",
                                             new=tracked_load_preferences))
            stack.enter_context(patch.object(scope_preview, "save_app_preferences",
                                             new=tracked_save_preferences))
            stack.enter_context(patch.object(scope_preview, "Windows", new=_EmptyWindowApi))
            stack.enter_context(patch.object(input_devices, "InputDeviceSession",
                                             new=_BlockedInputDeviceSession))
            stack.enter_context(patch.object(window_action_win32, "Win32WindowActionAdapter",
                                             new=_BlockedActionAdapter))
            stack.enter_context(patch.object(ai_assist, "MultimodalClient",
                                             new=blocked_provider))
            stack.enter_context(patch.object(ai_assist, "OllamaLocalClient",
                                             new=blocked_provider))
            stack.enter_context(patch.object(ollama_local, "OllamaLocalClient",
                                             new=blocked_provider))
            stack.enter_context(patch.object(webbrowser, "open",
                                             new=_deny_external(state, "browser", False)))

            for name in (
                "showinfo", "showwarning", "showerror", "askyesno", "askokcancel",
                "askretrycancel", "askquestion", "askyesnocancel", "askopenfile",
                "asksaveasfile",
            ):
                if hasattr(messagebox, name):
                    stack.enter_context(patch.object(messagebox, name, new=blocked_dialog))
            for name in (
                "askopenfilename", "askopenfilenames", "asksaveasfilename", "askdirectory",
            ):
                if hasattr(filedialog, name):
                    stack.enter_context(patch.object(filedialog, name, new=blocked_file_dialog))
            for name in ("askstring", "askinteger", "askfloat"):
                if hasattr(simpledialog, name):
                    stack.enter_context(patch.object(simpledialog, name, new=blocked_text_dialog))

            stack.enter_context(patch.object(socket.socket, "connect",
                                             new=_deny_external(state, "network_connect")))
            stack.enter_context(patch.object(socket.socket, "connect_ex",
                                             new=_deny_external(state, "network_connect_ex")))
            stack.enter_context(patch.object(urllib.request, "urlopen",
                                             new=_deny_external(state, "network_urlopen")))
            stack.enter_context(patch.object(subprocess, "Popen",
                                             new=_deny_external(state, "subprocess")))
            if hasattr(os, "startfile"):
                stack.enter_context(patch.object(os, "startfile",
                                                 new=_deny_external(state, "startfile")))
            stack.enter_context(patch.dict(os.environ, {
                "APPDATA": str(profile),
                "HOME": str(profile),
                "LOCALAPPDATA": str(profile),
                "USERPROFILE": str(profile),
            }))

            state["driver"] = lambda root: _drive_notice(root, language, state)
            notice_result = scope_preview.main([])
            failure = state.get("notice_failure")
            if failure is not None:
                return _emit_failure(failure.stage, failure.code, failure.line)
            _check(notice_result == 0, "NOTICE", "NOTICE_CANCEL_EXIT_FAILED")
            _check(state["notice_completed"] is True, "NOTICE", "NOTICE_DRIVER_NOT_COMPLETED")
            _check(state["notice_destroyed"] is True, "NOTICE", "NOTICE_DESTROY_NOT_OBSERVED")
            _check(state["notice_result"] == (False, False),
                   "NOTICE", "NOTICE_CANCEL_RESULT_MISMATCH")
            _check(state["notice_write_calls"] == 0, "NOTICE", "NOTICE_WRITE_ATTEMPTED")
            _check(notice_path.exists() is False, "NOTICE", "NOTICE_FILE_WRITTEN")
            _check(all(value == 0 for value in state["preference_access"]["notice"].values()),
                   "NOTICE", "PREFERENCES_TOUCHED_BEFORE_NOTICE_DECISION")
            _check(preferences_path.read_bytes() == synthetic_preferences_bytes,
                   "NOTICE", "PREFERENCES_CHANGED_DURING_NOTICE")
            _check(_profile_files(profile) == (preferences_path,),
                   "NOTICE", "PROFILE_FILES_CREATED_DURING_NOTICE")

            state["phase"] = "main"
            state["notice_current"] = True
            state["driver"] = lambda root: _drive_main_shell(
                root, tk, ttk, language, display_choices, ai_assist, profile, state,
            )
            main_result = scope_preview.main([])
            failure = state.get("main_failure")
            if failure is not None:
                return _emit_failure(failure.stage, failure.code, failure.line)
            _check(main_result is None, "STARTUP", "MAIN_SHELL_EXIT_FAILED")
            _check(state["main_completed"] is True, "STARTUP", "MAIN_DRIVER_NOT_COMPLETED")
            _check(state["main_destroyed"] is True, "STARTUP", "MAIN_DESTROY_NOT_OBSERVED")
            _check(state["preference_access"]["main"]["path"] >= 1,
                   "STARTUP", "PREFERENCES_PATH_NOT_OPENED_AFTER_NOTICE_GATE")
            _check(state["preference_access"]["main"]["saved_language"] >= 1,
                   "STARTUP", "SAVED_LANGUAGE_NOT_READ_AFTER_NOTICE_GATE")
            _check(state["preference_access"]["main"]["load"] >= 1,
                   "STARTUP", "APP_PREFERENCES_NOT_READ_AFTER_NOTICE_GATE")
            _check(state["preference_access"]["main"]["save"] >= len(EXPECTED_LANGUAGES),
                   "SETTINGS", "SETTINGS_SAVE_NOT_EXERCISED")
            _check(state["notice_write_calls"] == 0, "CONSENT", "NOTICE_WRITE_ATTEMPTED")
            _check(state.get("action_adapter_constructed") is True,
                   "SAFETY", "WINDOW_ACTION_TEST_DOUBLE_NOT_USED")
            _assert_language_not_persisted(profile)
            blocked_code = _blocked_call_failure_code(state["blocked_calls"])
            _check(not state["blocked_calls"], "SAFETY", blocked_code)
    except _CheckFailure as error:
        return _emit_failure(error.stage, error.code, error.line)
    except BaseException as error:
        return _emit_failure("RUN", "UNEXPECTED_EXCEPTION",
                             _last_traceback_line(error.__traceback__))

    print("LANGUAGE_UI_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(_run())
# OpenAI-Codex_SourceCode04
# OpenAI-Codex_SourceCode05
