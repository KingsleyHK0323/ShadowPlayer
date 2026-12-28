"""Tk views for the local learning-data workspace. OpenAI-Codex_beta_workspace; OpenAI-Codex."""

from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from itertools import islice
import os
from pathlib import Path, PurePosixPath
import re
from collections import deque
from threading import Event, Thread

# OpenAI-Codex_SourceCode04
# OpenAI-Codex_SourceCode02
_WORKSPACE_LABELS = {
    "Drafts changed during confirmation. Review them and try again.": (
        "Drafts changed during confirmation. Review them and try again.",
        "草稿在確認期間已變更。請覆核草稿後再試。",
        "草稿在確認期間已變更。請檢查草稿後再試。",
        "草稿在确认期间已更改。请检查草稿后重试。",
    ),
    "ZIP inspection cancelled.": (
        "ZIP inspection cancelled.",
        "已取消檢查 ZIP。",
        "已取消檢查 ZIP。",
        "已取消检查 ZIP。",
    ),
    "Another ZIP is being read. Try again when it finishes.": (
        "Another ZIP is being read. Try again when it finishes.",
        "正在讀取另一個 ZIP，請在完成後再試。",
        "正在讀取另一個 ZIP，請在完成後再試。",
        "正在读取另一个 ZIP，请在完成后重试。",
    ),
    "The ZIP could not be checked. The file was not changed.": (
        "The ZIP could not be checked. The file was not changed.",
        "無法檢查 ZIP。檔案未變更。",
        "無法檢查 ZIP。檔案未變更。",
        "无法检查 ZIP。文件未更改。",
    ),
    "The ZIP did not pass validation or changed during inspection.": (
        "The ZIP did not pass validation or changed during inspection.",
        "ZIP 未通過驗證，或在檢查期間已變更。",
        "ZIP 未通過驗證，或在檢查期間已變更。",
        "ZIP 未通过验证，或在检查期间已更改。",
    ),
    "Show file tree": ("Show file tree", "顯示檔案樹", "顯示檔案樹", "显示文件树"),
    "Show editor": ("Show editor", "顯示編輯器", "顯示編輯器", "显示编辑器"),
    "Show more actions": ("Show more actions", "顯示更多操作", "顯示更多操作", "显示更多操作"),
    "Hide more actions": ("Hide more actions", "隱藏更多操作", "隱藏更多操作", "隐藏更多操作"),
    "Show details": ("Show details", "顯示詳細資料", "顯示詳細資料", "显示详细信息"),
    "Hide details": ("Hide details", "隱藏詳細資料", "隱藏詳細資料", "隐藏详细信息"),
    "Confirm removal again": ("Confirm removal again", "再次確認移除", "再次確認移除", "再次确认移除"),
    "This is the final confirmation. Cancel to keep the selected data.": (
        "This is the final confirmation. Cancel to keep the selected data.",
        "這是最後確認。取消可保留所選資料。",
        "這是最後一次確認。取消即可保留所選資料。",
        "这是最后一次确认。取消可保留所选数据。",
    ),
    "Unsaved row changes": (
        "Unsaved row changes",
        "資料列有未儲存的變更",
        "資料列有未儲存的變更",
        "数据行有未保存的更改",
    ),
    "Discard unsaved row changes?": (
        "Discard unsaved row changes?",
        "捨棄尚未儲存的資料列變更？",
        "捨棄尚未儲存的資料列變更？",
        "放弃尚未保存的数据行更改？",
    ),
    "Choose No to keep editing this SQLite row.": (
        "Choose No to keep editing this SQLite row.",
        "選擇「否」以繼續編輯這筆 SQLite 資料列。",
        "選擇「否」以繼續編輯這筆 SQLite 資料列。",
        "选择“否”以继续编辑此 SQLite 数据行。",
    ),
    "Discard confirmation failed. Your draft is still open.": (
        "Discard confirmation failed. Your draft is still open.",
        "無法確認捨棄。草稿仍保持開啟。",
        "無法確認捨棄。草稿仍保持開啟。",
        "无法确认放弃。草稿仍处于打开状态。",
    ),
    "The database could not be checked. Review the current page and try again.": (
        "The database could not be checked. Review the current page and try again.",
        "無法檢查資料庫。請覆核目前頁面後再試。",
        "無法檢查資料庫。請檢查目前頁面後再試。",
        "无法检查数据库。请检查当前页面后重试。",
    ),
    "This database view changed during confirmation. Review the current page and try again.": (
        "This database view changed during confirmation. Review the current page and try again.",
        "確認期間資料庫檢視已變更。請覆核目前頁面後再試。",
        "確認期間資料庫檢視已變更。請檢查目前頁面後再試。",
        "确认期间数据库视图已更改。请检查当前页面后重试。",
    ),
    "Enter a label with 1 to {0} printable characters.": (
        "Enter a label with 1 to {0} printable characters.",
        "請輸入 1 至 {0} 個可列印字元的標籤。",
        "請輸入含 1 至 {0} 個可列印字元的標籤。",
        "请输入包含 1 至 {0} 个可打印字符的标签。",
    ),
    "Enter a type or category with 1 to {0} printable characters.": (
        "Enter a type or category with 1 to {0} printable characters.",
        "請輸入 1 至 {0} 個可列印字元的類型或分類。",
        "請輸入含 1 至 {0} 個可列印字元的類型或類別。",
        "请输入包含 1 至 {0} 个可打印字符的类型或类别。",
    ),
    "Enter valid JSON data within the database size limit. Your draft is still open.": (
        "Enter valid JSON data within the database size limit. Your draft is still open.",
        "請輸入有效且不超過資料庫大小上限的 JSON 資料。草稿仍保持開啟。",
        "請輸入有效且未超過資料庫大小上限的 JSON 資料。草稿仍保持開啟。",
        "请输入有效且不超过数据库大小上限的 JSON 数据。草稿仍处于打开状态。",
    ),
    "JSON data exceeds the 64-level nesting limit. Your draft is still open.": (
        "JSON data exceeds the 64-level nesting limit. Your draft is still open.",
        "JSON 資料超過 64 層的巢狀上限。草稿仍保持開啟。",
        "JSON 資料超過 64 層的巢狀上限。草稿仍保持開啟。",
        "JSON 数据超过 64 层的嵌套上限。草稿仍处于打开状态。",
    ),
    "JSON data exceeds the 4 MiB database limit. Your draft is still open.": (
        "JSON data exceeds the 4 MiB database limit. Your draft is still open.",
        "JSON 資料超過資料庫的 4 MiB 大小上限。草稿仍保持開啟。",
        "JSON 資料超過資料庫的 4 MiB 大小上限。草稿仍保持開啟。",
        "JSON 数据超过数据库的 4 MiB 大小上限。草稿仍处于打开状态。",
    ),
    "Row change confirmation failed. Your draft is still open.": (
        "Row change confirmation failed. Your draft is still open.",
        "無法確認資料列變更。草稿仍保持開啟。",
        "無法確認資料列變更。草稿仍保持開啟。",
        "无法确认数据行更改。草稿仍处于打开状态。",
    ),
    "Row change cancelled. Your draft is still open.": (
        "Row change cancelled. Your draft is still open.",
        "已取消資料列變更。草稿仍保持開啟。",
        "已取消資料列變更。草稿仍保持開啟。",
        "已取消数据行更改。草稿仍处于打开状态。",
    ),
    "The draft changed during confirmation. Review it and try again.": (
        "The draft changed during confirmation. Review it and try again.",
        "草稿在確認期間已變更。請覆核後再試。",
        "草稿在確認期間已變更。請檢查後再試。",
        "草稿在确认期间已更改。请检查后重试。",
    ),
    "The database row could not be saved. Your draft is still open.": (
        "The database row could not be saved. Your draft is still open.",
        "未能儲存資料庫資料列。草稿仍保持開啟。",
        "無法儲存資料庫資料列。草稿仍保持開啟。",
        "无法保存数据库数据行。草稿仍处于打开状态。",
    ),
    "No database values changed; no backup or Step was created.": (
        "No database values changed; no backup or Step was created.",
        "資料庫值沒有變更；沒有建立備份或步驟。",
        "資料庫值沒有變更；沒有建立備份或步驟。",
        "数据库值未更改；未创建备份或步骤。",
    ),
    "Reload this file from disk?": (
        "Reload this file from disk?",
        "要從磁碟重新載入此檔案嗎？",
        "要從磁碟重新載入此檔案嗎？",
        "要从磁盘重新加载此文件吗？",
    ),
    "The file changed while reloading. Your editor text remains open.": (
        "The file changed while reloading. Your editor text remains open.",
        "檔案在重新載入期間已變更。編輯器文字仍保持開啟。",
        "檔案在重新載入期間已變更。編輯器文字仍保持開啟。",
        "文件在重新加载期间已更改。编辑器文本仍保持打开。",
    ),
    "Text changed. Validate again to check syntax.": (
        "Text changed. Validate again to check syntax.",
        "文字已變更。請再次驗證語法。",
        "文字已變更。請再次驗證語法。",
        "文本已更改。请再次验证语法。",
    ),
    "Visual teaching data: {0} example(s), {1} dataset/project-scoped confirmed label entries "
    "across {2} packaged visual dataset(s) and {3} independent visual project(s). "
    "These counts exclude Signal Catch samples.": (
        "Visual teaching data: {0} example(s), {1} dataset/project-scoped confirmed label entries "
        "across {2} packaged visual dataset(s) and {3} independent visual project(s). "
        "These counts exclude Signal Catch samples.",
        "視覺教學資料：{2} 個已封裝的視覺資料集及 {3} 個獨立視覺專案共有 {0} 個示例，"
        "以及 {1} 筆依資料集或專案計算的已確認標籤。上述統計不包含 Signal Catch 樣本。",
        "視覺教學資料：{2} 個已封裝的視覺資料集及 {3} 個獨立視覺專案共有 {0} 個示例，"
        "以及 {1} 筆依資料集或專案計算的已確認標籤。上述統計不包含 Signal Catch 樣本。",
        "视觉教学数据：{2} 个已打包的视觉数据集和 {3} 个独立视觉项目共有 {0} 个示例，"
        "以及 {1} 项按数据集或项目统计的已确认标签。以上统计不包含 Signal Catch 样本。",
    ),
    "Unreadable root": (
        "Unreadable root",
        "無法讀取的根目錄",
        "無法讀取的根目錄",
        "无法读取的根目录",
    ),
    "This workspace folder could not be read. Refresh to try again.": (
        "This workspace folder could not be read. Refresh to try again.",
        "無法讀取此工作區資料夾。請重新整理再試。",
        "無法讀取此工作區資料夾。請重新整理後再試。",
        "无法读取此工作区文件夹。请刷新后重试。",
    ),
}


def _workspace_label(key, code=None):
    """Translate only fixed workspace labels, never paths or user data."""
    code = language.current() if code is None else code
    index = {"en-GB": 0, "zh-HK": 1, "zh-TW": 2, "zh-CN": 3}.get(code)
    return key if index is None else _WORKSPACE_LABELS[key][index]


# OpenAI-Codex_SourceCode01
class _RenderedWorkspaceDialog(str):
    """Mark formatted dialog text so the shared proxy skips a second lookup."""


def _workspace_dialog_text(template, *values):
    return _RenderedWorkspaceDialog(language.text(template).format(*values))


# Only app-owned diagnostics may be displayed. Exception strings can contain private data.
_WORKSPACE_ERROR_KEYS = frozenset({
    "Invalid JSON syntax",
    "JSON object contains a duplicate key",
    "Non-finite JSON numbers are not supported",
    "A JSON number would lose precision during formatting",
    "A JSON number exceeds the supported limits",
    "The JSON value exceeds the formatting limits",
    "Formatted text is not valid UTF-8",
    "Files larger than 4 MiB cannot be edited",
    "Files larger than 4 MiB cannot be saved",
    "Learning data files must use UTF-8 encoding",
    "The file is not valid UTF-8",
    "The selected file is not a SQLite database",
    "The SQLite database is damaged or unsupported",
    "The SQLite database schema is not supported",
    "SQLite WAL, shared-memory, and journal sidecars are not supported",
    "The database changed outside ShadowPlayer. Reload it before editing.",
    "This database view changed during confirmation. Review the current page and try again.",
    "The selected database row changed during confirmation",
    "Select one database row first",
    "The JSON payload is invalid",
    "Imported JSON and JSONL files must use UTF-8",
    "The SQLite database bytes are empty or exceed 4 MiB",
    "Select a file or folder first",
    "Open JSON/JSONL text, a validated SQLite database table, or a learning ZIP.",
})
_FORMAT_SYNTAX_ERROR = re.compile(r"Invalid JSON syntax at line ([0-9]{1,10}), column ([0-9]{1,10})")


def _workspace_error_text(message):
    if message in _WORKSPACE_ERROR_KEYS:
        return language.text(message)
    syntax = _FORMAT_SYNTAX_ERROR.fullmatch(message)
    if syntax is not None:
        return language.text("Invalid JSON syntax at line {0}, column {1}").format(*syntax.groups())
    if message == "JSON nesting exceeds the supported depth":
        maximum = getattr(workspace, "MAX_DOCUMENT_JSON_DEPTH", None)
        if maximum is not None:
            return language.text("JSON nesting exceeds the supported depth of {0} levels.").format(maximum)
        return language.text(message)
    if message == "JSON nesting is too deep":
        return language.text("JSON nesting exceeds the supported depth of {0} levels.").format(64)
    if message in ("Formatted text exceeds the workspace file size limit",
                   "A record payload exceeds the database size limit",
                   "The updated database would exceed 4 MiB"):
        return language.text("The data exceeds the 4 MiB size limit.")
    return language.text("The learning-data operation could not be completed.")


def _workspace_message(message, code=None):
    """Translate app-owned templates before inserting display data. OpenAI-Codex_SourceCode05."""
    if isinstance(message, str):
        return message
    template, *values = message
    translate = _workspace_label if template in _WORKSPACE_LABELS else language.text
    return translate(template, code).format(*(
        _workspace_message(value, code) if isinstance(value, tuple) else value
        for value in values
    ))


def _workspace_item_kind(kind, code=None):
    if kind in ("Folder", "File", "Learning ZIP"):
        return language.text(kind, code)
    return kind


def _bind_workspace_label(widget, get_key):
    """Refresh fixed labels through the existing root language controller."""
    def refresh(code):
        widget.configure(text=_workspace_label(get_key(), code))

    widget._shadowplayer_refresh_choice_labels = refresh
    refresh(language.current())


def _workspace_shell(widget):
    while widget is not None:
        if hasattr(widget, "_workspace_scroll_canvas"):
            return widget
        toplevel = getattr(widget, "winfo_toplevel", None)
        if toplevel is not None and widget is toplevel():
            return None
        widget = getattr(widget, "master", None)
    return None


def _reveal_workspace_control(widget):
    """Scroll only the workspace viewport to the focused control."""
    shell = _workspace_shell(widget)
    if shell is None:
        return
    canvas = shell._workspace_scroll_canvas
    canvas.update_idletasks()
    if not canvas.winfo_exists() or not shell.winfo_exists() or not widget.winfo_exists():
        return
    extent = getattr(shell, "_workspace_extent", None)
    if not extent:
        return
    width, height = extent
    for axis, total in (("x", width), ("y", height)):
        if axis == "x":
            start = canvas.canvasx(0)
            view = canvas.winfo_width()
            offset = widget.winfo_rootx() - canvas.winfo_rootx()
            size = widget.winfo_width()
            move = canvas.xview_moveto
        else:
            start = canvas.canvasy(0)
            view = canvas.winfo_height()
            offset = widget.winfo_rooty() - canvas.winfo_rooty()
            size = widget.winfo_height()
            move = canvas.yview_moveto
        if view <= 1 or size <= 1:
            continue
        if offset < 0 or size > view:
            target = start + offset
        elif offset + size > view:
            target = start + offset + size - view
        else:
            continue
        move(max(0, min(target, total - view)) / max(1, total))


def _bind_workspace_focus(widget):
    """Keep existing keyboard focus reachable without changing focus order."""
    if not getattr(widget, "_workspace_focus_bound", False):
        widget.bind("<FocusIn>", lambda event: _reveal_workspace_control(event.widget), add="+")
        widget._workspace_focus_bound = True
    children = getattr(widget, "winfo_children", None)
    if children is not None:
        for child in children():
            _bind_workspace_focus(child)


def _scrollable_workspace(parent, tk, ttk):
    """Provide bounded horizontal and vertical scrolling for narrow windows."""
    outer = ttk.Frame(parent, style="Panel.TFrame")
    outer.pack(fill="both", expand=True, pady=(10, 0))
    outer.rowconfigure(0, weight=1)
    outer.columnconfigure(0, weight=1)
    canvas = tk.Canvas(outer, background=COLORS["panel"], highlightthickness=0,
                       borderwidth=0, takefocus=False)
    vertical = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
    horizontal = ttk.Scrollbar(outer, orient="horizontal", command=canvas.xview)
    canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    canvas.grid(row=0, column=0, sticky="nsew")
    vertical.grid(row=0, column=1, sticky="ns")
    horizontal.grid(row=1, column=0, sticky="ew")
    shell = ttk.Frame(canvas, style="Panel.TFrame")
    # The panel exposes the outer frame, while content controls use the inner shell.
    outer._workspace_scroll_canvas = shell._workspace_scroll_canvas = canvas
    window = canvas.create_window(0, 0, window=shell, anchor="nw")
    state = {"pending": None, "closed": False}

    def resize():
        state["pending"] = None
        if state["closed"] or not canvas.winfo_exists() or not shell.winfo_exists():
            return
        layout = getattr(shell, "_workspace_layout", None)
        if layout is not None:
            layout(canvas.winfo_width())
        groups = getattr(shell, "_workspace_control_groups", {})
        minimum = 1
        for frame, controls in tuple(groups.items()):
            if not frame.winfo_exists():
                del groups[frame]
                continue
            minimum = max((minimum, *(control.winfo_reqwidth() + 16 for control in controls)))
        extent = (max(minimum, canvas.winfo_width()),
                  max(canvas.winfo_height(), shell.winfo_reqheight()))
        if extent != getattr(shell, "_workspace_extent", None):
            shell._workspace_extent = extent
            canvas.itemconfigure(window, width=extent[0], height=extent[1])
            canvas.configure(scrollregion=(0, 0, *extent))

    def schedule(_event=None):
        if not state["closed"] and state["pending"] is None:
            state["pending"] = canvas.after_idle(resize)

    outer._workspace_schedule_scroll = shell._workspace_schedule_scroll = schedule

    def cleanup(event):
        if event.widget is not canvas and event.widget is not shell:
            return
        state["closed"] = True
        if state["pending"] is not None:
            canvas.after_cancel(state["pending"])
            state["pending"] = None

    canvas.bind("<Destroy>", cleanup)
    shell.bind("<Destroy>", cleanup)
    canvas.bind("<Configure>", schedule)
    shell.bind("<Configure>", schedule)
    schedule()
    return outer, shell


# OpenAI-Codex_SourceCode04

def _control_columns(width, requested_widths, gap=8):
    """Fit equal-width controls without clipping the longest translated label."""
    if not requested_widths:
        return 1
    cell = max(1, max(requested_widths)) + gap
    return max(1, min(len(requested_widths), (max(0, width) + gap) // cell))


def _wrap_controls(frame, controls):
    """Reflow existing widgets in place so commands and focus order are retained."""
    controls = tuple(controls)
    shell = _workspace_shell(frame)
    if shell is not None:
        groups = shell.__dict__.setdefault("_workspace_control_groups", {})
        groups[frame] = controls
    state = {"columns": 0}

    def arrange(columns):
        if columns == state["columns"]:
            return
        previous = state["columns"]
        for column in range(max(previous, columns)):
            frame.columnconfigure(column, weight=1 if column < columns else 0)
        for index, control in enumerate(controls):
            control.grid(row=index // columns, column=index % columns,
                         sticky="ew", padx=(0, 4), pady=2)
        state["columns"] = columns

    def resized(_event):
        widths = [control.winfo_reqwidth() for control in controls]
        arrange(_control_columns(frame.winfo_width(), widths))
        shell = _workspace_shell(frame)
        if shell is not None:
            shell._workspace_schedule_scroll()

    arrange(min(3, max(1, len(controls))))
    frame.bind("<Configure>", resized)
    for control in controls:
        control.bind("<Configure>", resized)
        _bind_workspace_focus(control)


def _workspace_split_threshold(character_width):
    """Use the current UI font to decide when both panes remain readable."""
    return max(1, round(max(character_width * 32 / 0.38, character_width * 44 / 0.62)))


def _fit_label(label):
    """Wrap guidance to the available width as the window or font changes."""
    def resized(event):
        if event.width > 8:
            label.configure(wraplength=event.width - 4)

    label.bind("<Configure>", resized)
    return label


def _confirm_final_removal(messagebox, parent):
    """Require a separate affirmative response, with No selected by default."""
    try:
        return messagebox.askyesno(
            _workspace_label("Confirm removal again"),
            _workspace_label("This is the final confirmation. Cancel to keep the selected data."),
            parent=parent, default="no",
        ) is True
    except Exception:
        return False


from shadowplayer_worker.app import display_language as language
from shadowplayer_worker.app.desktop_theme import COLORS
from shadowplayer_worker.app.display_choices import bind_display_choices
from shadowplayer_worker.workspace import learning_workspace as workspace
from shadowplayer_worker.workspace.learning_workspace_drop import NativeFileDropTarget


# OpenAI-Codex_SourceCode02: Workers receive only paths, view options, and reviewed plans.
@dataclass(frozen=True)
class _ReviewedWorkspaceImport(workspace.WorkspaceTransferPlan):
    root_identity: tuple[int, ...]
    destination_identity: tuple[int, ...]


def _assert_import_sources_outside_other_games(sources, other_roots):
    if isinstance(sources, (str, os.PathLike)):
        sources = (sources,)
    for raw_source in sources:
        source = workspace._external_source(raw_source)
        for other in other_roots:
            if (workspace._inside(other, source)
                    or (source.is_dir() and workspace._inside(source, other))):
                raise workspace.WorkspaceError(
                    "Transfers from or containing another open game folder are blocked. "
                    "Choose a file outside all other open games or close that game first."
                )


def _plan_workspace_import(root, destination, sources, roots):
    from shadowplayer_worker.workspace import learning_workspace_store as store

    if root not in roots:
        raise workspace.WorkspaceConflict("The selected game folder is no longer connected")
    other_roots = tuple(other for other in roots if other != root)
    if (store.register_game_root(root, registered=other_roots) != root
            or any(workspace.normalize_root(other) != other for other in other_roots)
            or workspace.resolve_in_root(root, destination) != destination):
        raise workspace.WorkspaceConflict("The selected import destination changed.")
    root_identity = workspace._transaction_directory(root)
    destination_identity = workspace._transaction_directory(destination)
    _assert_import_sources_outside_other_games(sources, other_roots)

    plan = workspace.plan_import_entries(root, sources, destination)
    if (plan.root != root or plan.destination != destination
            or workspace._transaction_directory(root) != root_identity
            or workspace._transaction_directory(destination) != destination_identity):
        raise workspace.WorkspaceConflict("The selected import destination changed.")
    return _ReviewedWorkspaceImport(
        plan.root, plan.destination, plan.items, plan.total_files, plan.total_bytes,
        root_identity, destination_identity,
    )


def _commit_workspace_import(root, destination, sources, roots, reviewed):
    if _plan_workspace_import(root, destination, sources, roots) != reviewed:
        raise workspace.WorkspaceConflict("The import preview changed. Review the current items again.")
    return workspace.execute_import_plan(reviewed)


# OpenAI-Codex_SourceCode01: the export workers receive paths and the reviewed plan only.
def _assert_workspace_export_intent(plan, root, entries, destination, *, single_file):
    parent = destination.parent if single_file else destination
    names = (destination.name,) if single_file else tuple(path.name for path, _ in entries)
    if (plan.root != root or plan.destination != parent
            or tuple((item.source, item.is_directory) for item in plan.items) != entries
            or tuple(item.name for item in plan.items) != names):
        raise workspace.WorkspaceConflict("The export selection or destination changed. Review it again.")


def _assert_workspace_export_roots(plan, roots):
    targets = tuple(plan.destination / item.name for item in plan.items)
    for root in roots:
        if workspace.normalize_root(root) != root:
            raise workspace.WorkspaceConflict("The connected game folders changed. Review the export again.")
        if (workspace._inside(root, plan.destination)
                or any(workspace._inside(target, root) or workspace._inside(root, target)
                       for target in targets)):
            raise workspace.WorkspaceError("Choose an export destination outside all connected game folders.")


def _plan_workspace_export(root, entries, destination, roots, *, single_file):
    paths = tuple(path for path, _ in entries)
    if single_file:
        plan = workspace.plan_export_file(root, paths[0], destination)
    else:
        plan = workspace.plan_export_entries(root, paths, destination)
    _assert_workspace_export_intent(plan, root, entries, destination, single_file=single_file)
    _assert_workspace_export_roots(plan, roots)
    return plan


def _commit_workspace_export(root, entries, destination, roots, plan, *, single_file):
    _assert_workspace_export_intent(plan, root, entries, destination, single_file=single_file)
    _assert_workspace_export_roots(plan, roots)
    return workspace.execute_export_plan(plan)


def _scan_workspace_tree(roots, options, *, required_root=None, cancel_event=None):
    query, filter_kind, sort_by = options
    scanned = []
    is_cancelled = cancel_event.is_set if cancel_event is not None else None
    for root in roots:
        workspace._check_scan_cancelled(is_cancelled)
        try:
            scan_options = {} if is_cancelled is None else {"is_cancelled": is_cancelled}
            listing = workspace.scan_workspace(
                root, query=query, filter_kind=filter_kind, sort_by=sort_by, limit=5_000,
                **scan_options,
            )
        except (OSError, ValueError):
            if root == required_root:
                raise
            scanned.append((root, None, ()))
            continue
        grouped = {}
        for entry in listing.entries:
            parent = PurePosixPath(entry.relative).parent.as_posix()
            grouped.setdefault("" if parent == "." else parent, []).append(entry)
        ordered = []
        pending = deque([""])
        while pending:
            workspace._check_scan_cancelled(is_cancelled)
            parent = pending.popleft()
            for entry in workspace.sort_entries(tuple(grouped.get(parent, ())), sort_by):
                ordered.append((parent, entry))
                if entry.is_directory:
                    pending.append(entry.relative)
        scanned.append((root, listing, tuple(ordered)))
    return tuple(scanned)


_TREE_REFRESHING = "Refreshing workspace…"
_TREE_REFRESH_FAILED = "Workspace refresh failed. Use Refresh to try again."
_TREE_REFRESH_UNREADABLE = "Some workspace folders could not be read. Use Refresh to try again."


def _run_tree_scan(result, roots, options, cancel_event):
    # Only paths, options, a cancellation event and a result channel cross threads.
    # OpenAI-Codex_SourceCode03
    if not result.set_running_or_notify_cancel():
        return
    try:
        scan = _scan_workspace_tree(roots, options, cancel_event=cancel_event)
    except Exception:
        scan = None
    result.set_result(scan)


# OpenAI-Codex_SourceCode03: separate the widget's tentative selection from the published workspace.
class _ManualTreeSelection:
    def __init__(self, owner):
        self.tree, self.paths, self.root = owner.tree, owner.path_by_iid, owner.active_root
        self.iids, self.focus = tuple(self.tree.selection()), self.tree.focus()
        self.timer = None


# OpenAI-Codex_SourceCode03
@dataclass(frozen=True, eq=False)
class _WorkspaceEditorBinding:
    tab: str
    root: Path
    path: Path | None
    kind: str
    owner: object
    document: object
    revision: int


@dataclass(frozen=True, eq=False)
class _WorkspaceEditorSwitch:
    source: _WorkspaceEditorBinding
    target: _WorkspaceEditorBinding
    source_text: str | None
    source_row: tuple | None
    target_row: tuple | None
    target_text: str | None


@dataclass(frozen=True)
class _WorkspaceRootSwitch:
    previous: _ManualTreeSelection
    root: Path
    views: tuple
    focus: tuple | None
    editor_tab: str
    editor_switch: _WorkspaceEditorSwitch | None = None


class _WorkspaceTreeRefresh:
    def __init__(self, owner, root_switch=None):
        self.shell, self.tree = owner.shell, owner.tree
        self.roots, self.root = tuple(owner.roots), owner.active_root
        self.options = owner._tree_scan_options()
        self.locale_serial = language.selection_serial()
        self.previous_status = owner.status_var.get()
        self.root_switch = root_switch
        self.result = Future()
        self.cancel_event = Event()
        self.timer = None
        self.publication = None
        self.scan_notice = ""
        self.completion_notice = ""
        self.invalid = False

    def current(self, owner):
        return (
            not self.invalid and owner._tree_refresh is self
            and owner.shell is self.shell and owner.tree is self.tree
            and self.shell.winfo_viewable() and self.tree.winfo_exists()
            and owner.active_root == self.root and tuple(owner.roots) == self.roots
            and owner._tree_scan_options() == self.options and language.selection_serial() == self.locale_serial
            and not owner.import_in_progress and not owner._confirming_pending_changes
            and (self.root_switch is None or (
                owner.path_by_iid is self.root_switch.previous.paths
                and tuple(self.tree.selection()) == self.root_switch.previous.iids
                and self.tree.focus() == self.root_switch.previous.focus
                and owner.editor_tabs.select() == self.root_switch.editor_tab
                and (self.root_switch.editor_switch is None
                     or owner._workspace_editor_switch_current(self.root_switch.editor_switch))
            ))
        )


def _import_text(key, *args):
    from shadowplayer_worker.app.locale_import import text

    return text(key, *args)


class _WorkspaceImportContext:
    def __init__(self, owner, *, exporting=False):
        self.exporting = exporting
        self.shell = owner.shell
        self.tree = owner.tree
        self.notebook = owner.editor_tabs
        self.root = owner.active_root
        self.roots = tuple(owner.roots)
        self.destination = owner._target_folder()
        self.tab = self.notebook.select()
        self.views = owner._selected_views()
        self.pane = owner._visible_pane
        self.options = owner._tree_scan_options()
        self.selection_mode = owner.selection_mode_var.get()
        self.locale_serial = language.selection_serial()
        self.scan_notice = ""
        self.invalid = False

    def current(self, owner):
        if (self.invalid or self.shell is not owner.shell or self.tree is not owner.tree
                or self.notebook is not owner.editor_tabs or self.root != owner.active_root
                or self.roots != tuple(owner.roots) or self.locale_serial != language.selection_serial()):
            self.invalid = True
            return False
        try:
            valid = (bool(self.shell.winfo_viewable()) and self.options == owner._tree_scan_options()
                     and self.selection_mode == owner.selection_mode_var.get()
                     and self.views == owner._selected_views() and self.tab == self.notebook.select()
                     and self.pane == owner._visible_pane and self.destination == owner._target_folder())
        except owner.tk.TclError:
            valid = False
        self.invalid = not valid
        return valid


class _DraftConfirmation:
    """Keep one in-memory approval scope across nested modal event loops."""

    def __init__(self, owner):
        self.owner = owner
        self.shell = owner.shell
        self.notebook = owner.editor_tabs
        self.tab = self.notebook.select()
        self.root = owner.active_root
        self.roots = tuple(owner.roots)
        self.views = owner._selected_views()
        self.text_drafts = {
            key: (state, state["document"], state["editor"], state["tab"], owner._editor_text(state))
            for key, state in owner.documents.items()
        }
        self.row_drafts = {
            key: (panel, panel.document, panel.tab, *panel._row_form_snapshot())
            for key, panel in owner.database_panels.items()
        }

    def changed(self):
        self.owner._set_status(_workspace_label(
            "Drafts changed during confirmation. Review them and try again."
        ))
        return False

    def current(self):
        owner = self.owner
        if owner.shell is not self.shell or not self.shell.winfo_exists():
            return False
        if (owner.active_root != self.root or tuple(owner.roots) != self.roots
                or owner.editor_tabs is not self.notebook or self.notebook.select() != self.tab
                or owner._selected_views() != self.views
                or owner.documents.keys() != self.text_drafts.keys()
                or owner.database_panels.keys() != self.row_drafts.keys()):
            return self.changed()
        for key, (state, document, editor, tab, text) in self.text_drafts.items():
            if (owner.documents[key] is not state or state["document"] is not document
                    or state["editor"] is not editor or state["tab"] != tab
                    or owner._editor_text(state) != text):
                return self.changed()
        for key, (panel, document, tab, dialog, fields) in self.row_drafts.items():
            if (owner.database_panels[key] is not panel or panel.document is not document
                    or panel.tab != tab):
                return self.changed()
            current_dialog, current_fields = panel._row_form_snapshot()
            if current_dialog is not dialog or current_fields != fields:
                return self.changed()
        return True

    def resolve(self, states, panels, message, *, target_current=None, defer_discard=False,
                save_state=None, preserve_open_drafts=False):
        owner = self.owner
        approved_states = {id(state) for state in states}
        approved_panels = {id(panel) for panel in panels}

        def current():
            return self.current() and (target_current is None or target_current())

        if not current():
            return False
        rows = tuple(key for key, (panel, _doc, _tab, dialog, _fields) in self.row_drafts.items()
                     if dialog is not None and id(panel) in approved_panels)
        for key in rows:
            panel = self.row_drafts[key][0]
            if not current() or not panel.confirm_row_form_close() or not current():
                return False

        dirty = tuple(key for key, (state, document, _editor, _tab, text) in self.text_drafts.items()
                      if id(state) in approved_states
                      and workspace.normalize_newlines(text) != workspace.normalize_newlines(document.text))
        if dirty:
            if not current():
                return False
            answer = owner._ask_unsaved(len(dirty), message)
            if (answer is not True and answer is not False) or not current():
                return False
            for key in dirty:
                state, document, editor, tab, text = self.text_drafts[key]
                if answer is True:
                    save = owner._save_state if save_state is None else save_state
                    if not save(state, before_commit=current):
                        return False
                    saved = state["document"]
                    if (saved.path != document.path or saved.root != document.root
                            or workspace.normalize_newlines(saved.text) != workspace.normalize_newlines(text)):
                        return self.changed()
                    self.text_drafts[key] = (state, saved, editor, tab, text)
                elif not (defer_discard or preserve_open_drafts):
                    if not owner._replace_editor_text(state, document.text, before_commit=current):
                        return False
                    self.text_drafts[key] = (state, document, editor, tab, document.text)
                if not current():
                    return False

        if preserve_open_drafts:
            return current()
        for key in rows:
            if not current():
                return False
            panel, document, tab, _dialog, _fields = self.row_drafts[key]
            panel._dismiss_row_form()
            self.row_drafts[key] = (panel, document, tab, None, None)
        return current()


class LearningWorkspacePanel:
    """Manage explicitly selected roots and keep each open text buffer independent."""

    def __init__(
        self, parent, tk, ttk, messagebox, filedialog, simpledialog, on_load_package,
        *, get_model=None, get_model_source=None, get_temporal_model=None,
        get_active_strategy=None, before_file_dialog=None, linux_api=None,
        get_temporal_runtime_policy=None,
    ):
        self.tk = tk
        self.ttk = ttk
        self.messagebox = messagebox
        self.filedialog = filedialog
        self.simpledialog = simpledialog
        self.before_file_dialog = before_file_dialog
        self.on_load_package = on_load_package
        self.get_model = get_model
        self.get_model_source = get_model_source
        self.get_temporal_model = get_temporal_model
        self.get_temporal_runtime_policy = get_temporal_runtime_policy
        self.get_active_strategy = get_active_strategy
        self._linux_work_area_api = linux_api
        self.roots = []
        self.game_ids_by_root = {}
        self.active_root = None
        self.documents = {}
        self.database_panels = {}
        self.step_views = {}
        self.step_history = None
        self._pending_step_warning = None
        self.states_by_tab = {}
        self.path_by_iid = {}
        self.kind_by_iid = {}
        self._unavailable_tree_dates = set()
        self.root_iid_by_path = {}
        self._unreadable_root_keys = set()
        self._validation_status_state = None
        self._confirming_pending_changes = False
        self._editor_context_menu_widget = None
        self.root_node_paths = {}
        self.checked_paths = set()
        self._last_editor_tab = None
        self._tab_switching = False
        self.status_var = tk.StringVar(value="No workspace selected. Add one or more local game-data folders.")
        self.path_var = tk.StringVar(value="No workspace selected")
        self.active_model_var = tk.StringVar(value="No active Signal Catch model is loaded.")
        self.details_var = tk.StringVar(
            value="Select Analyze data to summarize this root, or Inspect / verify to check a selected file or model ZIP."
        )
        self.query_var = tk.StringVar(value="")
        self.filter_var = tk.StringVar(value="All files")
        self.sort_var = tk.StringVar(value="Name")
        self.scope_var = tk.StringVar(value="Current root")
        self.selection_mode_var = tk.BooleanVar(value=False)
        self.action_hint_var = tk.StringVar(value="Add a root or select a file or folder to enable workspace actions.")
        self._workspace_analysis = None
        self._zip_inspection = None
        self._zip_inspection_active = False
        self._zip_inspection_after = None
        self._import_context = None
        self._tree_refresh = None
        self._manual_tree_selection = None
        self._build(parent)
        self._watch_zip_inspection_context()
        self.tree._shadowplayer_refresh_choice_labels = self._refresh_workspace_locale
        self.file_drop_target = NativeFileDropTarget(
            self.tree, self.handle_drop, on_error=self._set_status,
        )
        self.update_active_model()
        self._update_controls()

    def _build(self, parent):
        ttk = self.ttk
        tk = self.tk
        self.shell, shell = _scrollable_workspace(parent, tk, ttk)
        shell.columnconfigure(0, weight=1)

        header = ttk.Frame(shell, style="Raised.TFrame", padding=(10, 8))
        header.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        header.columnconfigure(0, weight=1)
        _fit_label(ttk.Label(header, text="SELECTED WORKSPACE PATH", style="Section.TLabel")).grid(
            row=0, column=0, sticky="ew",
        )
        self.path_entry = ttk.Entry(header, textvariable=self.path_var, state="readonly")
        self.path_entry.grid(row=1, column=0, sticky="ew")
        root_actions = ttk.Frame(header, style="Raised.TFrame")
        root_actions.grid(row=2, column=0, sticky="ew")
        refresh = ttk.Button(root_actions, text="Refresh", command=self.start_tree_refresh)
        _wrap_controls(root_actions, (
            ttk.Button(root_actions, text="Add game folder…", command=self.add_root_dialog),
            ttk.Button(root_actions, text="Create game folder…", command=self.create_game_root_dialog),
            ttk.Button(root_actions, text="Close selected root", command=self.close_root),
            refresh,
        ))
        hint = ttk.Label(header, textvariable=self.action_hint_var, style="Muted.TLabel",
                         wraplength=400, justify="left")
        hint.grid(row=3, column=0, sticky="ew", pady=(4, 0))
        _fit_label(hint)

        search = ttk.Frame(shell, style="Panel.TFrame")
        search.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        name_group = ttk.Frame(search, style="Panel.TFrame")
        ttk.Label(name_group, text="Search name/path").pack(side="left", padx=(0, 5))
        self.search_entry = ttk.Entry(name_group, textvariable=self.query_var, width=20)
        self.search_entry.pack(side="left")
        scope_group = ttk.Frame(search, style="Panel.TFrame")
        ttk.Label(scope_group, text="Scope").pack(side="left", padx=(0, 4))
        self.scope_box = ttk.Combobox(
            scope_group, textvariable=self.scope_var, values=("Current root", "All open roots"),
            width=17, state="readonly",
        )
        bind_display_choices(self.scope_box, self.scope_var)
        self.scope_box.pack(side="left")
        filter_group = ttk.Frame(search, style="Panel.TFrame")
        ttk.Label(filter_group, text="Type").pack(side="left", padx=(0, 4))
        self.filter_box = ttk.Combobox(
            filter_group, textvariable=self.filter_var,
            values=("All files", "JSON", "JSONL", "Learning ZIP", "SQLite database", "Folders"),
            width=15, state="readonly",
        )
        bind_display_choices(self.filter_box, self.filter_var)
        self.filter_box.pack(side="left")
        sort_group = ttk.Frame(search, style="Panel.TFrame")
        ttk.Label(sort_group, text="Sort").pack(side="left", padx=(0, 4))
        self.sort_box = ttk.Combobox(
            sort_group, textvariable=self.sort_var, values=("Name", "Type", "Size", "Modified"),
            width=12, state="readonly",
        )
        bind_display_choices(self.sort_box, self.sort_var)
        self.sort_box.pack(side="left")
        self.toggle_row_button = ttk.Button(
            search, text="Toggle selected row", command=self.toggle_selected_for_batch,
        )
        apply = ttk.Button(search, text="Apply", command=self.start_tree_refresh)
        _wrap_controls(search, (
            name_group, scope_group, filter_group, sort_group, apply,
            ttk.Checkbutton(search, text="Select items", variable=self.selection_mode_var,
                            command=self._toggle_selection_mode),
            self.toggle_row_button,
        ))

        toolbar = ttk.Frame(shell, style="Panel.TFrame")
        toolbar.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        self.buttons = {}
        self.action_buttons = {}
        primary = {"New JSON/JSONL…", "Open selected", "Save", "Create SQLite database…",
                   "Open selected database", "Steps", "Close tab"}
        self._more_actions_open = False
        self._extra_actions = ttk.Frame(shell, style="Panel.TFrame")
        self._extra_actions.grid(row=3, column=0, sticky="ew", pady=(0, 6))
        for text, command, ready in (
            ("New JSON/JSONL…", self.create_file, lambda root, doc, selected: root is not None),
            ("Open selected", self.open_selected, lambda root, doc, selected: bool(selected and not selected[2])),
            ("Save", self.save_current, lambda root, doc, selected: doc),
            ("Create SQLite database…", self.create_database_dialog, lambda root, doc, selected: root is not None),
            ("Open selected database", self.open_selected_database, lambda root, doc, selected: bool(selected and not selected[2] and selected[1].suffix.casefold() == ".sqlite3")),
            ("Steps", self.open_steps, lambda root, doc, selected: root is not None),
            ("New folder…", self.create_folder, lambda root, doc, selected: root is not None),
            ("Reload", self.reload_current, lambda root, doc, selected: doc),
            ("Validate", self.validate_current, lambda root, doc, selected: doc),
            ("Format", self.format_current, lambda root, doc, selected: doc),
            ("Undo edit", self.undo_current, lambda root, doc, selected: doc),
            ("Redo edit", self.redo_current, lambda root, doc, selected: doc),
            ("Close tab", self.close_current_tab, lambda root, doc, selected: doc),
            ("Rename…", self.rename_selected, lambda root, doc, selected: bool(selected and selected[1] != root)),
            ("Move…", self.move_selected, lambda root, doc, selected: bool(selected and selected[1] != root)),
            ("Import file…", self.import_file_dialog, lambda root, doc, selected: root is not None),
            ("Import folder…", self.import_folder_dialog, lambda root, doc, selected: root is not None),
            ("Compare draft", self.compare_current, lambda root, doc, selected: doc),
            ("Export file…", self.export_file_dialog, lambda root, doc, selected: bool(selected and not selected[2])),
            ("Export folder…", self.export_folder_dialog, lambda root, doc, selected: bool(selected and selected[2] and selected[1] != root)),
            ("Delete to recovery…", self.delete_selected, lambda root, doc, selected: bool(selected and selected[1] != root)),
            ("Undo delete", self.undo_delete, lambda root, doc, selected: self._has_undo(root)),
            ("Recycle bin…", self.open_recycle_bin, lambda root, doc, selected: root is not None),
            ("Analyze data", self.analyze_workspace, lambda root, doc, selected: root is not None),
            ("Inspect / verify", self.inspect_selected, lambda root, doc, selected: self._inspect_ready(selected)),
        ):
            host = toolbar if text in primary else self._extra_actions
            button = ttk.Button(host, text=text, command=command)
            self.buttons[button] = ready
            self.action_buttons[text] = button
        self.batch_menu = tk.Menu(toolbar, tearoff=0)
        for label, command in (
            ("Move selected…", self.move_selected),
            ("Export selected…", self.export_selected),
            ("Delete selected to recovery…", self.delete_selected),
        ):
            self.batch_menu.add_command(label=label, command=command, state="disabled")
        self.batch_button = ttk.Menubutton(toolbar, text="Batch actions ▾", menu=self.batch_menu)
        self._more_actions_button = ttk.Button(toolbar, command=self._toggle_more_actions)
        _bind_workspace_label(
            self._more_actions_button,
            lambda: "Hide more actions" if self._more_actions_open else "Show more actions",
        )
        _wrap_controls(toolbar, (
            *(button for name, button in self.action_buttons.items() if name in primary),
            self.batch_button, self._more_actions_button,
        ))
        _wrap_controls(self._extra_actions, (
            button for name, button in self.action_buttons.items() if name not in primary
        ))
        self._extra_actions.grid_remove()

        self._pane_switch = ttk.Frame(shell, style="Panel.TFrame")
        self._pane_switch.grid(row=4, column=0, sticky="ew", pady=(0, 6))
        self._tree_view_button = ttk.Button(
            self._pane_switch, command=lambda: self._show_workspace_pane("tree", focus=True),
        )
        self._editor_view_button = ttk.Button(
            self._pane_switch, command=lambda: self._show_workspace_pane("editor", focus=True),
        )
        _bind_workspace_label(self._tree_view_button, lambda: "Show file tree")
        _bind_workspace_label(self._editor_view_button, lambda: "Show editor")
        _wrap_controls(self._pane_switch, (self._tree_view_button, self._editor_view_button))

        self.panes = ttk.Frame(shell, style="Panel.TFrame")
        self.panes.grid(row=6, column=0, sticky="nsew", pady=(0, 6))
        self.panes.rowconfigure(0, weight=1)
        shell.rowconfigure(6, weight=1)
        tree_frame = self._tree_frame = ttk.Frame(self.panes, style="Raised.TFrame", padding=6)
        editor_frame = self._editor_frame = ttk.Frame(self.panes, style="Raised.TFrame", padding=6)
        self._narrow_layout = True
        self._visible_pane = "tree"
        self._pane_layout_key = None
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)
        editor_frame.rowconfigure(1, weight=1)
        editor_frame.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            tree_frame, columns=("select", "kind", "size", "modified"),
            show=("tree", "headings"), selectmode="extended",
            style="Workspace.Treeview",
        )
        self.tree.heading("select", text="Select")
        self.tree.heading("#0", text="Game / folder / file")
        self.tree.heading("kind", text="Type")
        self.tree.heading("size", text="Size")
        self.tree.heading("modified", text="Modified")
        self.tree.column("select", width=54, minwidth=48, stretch=False, anchor="center")
        self.tree.column("#0", width=250, minwidth=140, stretch=True)
        self.tree.column("kind", width=100, minwidth=75, stretch=False)
        self.tree.column("size", width=90, minwidth=65, stretch=False, anchor="e")
        self.tree.column("modified", width=150, minwidth=110, stretch=False)
        tree_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        tree_hscroll = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=tree_scroll.set, xscrollcommand=tree_hscroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll.grid(row=0, column=1, sticky="ns")
        tree_hscroll.grid(row=1, column=0, sticky="ew")
        _bind_workspace_focus(self.tree)
        self.tree.bind("<<TreeviewSelect>>", self._tree_selection_changed)
        for control in (refresh, apply, self.search_entry, self.tree,
                        self.scope_box, self.filter_box, self.sort_box):
            control.bind("<Escape>", self._escape_tree_refresh, add="+")
        self.tree.bind("<Double-1>", self._open_tree_row)
        self.tree.bind("<Button-3>", self._show_context_menu)
        self.tree.bind("<Shift-F10>", self._keyboard_context_menu)
        self.tree.bind("<Button-1>", self._tree_selection_click, add="+")
        self.tree.bind("<KeyPress>", self._tree_selection_key, add="+")
        ttk.Label(tree_frame, text="ACTIVE MODEL", style="Section.TLabel").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(7, 1),
        )
        ttk.Label(tree_frame, textvariable=self.active_model_var, wraplength=320,
                  justify="left", style="Muted.TLabel").grid(
            row=3, column=0, columnspan=2, sticky="ew", pady=(0, 5),
        )
        self._details_open = False
        self._details_toggle = ttk.Button(tree_frame, command=self._toggle_details)
        _bind_workspace_label(
            self._details_toggle, lambda: "Hide details" if self._details_open else "Show details",
        )
        self._details_toggle.grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 2))
        # OpenAI-Codex_SourceCode03: the recursive FocusIn binding must not make this
        # wrapper a Tab stop between the toggle and the focusable report.
        details_frame = ttk.Frame(tree_frame, style="Panel.TFrame", takefocus=False)
        self._details_frame = details_frame
        details_frame.grid(row=5, column=0, columnspan=2, sticky="nsew", pady=(0, 3))
        details_frame.rowconfigure(0, weight=1)
        details_frame.columnconfigure(0, weight=1)
        self.details_text = tk.Text(
            details_frame, height=7, wrap="word", state="disabled", takefocus=True,
        )
        details_scroll = ttk.Scrollbar(
            details_frame, orient="vertical", command=self.details_text.yview,
        )
        self.details_text.configure(yscrollcommand=details_scroll.set)
        self.details_text.grid(row=0, column=0, sticky="nsew")
        details_scroll.grid(row=0, column=1, sticky="ns")
        _bind_workspace_focus(self.details_text)
        self.details_text.bind("<KeyPress>", self._details_keypress)
        self.details_text.bind("<MouseWheel>", self._details_mousewheel)
        self.details_text.bind("<Button-4>", lambda _event: self._details_scroll(-1))
        self.details_text.bind("<Button-5>", lambda _event: self._details_scroll(1))
        self._set_details(self.details_var.get())
        details_frame.grid_remove()
        ttk.Label(
            tree_frame,
            text="Drop local JSON, JSONL, validated SQLite databases, learning ZIPs, or folders here to copy. Import file/folder remains available as a manual alternative.",
            wraplength=320, justify="left", style="Muted.TLabel",
        ).grid(row=6, column=0, columnspan=2, sticky="ew", pady=(2, 2))
        self._apply_workspace_panes()
        shell._workspace_layout = self._layout_workspace_panes
        shell._workspace_schedule_scroll()

        self.editor_path_var = tk.StringVar(value="Open a JSON or JSONL file from a selected root.")
        ttk.Label(editor_frame, textvariable=self.editor_path_var, style="Section.TLabel").grid(
            row=0, column=0, sticky="ew", pady=(0, 5),
        )
        self.editor_tabs = ttk.Notebook(editor_frame)
        self.editor_tabs.grid(row=1, column=0, sticky="nsew")
        self.editor_tabs.bind("<<NotebookTabChanged>>", self._editor_tab_changed)
        self._show_empty_editor()

        _fit_label(ttk.Label(shell, textvariable=self.status_var, justify="left")).grid(
            row=7, column=0, sticky="ew", pady=(0, 2),
        )
        _bind_workspace_focus(shell)

    def _toggle_more_actions(self):
        self._more_actions_open = not self._more_actions_open
        if self._more_actions_open:
            self._extra_actions.grid()
        else:
            self._extra_actions.grid_remove()
        self._more_actions_button._shadowplayer_refresh_choice_labels(language.current())
        self.shell._workspace_schedule_scroll()

    def _layout_workspace_panes(self, viewport_width):
        canvas = self.shell._workspace_scroll_canvas
        character_width = int(canvas.tk.call("font", "measure", "TkDefaultFont", "M"))
        self._narrow_layout = viewport_width < _workspace_split_threshold(character_width)
        self._apply_workspace_panes()

    def _apply_workspace_panes(self):
        key = (self._narrow_layout, self._visible_pane if self._narrow_layout else None)
        if key == self._pane_layout_key:
            return
        self._pane_layout_key = key
        self._tree_frame.grid_remove()
        self._editor_frame.grid_remove()
        if self._narrow_layout:
            self._pane_switch.grid()
            self.panes.columnconfigure(0, weight=1, uniform="")
            self.panes.columnconfigure(1, weight=0, uniform="")
            frame = self._tree_frame if self._visible_pane == "tree" else self._editor_frame
            frame.grid(row=0, column=0, columnspan=2, sticky="nsew")
            self._tree_view_button.configure(state="disabled" if self._visible_pane == "tree" else "normal")
            self._editor_view_button.configure(state="disabled" if self._visible_pane == "editor" else "normal")
        else:
            self._pane_switch.grid_remove()
            self.panes.columnconfigure(0, weight=38, uniform="workspace_panes")
            self.panes.columnconfigure(1, weight=62, uniform="workspace_panes")
            self._tree_frame.grid(row=0, column=0, columnspan=1, sticky="nsew")
            self._editor_frame.grid(row=0, column=1, columnspan=1, sticky="nsew")

    def _show_workspace_pane(self, pane, *, focus=False):
        if self._import_blocked():
            return
        if pane not in ("tree", "editor"):
            raise ValueError("Unknown workspace pane")
        self._visible_pane = pane
        if not hasattr(self, "_pane_layout_key"):
            return
        self._apply_workspace_panes()
        if focus:
            widget = self.tree if pane == "tree" else self.editor_tabs
            widget.focus_set()
            _reveal_workspace_control(widget)

    def _toggle_details(self):
        self._details_open = not self._details_open
        if self._details_open:
            self._details_frame.grid()
        else:
            self._details_frame.grid_remove()
        self._details_toggle._shadowplayer_refresh_choice_labels(language.current())
        shell = _workspace_shell(self._details_toggle)
        if shell is not None:
            shell._workspace_schedule_scroll()

    # OpenAI-Codex_SourceCode05: anchor keyboard actions to the actual focused row.
    def _keyboard_context_menu(self, _event=None):
        if not self._context_menu_allowed():
            return "break"
        iid = self.tree.focus()
        if iid not in self.path_by_iid or not self.tree.exists(iid):
            return "break"
        self.tree.see(iid)
        bounds = self.tree.bbox(iid)
        if not bounds:
            return "break"
        x, y, _width, height = bounds
        return self._post_context_menu(
            self.tree.winfo_rootx() + x,
            self.tree.winfo_rooty() + y + height // 2,
            target_iid=iid,
        )

    def _show_empty_editor(self):
        if self.editor_tabs.tabs():
            return
        frame = self.ttk.Frame(self.editor_tabs, style="Panel.TFrame", padding=16)
        self.ttk.Label(
            frame,
            text="Select a JSON or JSONL file to edit, or open a validated SQLite database as a table. Malformed text stays visible and can be saved after review. Learning ZIP files use the validated package loader.",
            wraplength=800, justify="left",
        ).pack(anchor="w")
        self.editor_tabs.add(frame, text="No file open")
        self.empty_tab_id = str(frame)
        self._empty_editor_frame = frame

    def _set_details(self, text):
        """Update the bounded read-only details view without changing workspace data."""
        self._invalidate_workspace_analysis()
        self._invalidate_zip_inspection()
        self._localized_details = ()
        self._write_details(text)

    def _set_localized_details(self, *messages):
        self._invalidate_workspace_analysis()
        self._invalidate_zip_inspection()
        self._localized_details = messages
        self._write_details("\n".join(_workspace_message(message) for message in messages))

    def _refresh_localized_details(self, code):
        messages = getattr(self, "_localized_details", ())
        if messages:
            text = "\n".join(_workspace_message(message, code) for message in messages)
            if self.details_var.get() != text:
                self._write_details(text, preserve_position=True)

    def _write_details(self, text, *, preserve_position=False):
        self.details_var.set(text)
        view = getattr(self, "details_text", None)
        if view is not None:
            if preserve_position:
                top = view.yview()[0]
                selection = view.tag_ranges("sel")
            view.configure(state="normal")
            view.delete("1.0", "end")
            view.insert("1.0", text)
            view.configure(state="disabled")
            if preserve_position:
                view.yview_moveto(top)
                if selection:
                    view.tag_add("sel", *selection)

    def _details_scroll(self, units):
        """Scroll the read-only details view by one line or page."""
        view = getattr(self, "details_text", None)
        if view is not None:
            view.yview_scroll(units, "units")
        return "break"

    def _details_mousewheel(self, event):
        """Translate platform mouse-wheel events to bounded text scrolling."""
        delta = getattr(event, "delta", 0)
        if delta:
            self._details_scroll(-1 if delta > 0 else 1)
        return "break"

    def _details_keypress(self, event):
        """Keep the report read-only while supporting keyboard navigation."""
        view = getattr(self, "details_text", None)
        if view is None:
            return "break"
        keysym = event.keysym
        if keysym in ("Up", "Down"):
            self._details_scroll(-1 if keysym == "Up" else 1)
        elif keysym in ("Prior", "Next"):
            self._details_scroll(-6 if keysym == "Prior" else 6)
        elif keysym == "Home":
            view.yview_moveto(0)
        elif keysym == "End":
            view.yview_moveto(1)
        elif event.state & 0x4 and keysym.lower() in ("c", "a"):
            return None
        elif keysym in ("Tab", "ISO_Left_Tab"):
            backwards = keysym == "ISO_Left_Tab" or bool(event.state & 0x1)
            focus_target = view.tk_focusPrev() if backwards else view.tk_focusNext()
            if focus_target is not None and focus_target is not view:
                focus_target.focus_set()
            return "break"
        return "break"

    def _remove_empty_editor(self):
        # OpenAI-Codex_SourceCode04: Destroy only the placeholder owned by this panel.
        empty = getattr(self, "empty_tab_id", None)
        frame = getattr(self, "_empty_editor_frame", None)
        self.empty_tab_id = None
        self._empty_editor_frame = None
        if empty and empty in self.editor_tabs.tabs():
            self.editor_tabs.forget(empty)
        if frame is not None and str(frame) == empty and frame.winfo_exists():
            frame.destroy()

    def _key(self, path):
        return os.path.normcase(str(path))

    def _selected_view(self):
        selected = self._selected_views()
        return selected[0] if selected else None

    def _selected_views(self):
        if self.selection_mode_var.get():
            # Selection mode uses checkboxes as the sole batch-target source.
            # Tree focus is independent and must never silently add an item.
            return tuple(
                view for view in self.path_by_iid.values()
                if view[1] != view[0]
                and (os.path.normcase(str(view[0])), os.path.normcase(str(view[1])))
                in self.checked_paths
            )
        iids = self.tree.selection()
        manual = getattr(self, "_manual_tree_selection", None)
        job = getattr(self, "_tree_refresh", None)
        if job is not None and job.root_switch is not None:
            manual = job.root_switch.previous
        if manual is not None and manual.paths is self.path_by_iid and manual.root == self.active_root:
            iids = manual.iids
        return tuple(self.path_by_iid[iid] for iid in iids if iid in self.path_by_iid)

    def _toggle_selection_mode(self):
        if self._import_blocked():
            return
        if self._root_switch_in_progress:
            self._update_controls()
            return
        if self.selection_mode_var.get():
            self._set_status("Select items mode is on. Use row checkboxes or Toggle selected row; batch actions stay within one root.")
        else:
            # OpenAI-Codex_SourceCode02: clear the published checks without scanning.
            self.cancel_tree_refresh()
            previous_checks = self.checked_paths.copy()
            self.checked_paths.clear()
            for iid, view in self.path_by_iid.items():
                key = (os.path.normcase(str(view[0])), os.path.normcase(str(view[1])))
                if key in previous_checks:
                    self._render_checkbox(iid, view)
            self._set_status("Select items mode is off; checked items were cleared from selection only.")
        self._update_controls()

    def _toggle_tree_checkbox(self, event):
        if self._import_blocked():
            return "break"
        if not self.selection_mode_var.get():
            return None
        iid = self.tree.identify_row(event.y)
        if not iid or self.tree.identify_column(event.x) != "#1":
            return None
        view = self.path_by_iid.get(iid)
        if view is None or view[1] == view[0]:
            return "break"
        self.tree.selection_set(iid)
        self.tree.focus(iid)
        key = (os.path.normcase(str(view[0])), os.path.normcase(str(view[1])))
        if key in self.checked_paths:
            self.checked_paths.remove(key)
        else:
            self.checked_paths.add(key)
        self._render_checkbox(iid, view)
        self._update_controls()
        return "break"

    def toggle_selected_for_batch(self):
        if self._import_blocked():
            return
        if not self.selection_mode_var.get():
            self._set_status("Turn on Select items before toggling a checkbox.")
            return
        selection = self.tree.selection()
        if not selection:
            self._set_status("Select a file or folder row, then use Toggle selected row.")
            return
        iid = selection[0]
        view = self.path_by_iid.get(iid)
        if view is None or view[1] == view[0]:
            self._set_status("Workspace roots cannot be included in batch selection.")
            return
        key = (os.path.normcase(str(view[0])), os.path.normcase(str(view[1])))
        if key in self.checked_paths:
            self.checked_paths.remove(key)
        else:
            self.checked_paths.add(key)
        self._render_checkbox(iid, view)
        self._update_controls()

    def _render_checkbox(self, iid, view):
        self._invalidate_zip_inspection()
        values = list(self.tree.item(iid, "values"))
        key = (os.path.normcase(str(view[0])), os.path.normcase(str(view[1])))
        values[0] = "[x]" if key in self.checked_paths else "[ ]"
        self.tree.item(iid, values=tuple(values))

    def _batch_selection(self):
        selected = self._selected_views()
        if len(selected) < 2:
            raise workspace.WorkspaceError("Select at least two files or folders for a batch action")
        roots = {item[0] for item in selected}
        if len(roots) != 1:
            raise workspace.WorkspaceError("Batch actions require items from one selected root")
        root = selected[0][0]
        paths = tuple(item[1] for item in selected)
        if any(path == root for path in paths):
            raise workspace.WorkspaceError("A workspace root cannot be included in a batch action")
        for path in paths:
            if any(parent in paths for parent in path.parents if parent != root):
                raise workspace.WorkspaceError("Select a folder or its children, not both")
        return root, paths

    def _target_folder(self):
        selected = self._selected_view()
        if selected is None:
            return self.active_root
        root, path, is_directory = selected
        return path if is_directory else path.parent

    def _selected_root_and_entry(self):
        selected = self._selected_view()
        if selected is None:
            if self.active_root is None:
                raise workspace.WorkspaceError("Add or select a workspace folder first")
            return self.active_root, self.active_root, True
        return selected

    def _set_active_root(self, root):
        context = getattr(self, "_import_context", None)
        if context is not None and root != context.root:
            context.invalid = True
            return
        if root != getattr(self, "active_root", None):
            self.cancel_tree_refresh()
            self._invalidate_zip_inspection()
        self._publish_active_root(root)
        self._update_controls()

    def _publish_active_root(self, root):
        if root != self.active_root:
            self._invalidate_workspace_analysis()
        self.active_root = root
        self.path_var.set(str(root) if root else "No workspace selected")

    @staticmethod
    def _paths_overlap(left, right):
        return workspace._inside(left, right) or workspace._inside(right, left)

    def _root_display_label(self, root):
        """Show the shortest parent suffix that distinguishes same-named games."""
        name = root.name or "Workspace"
        same_name = [candidate for candidate in self.roots
                     if (candidate.name or "Workspace").casefold() == name.casefold()]
        if len(same_name) <= 1:
            return name
        parent_parts = tuple(part.casefold() for part in root.parent.parts)
        for depth in range(1, len(parent_parts) + 1):
            suffix = parent_parts[-depth:]
            label = " / ".join(suffix)
            matches = 0
            for candidate in same_name:
                candidate_parts = tuple(part.casefold() for part in candidate.parent.parts)
                candidate_suffix = candidate_parts[-depth:]
                if candidate_suffix == suffix:
                    matches += 1
            if matches == 1:
                return f"{name} — {label}"
        anchor = root.anchor.rstrip("\\/")
        return f"{name} — {anchor}"

    def _refresh_root_labels(self):
        for panel in tuple(self.database_panels.values()):
            panel.refresh_game_label()
        for view in tuple(self.step_views.values()):
            view.refresh_game_label()

    def _remember_game_id(self, root):
        store = self._workspace_store()
        canonical = workspace.normalize_root(root)
        game_id = store.game_identity(canonical)
        self.game_ids_by_root[self._key(canonical)] = game_id
        return game_id

    def _workspace_store(self):
        from shadowplayer_worker.workspace import learning_workspace_store
        return learning_workspace_store

    def _register_current_root(self, root):
        canonical = workspace.normalize_root(root)
        if canonical not in self.roots:
            raise workspace.WorkspaceConflict("The selected game folder is no longer connected")
        other_roots = tuple(item for item in self.roots if item != canonical)
        store = self._workspace_store()
        registered = store.register_game_root(canonical, registered=other_roots)
        self.game_ids_by_root[self._key(canonical)] = store.game_identity(canonical)
        return registered

    def _steps_api(self):
        from shadowplayer_worker.workspace import learning_workspace_steps
        if self.step_history is None:
            self.step_history = learning_workspace_steps.StepHistory()
        return learning_workspace_steps

    def _record_step(self, action, root, target, before, after, scope="saved", count=None):
        try:
            self._register_current_root(root)
            steps = self._steps_api()
            game_id = self._workspace_store().game_identity(root)
            # OpenAI-Codex_SourceCode04: notify only the other open view whose Step was evicted.
            eviction = self.step_history.next_eviction
            result = self.step_history.record(
                game_id, action, target, before=before, after=after,
                scope=scope, count=count,
            )
            if result is not None:
                if eviction is not None and eviction[0] != game_id:
                    evicted_view = self.step_views.get(eviction[0])
                    if evicted_view is not None:
                        evicted_view.discard_evicted(eviction[1])
                if game_id in self.step_views:
                    self.step_views[game_id].refresh()
            return result
        except Exception as error:
            # History is optional in-memory feedback and cannot invalidate a completed file operation.
            self._pending_step_warning = (
                "The data operation completed, but its in-memory Step could not be recorded. "
                f"{error}"
            )
            self.status_var.set(self._pending_step_warning)
            return None

    def _record_paths_step(self, action, root, changes, *, count=None, target="."):
        steps = self._steps_api()
        before, after = steps.path_snapshots(tuple(changes))
        return self._record_step(
            action, root, target, before, after, scope="saved", count=count,
        )

    def _database_panel_for_tab(self, tab):
        return next((panel for panel in self.database_panels.values() if panel.tab == tab), None)

    def _steps_view_for_tab(self, tab):
        return next((view for view in self.step_views.values() if view.tab == tab), None)

    def _assert_root_can_be_connected(self, root):
        for existing in self.roots:
            if self._paths_overlap(existing, root):
                raise workspace.WorkspaceError(
                    "Game folders cannot be the same folder or parent and child folders. "
                    "Close the overlapping workspace first."
                )

    def _assert_import_sources_are_not_other_games(self, root, sources):
        """Check SQLite import sources against the currently connected game folders."""
        canonical = workspace.normalize_root(root)
        other_roots = tuple(other for other in self.roots if other != canonical)
        _assert_import_sources_outside_other_games(sources, other_roots)

    def _assert_transfer_context(self, root, folder, selected=None):
        canonical = workspace.normalize_root(root)
        if canonical not in self.roots or self.active_root != canonical:
            raise workspace.WorkspaceConflict(
                "The selected game folder changed during transfer confirmation."
            )
        target = workspace.resolve_in_root(canonical, folder)
        if target != Path(folder):
            raise workspace.WorkspaceConflict("The selected transfer folder changed")
        if self._target_folder() != target:
            raise workspace.WorkspaceConflict("The selected destination folder changed during confirmation")
        if selected is not None and self._selected_views() != selected:
            raise workspace.WorkspaceConflict("The selected items changed during transfer confirmation")
        self._register_current_root(canonical)
        return canonical, target

    @staticmethod
    def _step_path(root, path):
        candidate = Path(path)
        try:
            return candidate.relative_to(root).as_posix()
        except ValueError:
            return str(candidate)

    def _assert_export_destination_is_not_other_game(self, root, destination, *, directory=False):
        if directory:
            candidate = workspace._external_directory(destination)
        else:
            workspace._reject_nonlocal_path(destination)
            raw = Path(destination).expanduser()
            if not raw.is_absolute() or not raw.name:
                raise workspace.WorkspaceError("Choose an absolute local export file path")
            parent = workspace._external_directory(raw.parent)
            candidate = parent / raw.name
        canonical_root = workspace.normalize_root(root)
        for other in self.roots:
            if other != canonical_root and workspace._inside(other, candidate):
                raise workspace.WorkspaceError(
                    "Exports cannot be written inside another open game folder. "
                    "Choose a separate external backup location."
                )

    def _open_tree_row(self, event):
        manual = getattr(self, "_manual_tree_selection", None)
        if manual is not None:
            self._finish_manual_tree_selection(manual)
        if self.tree.identify_row(event.y) in self.tree.selection():
            self.open_selected()

    def _tree_selection_click(self, event):
        if self._root_switch_in_progress:
            return "break"
        result = self._toggle_tree_checkbox(event)
        if result != "break" and self.tree.identify_row(event.y):
            self._arm_manual_tree_selection(event)
        return result

    def _tree_selection_key(self, event):
        if event.keysym not in ("Up", "Down", "Left", "Right", "Home", "End", "Prior", "Next", "space"):
            return None
        if self._root_switch_in_progress:
            return "break"
        self._arm_manual_tree_selection(event)

    def _arm_manual_tree_selection(self, event):
        if (event.widget is not self.tree or self.import_in_progress or self._confirming_pending_changes
                or self.scope_var.get() != "Current root" or self.selection_mode_var.get()
                or self.tree.grab_current() is not None
                or getattr(self, "_manual_tree_selection", None) is not None):
            return
        manual = _ManualTreeSelection(self)
        self._manual_tree_selection = manual
        def settle():
            manual.timer = None
            self._finish_manual_tree_selection(manual)

        try:
            # Read the actual selection after Tk's class binding handles the input.
            manual.timer = self.tree.after_idle(settle)
        except self.tk.TclError:
            self._manual_tree_selection = None

    def _release_manual_tree_selection(self, manual):
        if getattr(self, "_manual_tree_selection", None) is not manual:
            return False
        self._manual_tree_selection = None
        if manual.timer is not None:
            try:
                manual.tree.after_cancel(manual.timer)
            except self.tk.TclError:
                pass
        return True

    def _restore_manual_tree_selection(self, manual):
        tree = manual.tree
        if (self.tree is tree and tree.winfo_exists() and self.path_by_iid is manual.paths
                and self.active_root == manual.root):
            if tuple(tree.selection()) != manual.iids:
                tree.selection_set(*manual.iids)
            if tree.focus() != manual.focus:
                tree.focus(manual.focus)

    def _finish_manual_tree_selection(self, manual):
        if not self._release_manual_tree_selection(manual):
            return
        tree = manual.tree
        if (tree is not self.tree or not tree.winfo_exists() or self.path_by_iid is not manual.paths
                or manual.root != self.active_root):
            return
        views = tuple(manual.paths[iid] for iid in tree.selection() if iid in manual.paths)
        if not views or views[0][0] == self.active_root:
            self._tree_selection_changed()
            return
        target_root = views[0][0]
        focus = manual.paths.get(tree.focus())
        self._restore_manual_tree_selection(manual)
        if (self.scope_var.get() != "Current root" or self.selection_mode_var.get()
                or target_root not in self.roots or tree.grab_current() is not None):
            return
        if self.tree_refresh_in_progress:
            self.cancel_tree_refresh()
            return
        self._start_tree_refresh(_WorkspaceRootSwitch(
            manual, target_root, tuple(view for view in views if view[0] == target_root),
            focus if focus is not None and focus[0] == target_root else None,
            self.editor_tabs.select(),
        ))

    def _tree_selection_changed(self, _event=None):
        manual = getattr(self, "_manual_tree_selection", None)
        if manual is not None:
            if _event is not None:
                self._finish_manual_tree_selection(manual)
                return
            self._release_manual_tree_selection(manual)
        if self._root_switch_in_progress:
            return
        context = getattr(self, "_import_context", None)
        if context is not None:
            context.current(self)
            return
        views = self._selected_views()
        selected = views[0] if views else None
        if selected is None:
            self._set_details("Select Analyze data to summarize this root, or Inspect / verify to check a selected file or model ZIP.")
            self._update_controls()
            return
        selected_root = selected[0]
        root_changed = selected_root != self.active_root
        self._set_active_root(selected_root)
        if root_changed and self.scope_var.get() == "Current root":
            self.refresh_tree(select_root=selected_root)
        self._describe_tree_selection(views)

    def _describe_tree_selection(self, views):
        selected_root = views[0][0]
        selected = views[0]
        if len(views) > 1:
            self._set_details(language.text(
                "{0} selected · batch move, export, and recoverable delete require one root and non-overlapping paths."
            ).format(len(views)))
        elif selected[1] == selected_root:
            if self._key(selected_root) in self._unreadable_root_keys:
                self._set_details(_workspace_label("This workspace folder could not be read. Refresh to try again."))
            else:
                self._set_details("Workspace root selected. Choose Analyze data for bounded read-only statistics.")
        elif selected[2]:
            self._set_localized_details((
                "Folder selected: {0}. Folder transfers validate every nested path and refuse links, secrets, unsupported files, and overwrites.",
                selected[1].name,
            ))
        elif selected[1].suffix.casefold() == ".zip":
            self._set_details("Learning ZIP selected. Choose Inspect / verify to validate its contents and view the model metadata without loading it.")
        elif selected[1].suffix.casefold() == ".sqlite3":
            self._set_details("SQLite learning database selected. Open it for a validated paginated table, or Inspect / verify for a read-only integrity summary.")
        else:
            self._set_localized_details((
                "{0} selected. Choose Inspect / verify to check its current bytes and syntax.",
                selected[1].suffix.lstrip(".").upper(),
            ))

    def _context_menu_allowed(self):
        if self._root_switch_in_progress or self._import_blocked():
            return False
        if not self.selection_mode_var.get():
            return True
        self._set_status(
            "Select items mode uses checked rows with the visible batch buttons; context actions are paused to avoid acting on a different focused row."
        )
        return False

    def _show_context_menu(self, event):
        if not self._context_menu_allowed():
            return "break"
        iid = self.tree.identify_row(event.y)
        selected = self.tree.selection()
        if not iid:
            if selected:
                self.tree.selection_remove(*selected)
            self._tree_selection_changed()
            return "break"

        if len(selected) > 1 and iid in selected:
            return self._post_context_menu(event.x_root, event.y_root, target_iid=iid)

        self.tree.selection_set(iid)
        self.tree.focus(iid)
        self._tree_selection_changed()
        if not self.tree.exists(iid):
            return "break"

        return self._post_context_menu(event.x_root, event.y_root)

    # OpenAI-Codex_SourceCode02: Both deferred menu paths keep the selection until a command is chosen.
    # OpenAI-Codex_SourceCode04: Dispose each native menu after dismissal and command dispatch.
    def _post_context_menu(self, x_root, y_root, *, target_iid=None):
        target = None
        if target_iid is not None:
            target = self.path_by_iid.get(target_iid)
            if target is None or not self.tree.exists(target_iid):
                return "break"
        selection = self.tree.selection() if target is not None else ()
        focus = self.tree.focus() if target is not None else None
        active_root = self.active_root if target is not None else None
        has_doc = target is not None and self._current_state() is not None
        tree = self.tree
        previous = getattr(self, "_context_menu_widget", None)
        if previous is not None:
            previous.destroy()
        menu = self.tk.Menu(tree, tearoff=0)
        self.context_menu = self._context_menu_widget = menu
        posting = True
        disposal_requested = destroyed = False
        pending = None

        def dispose_when_idle():
            nonlocal pending
            pending = None
            if not destroyed:
                menu.destroy()

        def request_disposal():
            nonlocal disposal_requested, pending
            disposal_requested = True
            # Native Windows popup can still be dispatching its selected command.
            if not posting and not destroyed and pending is None:
                pending = tree.after_idle(dispose_when_idle)

        def on_unmap(event):
            if event.widget is menu:
                request_disposal()

        def on_destroy(event):
            nonlocal destroyed, pending
            if event.widget is not menu:
                return
            destroyed = True
            if self.context_menu is menu:
                self.context_menu = None
            if self._context_menu_widget is menu:
                self._context_menu_widget = None
            token, pending = pending, None
            if token is not None:
                try:
                    tree.after_cancel(token)
                except self.tk.TclError:
                    pass

        def invoke(button):
            if destroyed or self.context_menu is not menu:
                return
            request_disposal()
            if target is None:
                self.context_menu = None
                return button.invoke()
            return self._invoke_deferred_context_action(
                menu, button, target_iid, target, selection, focus, active_root,
            )

        try:
            menu.bind("<Destroy>", on_destroy, add="+")
            menu.bind("<Unmap>", on_unmap, add="+")
            groups = (
                ("Open selected",),
                ("New JSON/JSONL…", "New folder…"),
                ("Rename…", "Move…"),
                ("Import file…", "Import folder…", "Export file…", "Export folder…"),
                ("Delete to recovery…", "Undo delete"),
            )
            for group_index, labels in enumerate(groups):
                if group_index:
                    menu.add_separator()
                for label in labels:
                    button = self.action_buttons[label]
                    if target is None:
                        state = button.cget("state")
                    else:
                        state = "normal" if self.buttons[button](target[0], has_doc, target) else "disabled"
                    menu.add_command(label=label, command=lambda button=button: invoke(button), state=state)
            try:
                menu.tk_popup(x_root, y_root)
            finally:
                posting = False
                if not destroyed:
                    menu.grab_release()
            if not destroyed and (disposal_requested or not menu.winfo_ismapped()):
                request_disposal()
        except Exception:
            if not destroyed:
                try:
                    menu.destroy()
                except self.tk.TclError:
                    pass
            raise
        return "break"

    def _invoke_deferred_context_action(self, menu, button, iid, target, selection, focus, active_root):
        def current():
            return (self.context_menu is menu and not self.import_in_progress
                    and not self.selection_mode_var.get() and self.active_root == active_root
                    and self.tree.focus() == focus and self.tree.selection() == selection
                    and self.path_by_iid.get(iid) is target and self.tree.exists(iid))

        if not current() or not self.buttons[button](target[0], self._current_state() is not None, target):
            return
        if not current():
            return
        self.context_menu = None
        self.tree.selection_set(iid)
        self.tree.focus(iid)
        self._tree_selection_changed()
        if (self.tree.selection() == (iid,) and self.path_by_iid.get(iid) == target
                and self.tree.focus() == iid and self.active_root == target[0]
                and not self.import_in_progress and not self.selection_mode_var.get()):
            button.invoke()

    # OpenAI-Codex_SourceCode03: Bind only existing, registered editor views.
    def _workspace_editor_binding(self, tab):
        if not tab or tab not in self.editor_tabs.tabs():
            return None
        state = self.states_by_tab.get(tab)
        if state is not None:
            document = state["document"]
            if (document.root not in self.roots
                    or self.documents.get(self._key(document.path)) is not state):
                return None
            return _WorkspaceEditorBinding(
                tab, document.root, document.path, "text", state, document, state.get("draft_revision", 0),
            )
        panel = self._database_panel_for_tab(tab)
        if panel is not None and panel.root in self.roots:
            return _WorkspaceEditorBinding(tab, panel.root, panel.path, "database", panel, panel.document, 0)
        view = self._steps_view_for_tab(tab)
        if view is not None and view.root in self.roots:
            return _WorkspaceEditorBinding(tab, view.root, None, "steps", view, None, 0)
        return None

    @staticmethod
    def _same_workspace_editor_view(left, right):
        return (
            left is not None and right is not None
            and (left.tab, left.root, left.path, left.kind) == (right.tab, right.root, right.path, right.kind)
            and left.owner is right.owner and left.document is right.document
        )

    def _same_workspace_editor_binding(self, left, right):
        return self._same_workspace_editor_view(left, right) and left.revision == right.revision

    @staticmethod
    def _workspace_editor_row(binding):
        return binding.owner._row_form_snapshot() if binding.kind == "database" else None

    def _workspace_editor_switch_current(self, switch, *, exact=False):
        source, target = switch.source, switch.target
        if (self.active_root != source.root or self._last_editor_tab != source.tab
                or self.editor_tabs.select() != source.tab
                or not self._same_workspace_editor_binding(source, self._workspace_editor_binding(source.tab))
                or not self._same_workspace_editor_binding(target, self._workspace_editor_binding(target.tab))):
            return False
        if exact:
            for binding, text in ((source, switch.source_text), (target, switch.target_text)):
                if binding.kind == "text" and self._editor_text(binding.owner) != text:
                    return False
            for binding, saved in ((source, switch.source_row), (target, switch.target_row)):
                if binding.kind == "database":
                    current = self._workspace_editor_row(binding)
                    # An absent form is itself a snapshot, including (None, None).
                    if (saved is None or current is None or current[0] is not saved[0]
                            or current[1] != saved[1]):
                        return False
        return True

    def _select_workspace_editor_silently(self, tab):
        previous = self._tab_switching
        try:
            if tab not in self.editor_tabs.tabs():
                return False
            self._tab_switching = True
            self.editor_tabs.select(tab)
            return self.editor_tabs.select() == tab
        except self.tk.TclError:
            return False
        finally:
            self._tab_switching = previous

    def _select_programmatic_editor(self, tab):
        # Existing open/create paths retain their original selection behavior.
        tab = str(tab)
        if self.editor_tabs.select() != tab:
            self._programmatic_editor_tab = tab
        try:
            self.editor_tabs.select(tab)
        except Exception:
            self._programmatic_editor_tab = None
            raise

    def _workspace_editor_restore_guard(self, source, target):
        # OpenAI-Codex_SourceCode03: restoring the view must not require an unchanged draft.
        notebook, root = self.editor_tabs, self.active_root

        def current():
            return (
                self.editor_tabs is notebook and self.active_root == root
                and self._last_editor_tab == source.tab and notebook.select() == target.tab
                and self._same_workspace_editor_view(source, self._workspace_editor_binding(source.tab))
                and self._same_workspace_editor_view(target, self._workspace_editor_binding(target.tab))
            )

        return current

    def _confirm_workspace_editor_switch(self, source, target):
        def confirm(confirmation):
            def current():
                return (
                    confirmation.current() and self._last_editor_tab == source.tab
                    and self.editor_tabs.select() == target.tab
                    and self._same_workspace_editor_binding(source, self._workspace_editor_binding(source.tab))
                    and self._same_workspace_editor_binding(target, self._workspace_editor_binding(target.tab))
                )

            if not current():
                return False
            if source.kind != "text" or not self._is_dirty(source.owner):
                return current()
            answer = self.messagebox.askyesnocancel(
                "Unsaved learning data",
                "Switch editor tabs? Yes saves this file; No keeps its unsaved draft in the current tab; Cancel stays here.",
                parent=self._parent(), default="cancel",
            )
            if (answer is not True and answer is not False) or not current():
                return False
            if answer is True:
                key = self._key(source.path)
                state, document, editor, tab, text = confirmation.text_drafts[key]
                if not self._save_state(state, before_commit=current):
                    return False
                saved = state["document"]
                if (saved.path != document.path or saved.root != document.root
                        or workspace.normalize_newlines(saved.text) != workspace.normalize_newlines(text)):
                    return confirmation.changed()
                confirmation.text_drafts[key] = (state, saved, editor, tab, text)
                source_after_save = self._workspace_editor_binding(source.tab)
                if source_after_save is None or source_after_save.owner is not source.owner:
                    return False
                return (
                    confirmation.current()
                    and self._same_workspace_editor_binding(target, self._workspace_editor_binding(target.tab))
                )
            return current()

        return self._run_draft_action(confirm)

    def _start_workspace_editor_switch(self, previous_tab, selected_tab):
        if (not previous_tab or previous_tab == selected_tab or self.scope_var.get() != "Current root"):
            return False
        source = self._workspace_editor_binding(previous_tab)
        target = self._workspace_editor_binding(selected_tab)
        if source is None or target is None or source.root != self.active_root or source.root == target.root:
            return False

        selection_current = self._workspace_editor_restore_guard(source, target)

        def restore_if_owned():
            try:
                if selection_current():
                    self._select_workspace_editor_silently(previous_tab)
            except self.tk.TclError:
                pass  # The notebook was destroyed during confirmation.

        if self.tree_refresh_in_progress:
            self.cancel_tree_refresh()
            restore_if_owned()
            return True
        if not self._confirm_workspace_editor_switch(source, target):
            restore_if_owned()
            return True

        # A successful save may replace the source document before the switch starts.
        try:
            source_after = self._workspace_editor_binding(previous_tab)
            valid = (
                source_after is not None and source_after.owner is source.owner
                and self._same_workspace_editor_binding(target, self._workspace_editor_binding(selected_tab))
                and self.active_root == source.root and self._last_editor_tab == previous_tab
                and self.editor_tabs.select() == selected_tab
            )
        except self.tk.TclError:
            return True
        if not valid:
            restore_if_owned()
            return True
        source = source_after
        if not self._select_workspace_editor_silently(previous_tab):
            return True
        switch = _WorkspaceEditorSwitch(
            source, target, self._editor_text(source.owner) if source.kind == "text" else None,
            self._workspace_editor_row(source), self._workspace_editor_row(target),
            self._editor_text(target.owner) if target.kind == "text" else None,
        )
        if not self._workspace_editor_switch_current(switch, exact=True):
            return True
        view = (target.root, target.path, False) if target.path is not None else (target.root, target.root, True)
        root_switch = _WorkspaceRootSwitch(
            _ManualTreeSelection(self), target.root, (view,), view, previous_tab, switch,
        )
        self._start_tree_refresh(root_switch)
        return True

    def _editor_tab_changed(self, _event=None):
        menu = getattr(self, "_editor_context_menu_widget", None)
        if menu is not None:
            state = self._current_state()
            if state is None or menu.master is not state["editor"]:
                self._dismiss_editor_context_menu()
        context = getattr(self, "_import_context", None)
        if context is not None:
            if self.editor_tabs.select() != context.tab:
                context.invalid = True
                if context.tab in self.editor_tabs.tabs():
                    self.editor_tabs.select(context.tab)
            return
        self._invalidate_zip_inspection()
        shell = _workspace_shell(self.editor_tabs)
        if shell is not None:
            shell._workspace_schedule_scroll()
        if self._tab_switching:
            return
        selected_tab = self.editor_tabs.select()
        previous_tab = self._last_editor_tab
        programmatic_tab = getattr(self, "_programmatic_editor_tab", None)
        self._programmatic_editor_tab = None
        if self._root_switch_in_progress:
            root_switch = self._tree_refresh.root_switch
            original_tab = root_switch.editor_tab
            if selected_tab != original_tab and original_tab in self.editor_tabs.tabs():
                if root_switch.editor_switch is not None:
                    self.cancel_tree_refresh()
                    self._select_workspace_editor_silently(original_tab)
                else:
                    self._restore_editor_tab(original_tab)
            return
        if programmatic_tab != selected_tab and self._start_workspace_editor_switch(previous_tab, selected_tab):
            return
        previous_state = self.states_by_tab.get(previous_tab)
        if (selected_tab != previous_tab and previous_state is not None
                and self._is_dirty(previous_state)):
            source = self._workspace_editor_binding(previous_tab)
            target = self._workspace_editor_binding(selected_tab)
            if source is None or source.owner is not previous_state or target is None:
                return
            selection_current = self._workspace_editor_restore_guard(source, target)
            if not self._confirm_workspace_editor_switch(source, target):
                # A stale dialog must neither save nor take over a later selection.
                try:
                    if selection_current():
                        self._select_workspace_editor_silently(previous_tab)
                except self.tk.TclError:
                    pass  # The notebook was destroyed during confirmation.
                return
        self._last_editor_tab = selected_tab
        state = self._current_state()
        database_panel = self._database_panel_for_tab(selected_tab)
        steps_view = self._steps_view_for_tab(selected_tab)
        if state:
            document = state["document"]
            self.editor_path_var.set(
                f"{self._root_display_label(document.root)} · "
                f"{document.path.relative_to(document.root).as_posix()}"
            )
            root_changed = state["document"].root != self.active_root
            self._set_active_root(state["document"].root)
            if root_changed and self.scope_var.get() == "Current root":
                self.refresh_tree(select_root=state["document"].root)
                for iid, entry in self.path_by_iid.items():
                    if entry[0] == state["document"].root and entry[1] == state["document"].path:
                        self.tree.selection_set(iid)
                        self.tree.see(iid)
                        break
        elif database_panel is not None:
            self.editor_path_var.set(
                f"{self._root_display_label(database_panel.root)} · "
                f"{database_panel.path.relative_to(database_panel.root).as_posix()}"
            )
            root_changed = database_panel.root != self.active_root
            self._set_active_root(database_panel.root)
            # OpenAI-Codex_SourceCode03: keep Current root aligned with the active editor.
            if root_changed and self.scope_var.get() == "Current root":
                self.refresh_tree(select_root=database_panel.root)
                for iid, entry in self.path_by_iid.items():
                    if entry[0] == database_panel.root and entry[1] == database_panel.path:
                        self.tree.selection_set(iid)
                        self.tree.see(iid)
                        break
        elif steps_view is not None:
            self.editor_path_var.set(f"Steps · {self._root_display_label(steps_view.root)}")
            root_changed = steps_view.root != self.active_root
            self._set_active_root(steps_view.root)
            if root_changed and self.scope_var.get() == "Current root":
                self.refresh_tree(select_root=steps_view.root)
        elif not self.documents:
            self.editor_path_var.set("Open JSON, JSONL, or SQLite data from a selected game folder.")
        self._update_controls()

    def _restore_editor_tab(self, tab):
        self._tab_switching = True
        try:
            if tab in self.editor_tabs.tabs():
                self.editor_tabs.select(tab)
        finally:
            self._tab_switching = False
        self._last_editor_tab = tab
        self._editor_tab_changed()

    def _current_state(self):
        selected = self.editor_tabs.select()
        return self.states_by_tab.get(selected)

    def _update_controls(self):
        if self._root_switch_in_progress or getattr(self, "_import_context", None) is not None:
            job = getattr(self, "_tree_refresh", None)
            state = self._current_state() if (
                self._root_switch_in_progress and job.invalid
                and getattr(self, "_import_context", None) is None
            ) else None
            can_save = self._can_save_cancelled_root_switch(state)
            save_button = getattr(self, "action_buttons", {}).get("Save")
            for button in getattr(self, "buttons", {}):
                button.configure(state="normal" if can_save and button is save_button else "disabled")
            for name in ("batch_button", "toggle_row_button"):
                button = getattr(self, name, None)
                if button is not None:
                    button.configure(state="disabled")
            return
        root_path = self.active_root
        state = self._current_state()
        has_doc = state is not None
        enabled = "normal"
        disabled = "disabled"
        selected_views = self._selected_views()
        selected = selected_views[0] if selected_views else None
        for button, ready in getattr(self, "buttons", {}).items():
            button.configure(state=enabled if ready(root_path, has_doc, selected) else disabled)
        if len(selected_views) > 1:
            for label in ("Open selected", "Rename…", "Export file…", "Export folder…"):
                button = getattr(self, "action_buttons", {}).get(label)
                if button is not None:
                    button.configure(state=disabled)
        batch_enabled = self._batch_selection_ready(selected_views)
        if hasattr(self, "batch_button"):
            self.batch_button.configure(state=enabled if batch_enabled else disabled)
        if hasattr(self, "batch_menu"):
            for index in range(3):
                self.batch_menu.entryconfigure(index, state=enabled if batch_enabled else disabled)
        if hasattr(self, "toggle_row_button"):
            self.toggle_row_button.configure(
                state=enabled if self.selection_mode_var.get() and bool(self.tree.selection()) else disabled,
            )
        if has_doc:
            document = state["document"]
            self.editor_path_var.set(
                f"{self._root_display_label(document.root)} · "
                f"{document.path.relative_to(document.root).as_posix()}"
            )
        else:
            selected_tab = self.editor_tabs.select()
            database_panel = self._database_panel_for_tab(selected_tab)
            steps_view = self._steps_view_for_tab(selected_tab)
            if database_panel is not None:
                self.editor_path_var.set(
                    f"{self._root_display_label(database_panel.root)} · "
                    f"{database_panel.path.relative_to(database_panel.root).as_posix()}"
                )
            elif steps_view is not None:
                self.editor_path_var.set(f"Steps · {self._root_display_label(steps_view.root)}")
        if root_path is None:
            self.action_hint_var.set("Add or select an explicitly chosen workspace root.")
        elif len(selected_views) > 1:
            self.action_hint_var.set(
                language.text(
                    "{0} selected · batch move, export, and recoverable delete require one root and non-overlapping paths."
                ).format(len(selected_views))
            )
        elif selected is None:
            self.action_hint_var.set(
                "New/Import apply to this root; select JSON, JSONL, SQLite, ZIP, or a folder for other file actions."
            )
        elif selected[1] == root_path:
            self.action_hint_var.set(
                "Root selected. New/Import apply here; select a nested item to Rename/Move/Delete/Export."
            )
        else:
            self.action_hint_var.set("File changes are backed up; external edits and name conflicts are never overwritten.")

    def _batch_selection_ready(self, selected):
        if len(selected) < 2 or len({item[0] for item in selected}) != 1:
            return False
        root = selected[0][0]
        paths = tuple(item[1] for item in selected)
        if any(path == root for path in paths):
            return False
        return not any(
            parent in paths
            for path in paths
            for parent in path.parents
            if parent != root
        )

    def _has_undo(self, root):
        if root is None:
            return False
        try:
            return workspace.has_recoverable_deletions(root)
        except (OSError, ValueError):
            return False

    def add_root_dialog(self):
        if not self._before_file_dialog():
            return
        path = self.filedialog.askdirectory(title="Select a local game or learning-data folder", mustexist=True)
        if not path:
            return
        try:
            root = workspace.normalize_root(path)
            if root in self.roots:
                self._set_active_root(root)
                self.refresh_tree(select_root=root)
                self._set_status("This game folder is already connected for this session; no change was made.")
                return
            self._assert_root_can_be_connected(root)
            root = self._workspace_store().register_game_root(
                root, registered=tuple(self.roots),
            )
        except (OSError, ValueError) as error:
            self._set_status(str(error))
            return
        self.roots.append(root)
        self._remember_game_id(root)
        self._refresh_root_labels()
        self._set_active_root(root)
        self.refresh_tree(select_root=root)
        self._set_status(language.text("Connected {0} for this session only.").format(
            self._root_display_label(root),
        ))

    def create_game_root_dialog(self):
        if not self._before_file_dialog():
            return
        parent = self.filedialog.askdirectory(
            title="Choose a parent folder for the new game-data folder", mustexist=True,
        )
        if not parent:
            return
        name = self.simpledialog.askstring(
            "Create game folder", "Enter a short game-data folder name:",
            parent=self._parent(),
        )
        if name is None:
            self._set_status("Game-folder creation cancelled; no folder was created.")
            return
        try:
            root = self._workspace_store().create_game_root(
                parent, name, registered=tuple(self.roots),
            )
        except (OSError, ValueError) as error:
            self._set_status(f"Game folder was not created. {error}")
            return
        self.roots.append(root)
        self._remember_game_id(root)
        self._refresh_root_labels()
        self._set_active_root(root)
        self.refresh_tree(select_root=root)
        steps = self._steps_api()
        before, after = steps.path_snapshots(((None, "."),))
        self._record_step("create_game_folder", root, ".", before, after, scope="saved", count=1)
        self._set_status(language.text("Created and connected {0} for this session.").format(
            self._root_display_label(root),
        ))

    def close_root(self):
        if self.active_root is not None:
            self._run_draft_action(self._close_current_root)

    def _close_current_root(self, confirmation):
        root = self.active_root
        states = tuple(state for state in self.documents.values() if state["document"].root == root)
        panels = tuple(panel for panel in self.database_panels.values() if panel.root == root)
        if not confirmation.resolve(states, panels, "Close this selected root?"):
            return
        for state in states:
            self._close_state_now(state)
        for panel in panels:
            panel.close()
        root_key = self._key(root)
        game_id = self.game_ids_by_root.get(root_key)
        if game_id is None:
            game_id = next(
                (view.game_id for view in self.step_views.values() if view.root == root),
                None,
            )
        if game_id is None and root.is_dir():
            game_id = self._remember_game_id(root)
        view = self.step_views.get(game_id)
        if view is not None:
            view.close()
        if self.step_history is not None and game_id is not None:
            self.step_history.close_game(game_id)
        self.roots.remove(root)
        self.game_ids_by_root.pop(root_key, None)
        self._refresh_root_labels()
        root_key = os.path.normcase(str(root))
        self.checked_paths = {key for key in self.checked_paths if key[0] != root_key}
        self._set_active_root(self.roots[-1] if self.roots else None)
        self.refresh_tree(select_root=self.active_root)
        self._set_status("The root was closed for this session; no files were removed.")

    def _root_scan_label(self, root_key, code=None):
        """Localize the root status without translating the name. OpenAI-Codex_SourceCode05."""
        if root_key in self._unreadable_root_keys:
            return _workspace_label("Unreadable root", code)
        return language.text("Selected root", code)

    def _refresh_root_scan_labels(self, code=None, *, update_rows=True):
        if update_rows:
            for root_key, iid in self.root_iid_by_path.items():
                self.tree.item(iid, values=("", self._root_scan_label(root_key, code), "", ""))

        detail_key = "This workspace folder could not be read. Refresh to try again."
        selected = self._selected_view()
        if selected and selected[0] == selected[1] and self._key(selected[0]) in self._unreadable_root_keys:
            self._set_details(_workspace_label(detail_key, code))
        elif self.details_var.get() in (detail_key, *_WORKSPACE_LABELS[detail_key]):
            detail = ("Workspace root selected. Choose Analyze data for bounded read-only statistics."
                      if selected and selected[0] == selected[1] else
                      "Select Analyze data to summarize this root, or Inspect / verify to check a selected file or model ZIP.")
            self._set_details(language.text(detail, code))

    def _refresh_workspace_locale(self, code):
        self._refresh_root_scan_labels(code)
        unavailable = language.text("Unavailable", code)
        for iid, kind in self.kind_by_iid.items():
            if kind not in ("Folder", "File", "Learning ZIP") and iid not in self._unavailable_tree_dates:
                continue
            checked, _kind, size, modified = self.tree.item(iid, "values")
            if iid in self._unavailable_tree_dates:
                modified = unavailable
            self.tree.item(iid, values=(checked, _workspace_item_kind(kind, code), size, modified))
        self._refresh_localized_details(code)

    def _tree_scan_options(self):
        filter_kind = {
            "All files": "all", "JSON": "json", "JSONL": "jsonl",
            "Learning ZIP": "zip", "SQLite database": "sqlite", "Folders": "folders",
        }.get(self.filter_var.get(), "all")
        return (self.query_var.get(), filter_kind, self.sort_var.get().casefold(), self.scope_var.get())

    @staticmethod
    def _roots_to_scan(roots, active_root, scope):
        return (active_root,) if scope == "Current root" and active_root in roots else roots

    def _next_tree_prefix(self):
        self._tree_publications = getattr(self, "_tree_publications", 0) + 1
        return f"refresh-{self._tree_publications}:"

    @property
    def tree_refresh_in_progress(self):
        """Keep one slot until the read exits, including after invalidation."""
        return getattr(self, "_tree_refresh", None) is not None

    @property
    def _root_switch_in_progress(self):
        job = getattr(self, "_tree_refresh", None)
        return job is not None and job.root_switch is not None

    def start_tree_refresh(self):
        """Accept one manual Refresh or Apply without delaying Tk."""
        return self._start_tree_refresh()

    def _start_tree_refresh(self, root_switch=None):
        if (self.tree_refresh_in_progress or self._import_blocked()
                or self._confirming_pending_changes or not self.shell.winfo_viewable()):
            return False
        self._invalidate_zip_inspection()
        job = _WorkspaceTreeRefresh(self, root_switch)
        self._tree_refresh = job
        self.status_var.set(language.text(_TREE_REFRESHING))
        query, filter_kind, sort_by, scope = job.options
        selected_root = job.root if root_switch is None else root_switch.root
        roots = self._roots_to_scan(job.roots, selected_root, scope)
        try:
            if root_switch is not None:
                self._update_controls()
            worker = Thread(
                target=_run_tree_scan,
                args=(job.result, roots, (query, filter_kind, sort_by), job.cancel_event),
                daemon=True,
            )
            job.timer = job.shell.after(20, lambda: self._poll_tree_refresh(job))
            worker.start()
        except (RuntimeError, self.tk.TclError):
            self._finish_tree_refresh(job, _TREE_REFRESH_FAILED)
            return False
        return True

    def _refresh_status_if_owned(self, job, message=None):
        if self.status_var.get() in (
            language.text(_TREE_REFRESHING, code) for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
        ):
            self.status_var.set(job.previous_status if message is None else language.text(message))

    def cancel_tree_refresh(self, *_args):
        job = getattr(self, "_tree_refresh", None)
        if job is None or job.invalid:
            return
        job.invalid = True
        job.cancel_event.set()
        job.result.cancel()
        if job.publication is not None:
            job.publication.close()
            job.publication = None
        if job.root_switch is not None:
            # Restore once now; a late reader must not restore an obsolete selection.
            self._restore_manual_tree_selection(job.root_switch.previous)
            self._update_controls()
        self._refresh_status_if_owned(job)

    def _escape_tree_refresh(self, event):
        if self.tree_refresh_in_progress and event.widget.grab_current() is None:
            self.cancel_tree_refresh()
        # Keep native Escape handling and the existing application handler.

    def _finish_tree_refresh(self, job, message=None, *, destroying=False):
        if self._tree_refresh is not job:
            return
        self._tree_refresh = None
        job.cancel_event.set()
        job.result.cancel()
        if job.timer is not None:
            try:
                job.shell.after_cancel(job.timer)
            except self.tk.TclError:
                pass
        if job.publication is not None:
            job.publication.close()
        if not destroying:
            if job.root_switch is not None:
                if not job.invalid:
                    self._restore_manual_tree_selection(job.root_switch.previous)
                self._update_controls()
            self._refresh_status_if_owned(job, message)

    def _poll_tree_refresh(self, job):
        if self._tree_refresh is not job:
            return
        job.timer = None
        try:
            if not job.current(self):
                self.cancel_tree_refresh()
                if job.result.done():
                    self._finish_tree_refresh(job)
                    return
            elif job.result.done():
                if job.publication is None:
                    scan = job.result.result()
                    if scan is None:
                        self._finish_tree_refresh(job, _TREE_REFRESH_FAILED)
                        return
                    unreadable = tuple(self._key(root) for root, listing, _ in scan if listing is None)
                    if unreadable and len(unreadable) == len(scan):
                        if job.root_switch is None:
                            self._unreadable_root_keys.update(unreadable)
                            self._refresh_root_scan_labels()
                        self._finish_tree_refresh(job, _TREE_REFRESH_UNREADABLE)
                        return
                    if unreadable:
                        job.completion_notice = _TREE_REFRESH_UNREADABLE
                    elif not job.roots:
                        job.completion_notice = "No workspace selected. Add one or more local game-data folders."
                    elif not any(entries for _root, _listing, entries in scan):
                        job.completion_notice = "No matching files or folders."
                    else:
                        job.completion_notice = "Workspace refreshed."
                    selected_root = None if job.root_switch is None else job.root_switch.root
                    job.publication = self._render_workspace_tree(
                        job.roots, scan, selected_root, prefix=self._next_tree_prefix(), refresh_context=job,
                    )
                try:
                    next(job.publication)
                except StopIteration:
                    notice = " ".join(filter(None, (language.text(job.completion_notice), job.scan_notice)))
                    self._finish_tree_refresh(job, notice)
                    return
            delay = 1 if job.publication is not None else 20
            job.timer = job.shell.after(delay, lambda: self._poll_tree_refresh(job))
        except workspace.WorkspaceConflict:
            self._finish_tree_refresh(job)
        except Exception:
            try:
                alive = job.shell.winfo_exists()
            except self.tk.TclError:
                alive = False
            self._finish_tree_refresh(job, _TREE_REFRESH_FAILED, destroying=not alive)

    def refresh_tree(self, select_root=None):
        if self._root_switch_in_progress or self._import_blocked():
            return
        self.cancel_tree_refresh()
        self._invalidate_zip_inspection()
        roots = tuple(self.roots)
        query, filter_kind, sort_by, scope = self._tree_scan_options()
        scan = _scan_workspace_tree(
            self._roots_to_scan(roots, self.active_root, scope), (query, filter_kind, sort_by),
        )
        prefix = self._next_tree_prefix() if getattr(self, "_tree_publications", 0) else ""
        for _ in self._render_workspace_tree(roots, scan, select_root, prefix=prefix):
            pass

    # OpenAI-Codex_SourceCode02: A destroyed Tk widget can leave an idle script in Tcl's queue.
    def _discard_detached_rows(self, tree, rows):
        batch = tuple(islice(rows, 64))
        if not batch or not tree.winfo_exists():
            return

        pending = None
        binding = None
        stopped = False

        def finish(*, destroying=False):
            nonlocal pending, stopped
            if stopped:
                return
            stopped = True
            token, pending = pending, None
            if token is not None:
                try:
                    tree.after_cancel(token)
                except self.tk.TclError:
                    pass
            if binding is not None and not destroying:
                try:
                    tree.unbind("<Destroy>", binding)
                except self.tk.TclError:
                    pass

        def on_destroy(event):
            if event.widget is tree:
                finish(destroying=True)

        def remove_batch():
            nonlocal batch, pending
            pending = None
            if stopped:
                return
            try:
                if not tree.winfo_exists():
                    finish(destroying=True)
                    return
                tree.delete(*batch)
                if stopped:
                    return
                batch = tuple(islice(rows, 64))
                if batch:
                    pending = tree.after_idle(remove_batch)
                else:
                    finish()
            except self.tk.TclError:
                finish()

        try:
            binding = tree.bind("<Destroy>", on_destroy, add="+")
            pending = tree.after_idle(remove_batch)
        except self.tk.TclError:
            finish()

    def _render_workspace_tree(self, roots, scan, select_root, *, prefix, import_context=None, refresh_context=None):
        tree = self.tree
        selected_iids = tuple(tree.selection())
        focused_iid = tree.focus()
        selected_before = {
            view for iid in selected_iids
            if (view := self.path_by_iid.get(iid)) is not None
            and (select_root is None or view[0] == select_root)
        }
        focused_before = self.path_by_iid.get(focused_iid)
        if focused_before is not None and select_root is not None and focused_before[0] != select_root:
            focused_before = None
        root_switch = refresh_context.root_switch if refresh_context is not None else None
        if root_switch is not None:
            selected_before, focused_before = root_switch.views, root_switch.focus
        context = import_context if import_context is not None else refresh_context
        detached = context is not None
        old_rows = iter(reversed(tuple(self.path_by_iid)))
        if refresh_context is not None:
            visible_roots = tree.get_children("")
            saved_checks = frozenset(self.checked_paths)
            saved_view = (self.path_by_iid, self.kind_by_iid, self._unavailable_tree_dates,
                          self.root_iid_by_path, self._unreadable_root_keys)
        editor_switch = root_switch.editor_switch if root_switch is not None else None
        saved_editor_path = self.editor_path_var.get() if editor_switch is not None else None
        saved_last_tab = self._last_editor_tab if editor_switch is not None else None
        if not detached:
            tree.delete(*tree.get_children(""))

        paths, kinds, root_iids = {}, {}, {}
        unavailable_dates = set()
        unreadable = self._unreadable_root_keys.intersection(self._key(root) for root in roots)
        scanned = {root: (listing, entries) for root, listing, entries in scan}
        skipped = skipped_sensitive = rows_in_batch = 0
        truncated_roots = []
        installed = False
        try:
            for index, root in enumerate(roots):
                root_iid = f"{prefix}root:{index}"
                root_key = self._key(root)
                listing, entries = scanned.get(root, (None, ()))
                if root in scanned:
                    if listing is None:
                        unreadable.add(root_key)
                    else:
                        unreadable.discard(root_key)
                        skipped += listing.skipped_links
                        skipped_sensitive += listing.skipped_sensitive
                        if listing.truncated:
                            truncated_roots.append(root.name)
                root_label = (_workspace_label("Unreadable root") if root_key in unreadable
                              else language.text("Selected root"))
                tree.insert("", "end", iid=root_iid, text=self._root_display_label(root),
                            values=("", root_label, "", ""), open=True)
                root_iids[root_key] = root_iid
                paths[root_iid] = (root, root, True)
                kinds[root_iid] = "root"
                if detached:
                    tree.detach(root_iid)
                rows_in_batch += 1
                if detached and rows_in_batch == 64:
                    rows_in_batch = 0
                    yield

                for parent, entry in entries:
                    iid = f"{prefix}{index}|{entry.relative}"
                    parent_iid = f"{prefix}{index}|{parent}" if parent else root_iid
                    kind = "Folder" if entry.is_directory else (
                        "Learning ZIP" if entry.path.suffix.casefold() == ".zip"
                        else entry.path.suffix.lstrip(".").upper() or "File"
                    )
                    size = "" if entry.is_directory else f"{entry.size:,} B"
                    try:
                        modified = datetime.fromtimestamp(entry.modified_ns / 1_000_000_000).astimezone().strftime("%Y-%m-%d %H:%M")
                    except (OSError, OverflowError, ValueError):
                        unavailable_dates.add(iid)
                        modified = language.text("Unavailable")
                    checks = self.checked_paths if refresh_context is None else saved_checks
                    checked = "[x]" if (root_key, self._key(entry.path)) in checks else "[ ]"
                    tree.insert(parent_iid, "end", iid=iid, text=entry.path.name,
                                values=(checked, _workspace_item_kind(kind), size, modified))
                    paths[iid] = (root, entry.path, entry.is_directory)
                    kinds[iid] = kind
                    rows_in_batch += 1
                    if detached and rows_in_batch == 64:
                        rows_in_batch = 0
                        yield

            if detached:
                if refresh_context is not None and (
                    not refresh_context.current(self) or tuple(tree.selection()) != selected_iids
                    or tree.focus() != focused_iid or self.checked_paths != saved_checks
                ):
                    raise workspace.WorkspaceConflict("The workspace view changed during refresh.")
                if import_context is not None and not import_context.current(self):
                    raise workspace.WorkspaceConflict("The workspace view changed during import.")
                if editor_switch is not None and not self._workspace_editor_switch_current(editor_switch, exact=True):
                    raise workspace.WorkspaceConflict("The editor changed during the workspace switch.")
                # Expose all of the prepared rows together. A stale scan never replaces the live tree.
                tree.set_children("", *root_iids.values())
                installed = True
            self.path_by_iid = paths
            self.kind_by_iid = kinds
            self._unavailable_tree_dates = unavailable_dates
            self.root_iid_by_path = root_iids
            self._unreadable_root_keys = unreadable
            if root_switch is not None:
                self._publish_active_root(root_switch.root)
            self._restore_tree_selection(selected_before, focused_before, select_root)
            if root_switch is not None:
                self._describe_tree_selection(self._selected_views())
            if import_context is not None:
                # Only the publisher's own selection restoration is accepted as part of this import.
                import_context.views = self._selected_views()
            self._refresh_root_scan_labels(update_rows=False)
            if truncated_roots or skipped or skipped_sensitive:
                details = []
                if skipped:
                    details.append(language.text(
                        "Skipped {0} inaccessible or linked entries"
                    ).format(skipped))
                if skipped_sensitive:
                    details.append(language.text(
                        "Skipped {0} protected secret or credential paths"
                    ).format(skipped_sensitive))
                if truncated_roots:
                    details.append(language.text("Scan limit reached for {0}").format(", ".join(truncated_roots)))
                scan_notice = "; ".join(details) + "."
                if detached:
                    context.scan_notice = scan_notice
                else:
                    self._set_status(scan_notice)
            if import_context is None and hasattr(self, "toggle_row_button"):
                state = "normal" if self.selection_mode_var.get() and tree.selection() else "disabled"
                self.toggle_row_button.configure(state=state)
            self._update_controls()
            if editor_switch is not None:
                target = editor_switch.target
                if not self._select_workspace_editor_silently(target.tab):
                    raise workspace.WorkspaceConflict("The target editor is no longer available.")
                self._last_editor_tab = target.tab
                self.editor_path_var.set(
                    f"Steps · {self._root_display_label(target.root)}" if target.kind == "steps" else
                    f"{self._root_display_label(target.root)} · {target.path.relative_to(target.root).as_posix()}"
                )
            if import_context is not None:
                yield
                while batch := tuple(islice(old_rows, 64)):
                    tree.delete(*batch)
                    yield
        except Exception:
            if refresh_context is not None and tree.winfo_exists():
                tree.set_children("", *visible_roots)
                if installed:
                    (self.path_by_iid, self.kind_by_iid, self._unavailable_tree_dates,
                     self.root_iid_by_path, self._unreadable_root_keys) = saved_view
                    tree.selection_set(*selected_iids)
                    tree.focus(focused_iid)
                    if root_switch is not None:
                        self._publish_active_root(root_switch.previous.root)
                    if editor_switch is not None:
                        source, target = editor_switch.source, editor_switch.target
                        current_source = self._workspace_editor_binding(source.tab)
                        selected_tab = self.editor_tabs.select()
                        if self._same_workspace_editor_binding(source, current_source):
                            if selected_tab == target.tab:
                                self._select_workspace_editor_silently(source.tab)
                            if self.editor_tabs.select() == source.tab:
                                self._last_editor_tab = saved_last_tab
                                self.editor_path_var.set(saved_editor_path)
                    installed = False
            raise
        finally:
            if detached:
                remaining = old_rows if installed else iter(reversed(tuple(paths)))
                try:
                    self._discard_detached_rows(tree, remaining)
                except self.tk.TclError:
                    pass

    def _restore_tree_selection(self, selected_before, focused_before, select_root):
        selected_iids = []
        focused_iid = None
        for iid, view in self.path_by_iid.items():
            if view in selected_before:
                selected_iids.append(iid)
            if view == focused_before:
                focused_iid = iid
        fallback_root = select_root if select_root is not None else self.active_root
        if not selected_iids and fallback_root in self.roots:
            selected_iids.append(self.root_iid_by_path[self._key(fallback_root)])
        if selected_iids:
            self.tree.selection_set(*selected_iids)
        if focused_iid is None and selected_iids:
            focused_iid = selected_iids[0]
        if focused_iid is not None:
            self.tree.focus(focused_iid)
            self.tree.see(focused_iid)

    def _selected_path(self):
        selected = self._selected_view()
        if selected is None:
            raise workspace.WorkspaceError("Select a file or folder first")
        return selected

    def open_selected(self):
        if self._root_switch_in_progress or self._import_blocked():
            return
        try:
            root, path, is_directory = self._selected_path()
            if is_directory:
                return
            suffix = path.suffix.casefold()
            if suffix == ".zip":
                self._invalidate_zip_inspection()
                self.on_load_package(path)
                return
            if suffix == ".sqlite3":
                self._open_database(root, path)
                return
            if suffix not in workspace.EDITABLE_SUFFIXES:
                raise workspace.WorkspaceError(
                    "Open JSON/JSONL text, a validated SQLite database table, or a learning ZIP."
                )
            key = self._key(path)
            if key in self.documents:
                state = self.documents[key]
                self.editor_tabs.select(state["tab"])
                self._show_workspace_pane("editor")
                return
            document = workspace.open_document(root, path)
            self._create_editor(document)
            self._set_status(language.text("Opened {0}; original text was not changed.").format(document.path))
        except (OSError, ValueError, UnicodeError) as error:
            self._set_status(_workspace_error_text(str(error)))

    # OpenAI-Codex_SourceCode01: text commands belong to the visible editor, not the file tree.
    def _editor_accepts_text_action(self, state):
        editor = state["editor"]
        return (not self.import_in_progress and not self._confirming_pending_changes
                and self._current_state() is state and editor.winfo_viewable()
                and str(editor.cget("state")) == "normal")

    def _leave_editor_focus(self, state, *, backward=False):
        editor = state["editor"]
        try:
            if (self._current_state() is state and editor.winfo_viewable()
                    and editor.focus_displayof() is editor):
                target = editor.tk_focusPrev() if backward else editor.tk_focusNext()
                if target is None or target is editor or not target.winfo_viewable():
                    target = self.editor_tabs
                if target.winfo_toplevel() is editor.winfo_toplevel() and target.winfo_viewable():
                    target.focus_set()
        except (self.tk.TclError, KeyError):
            pass
        return "break"

    # OpenAI-Codex_SourceCode01: retire only this editor's native popup.
    def _dismiss_editor_context_menu(self, editor=None):
        menu = getattr(self, "_editor_context_menu_widget", None)
        if menu is None or (editor is not None and menu.master is not editor):
            return
        self._editor_context_menu_widget = None
        try:
            if menu.grab_current() is menu:
                menu.tk.call("::tk::MenuUnpost", str(menu))
        finally:
            menu.destroy()

    def _editor_escape(self, event, editor):
        result = self._escape_editor_context_menu(editor)
        if result is not None:
            return result
        self._escape_tree_refresh(event)

    def _escape_editor_context_menu(self, editor):
        menu = getattr(self, "_editor_context_menu_widget", None)
        if menu is None or menu.master is not editor:
            return None
        try:
            state = self._current_state()
            if (state is not None and state["editor"] is editor
                    and editor.winfo_viewable() and editor.focus_displayof() is menu):
                editor.focus_set()
        finally:
            self._dismiss_editor_context_menu(editor)
        return "break"

    def _show_editor_context_menu(self, event, state, *, pointer=False):
        editor = state["editor"]
        try:
            if (event.widget is not editor or not self._editor_accepts_text_action(state)
                    or editor.grab_current() is not None):
                return "break"
            focused = editor.focus_displayof()
            if focused is not editor:
                if (not pointer or focused is None
                        or focused.winfo_toplevel() is not editor.winfo_toplevel()):
                    return "break"
                editor.focus_set()
                if editor.focus_displayof() is not editor:
                    return "break"
            if pointer:
                x, y = event.x_root, event.y_root
            else:
                left, top, _, height = editor.bbox("insert") or (4, 4, 0, 0)
                x, y = editor.winfo_rootx() + left, editor.winfo_rooty() + top + height
            self._post_editor_context_menu(state, x, y)
        except (self.tk.TclError, KeyError):
            pass
        return "break"

    def _post_editor_context_menu(self, state, x, y):
        editor, document = state["editor"], state["document"]
        root = self.active_root
        native_windows = editor.tk.call("tk", "windowingsystem") == "win32"
        self._dismiss_editor_context_menu()
        menu = self.tk.Menu(editor, tearoff=0)
        self._editor_context_menu_widget = menu
        posting = True
        disposal_requested = destroyed = dispatched = False
        pending = None

        def current():
            return (not destroyed and self._editor_context_menu_widget is menu
                    and state["document"] is document and self.active_root == root
                    and self._editor_accepts_text_action(state))

        def dispose():
            nonlocal pending
            pending = None
            if not destroyed:
                if (not disposal_requested and current()
                        and editor.focus_displayof() in (editor, menu)):
                    return
                try:
                    # A native popup normally restores focus. Keep it on this editor if
                    # Tk still reports the retiring menu as focused.
                    if current() and editor.focus_displayof() is menu:
                        editor.focus_set()
                finally:
                    if self._editor_context_menu_widget is menu:
                        self._dismiss_editor_context_menu(editor)

        def schedule_disposal_check():
            nonlocal pending
            # Win32 can unmap its native menu before dispatching the selected command.
            if not posting and not destroyed and pending is None:
                pending = editor.after_idle(dispose)

        def request_disposal():
            nonlocal disposal_requested
            disposal_requested = True
            schedule_disposal_check()

        def on_focus_out(event):
            if event.widget is menu:
                schedule_disposal_check()

        def on_unmap(event):
            if event.widget is menu:
                request_disposal()

        def on_escape(_event):
            if self._editor_context_menu_widget is menu:
                self._escape_editor_context_menu(editor)
            return "break"

        def on_destroy(event):
            nonlocal destroyed, pending
            if event.widget is not menu:
                return
            destroyed = True
            if self._editor_context_menu_widget is menu:
                self._editor_context_menu_widget = None
            token, pending = pending, None
            if token is not None:
                try:
                    editor.after_cancel(token)
                except self.tk.TclError:
                    pass

        def history_available(operation):
            return editor.tk.getboolean(editor.tk.call(str(editor), "edit", operation))

        def has_text():
            return editor.compare("end-1c", ">", "1.0")

        def selected():
            return has_text() and bool(editor.tag_ranges("sel"))

        def invoke(command, available):
            nonlocal dispatched
            try:
                if (dispatched or not current()
                        or editor.focus_displayof() not in (editor, menu)
                        or editor.grab_current() not in (None, menu)
                        or not available()):
                    return
                dispatched = True
                command()
            finally:
                request_disposal()

        try:
            menu.bind("<Destroy>", on_destroy, add="+")
            menu.bind("<Unmap>", on_unmap, add="+")
            menu.bind("<Escape>", on_escape, add="+")
            menu.bind("<FocusOut>", on_focus_out, add="+")
            actions = (
                ("Undo", self.undo_current, lambda: history_available("canundo")),
                ("Redo", self.redo_current, lambda: history_available("canredo")),
                ("Cut", lambda: editor.event_generate("<<Cut>>"), selected),
                ("Copy", lambda: editor.event_generate("<<Copy>>"), selected),
                ("Paste", lambda: editor.event_generate("<<Paste>>"), lambda: True),
                ("Select all", lambda: editor.event_generate("<<SelectAll>>"), has_text),
            )
            for label, command, available in actions:
                menu.add_command(
                    label=language.text(label),
                    command=partial(invoke, command, available),
                    state="normal" if available() else "disabled",
                )
            try:
                menu.tk_popup(x, y)
            finally:
                posting = False
            # X11 keeps its own grab until unposting. Win32 returns after tracking ends.
            if not destroyed and (native_windows or disposal_requested or not menu.winfo_ismapped()):
                request_disposal()
        except Exception:
            if not destroyed and self._editor_context_menu_widget is menu:
                self._dismiss_editor_context_menu(editor)
            raise

    def _create_editor(self, document):
        self._remove_empty_editor()
        tk, ttk = self.tk, self.ttk
        frame = ttk.Frame(self.editor_tabs, style="Panel.TFrame", padding=4)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(1, weight=1)
        numbers = tk.Text(frame, width=5, padx=4, state="disabled", wrap="none", font="TkFixedFont",
                          bg="#0D1112", fg="#70868A", relief="flat", takefocus=0)
        editor = tk.Text(frame, undo=True, wrap="none", font="TkFixedFont",
                         bg="#111516", fg="#E8F0F1", insertbackground="#FFFFFF",
                         selectbackground="#176B73", relief="flat", padx=8, pady=6)
        y_scroll = ttk.Scrollbar(frame, orient="vertical", command=editor.yview)
        x_scroll = ttk.Scrollbar(frame, orient="horizontal", command=editor.xview)
        editor.configure(xscrollcommand=x_scroll.set)

        def update_scroll(first, last):
            y_scroll.set(first, last)
            numbers.yview_moveto(first)

        editor.configure(yscrollcommand=update_scroll)
        numbers.grid(row=0, column=0, sticky="ns")
        editor.grid(row=0, column=1, sticky="nsew")
        y_scroll.grid(row=0, column=2, sticky="ns")
        x_scroll.grid(row=1, column=1, sticky="ew")
        validation_var = tk.StringVar(value="Loaded without changing the source file.")
        ttk.Label(frame, textvariable=validation_var, wraplength=900,
                  justify="left").grid(row=2, column=0, columnspan=3, sticky="ew", pady=(5, 0))
        focus_hint = ttk.Label(frame, wraplength=300, justify="left")
        focus_hint.grid(row=3, column=0, columnspan=3, sticky="ew")
        def refresh_focus_hint(code):
            focus_hint.configure(text=language.text(
                "Tab indents. Ctrl+Tab moves forward. Ctrl+Shift+Tab moves back.", code,
            ))

        focus_hint._shadowplayer_refresh_choice_labels = refresh_focus_hint
        refresh_focus_hint(language.current())
        _bind_workspace_focus(editor)
        editor.insert("1.0", document.text)
        editor.edit_reset()
        editor.edit_modified(False)
        state = {
            "document": document, "editor": editor, "numbers": numbers,
            "frame": frame, "validation": validation_var, "dirty": False, "tab": str(frame),
            "draft_step_before": document.text, "draft_step_after_id": None,
        }
        self.states_by_tab[state["tab"]] = state
        self.documents[self._key(document.path)] = state

        def update_numbers(*_args):
            if self.states_by_tab.get(state["tab"]) is not state:
                return
            count = max(1, int(editor.index("end-1c").split(".")[0]))
            numbers.configure(state="normal")
            numbers.delete("1.0", "end")
            numbers.insert("1.0", "\n".join(str(index) for index in range(1, count + 1)))
            numbers.configure(state="disabled")
            numbers.yview_moveto(editor.yview()[0])

        def changed(_event=None):
            if self.states_by_tab.get(state["tab"]) is not state or not editor.edit_modified():
                return
            editor.edit_modified(False)
            state["draft_revision"] = state.get("draft_revision", 0) + 1
            self._sync_dirty(state)
            update_numbers()
            self._schedule_draft_step(state)

        editor.bind("<<Modified>>", changed)
        editor.bind("<KeyRelease>", update_numbers)
        editor.bind("<ButtonRelease-1>", update_numbers)
        editor.bind("<Control-Tab>", lambda _event: self._leave_editor_focus(state))
        def leave_backward(_event):
            return self._leave_editor_focus(state, backward=True)

        editor.bind("<Control-Shift-Tab>", leave_backward)
        try:
            editor.bind("<Control-ISO_Left_Tab>", leave_backward)
        except tk.TclError:
            pass  # Some Tk builds do not recognize the X11 keysym.
        editor.bind("<Button-3>", lambda event: self._show_editor_context_menu(event, state, pointer=True))
        editor.bind("<Shift-F10>", lambda event: self._show_editor_context_menu(event, state))
        editor.bind("<Escape>", lambda event: self._editor_escape(event, editor))
        editor.bind("<Unmap>", lambda event: self._dismiss_editor_context_menu(editor)
                    if event.widget is editor else None, add="+")
        update_numbers()
        relative_name = document.path.relative_to(document.root).as_posix()
        tab_title = f"{self._root_display_label(document.root)} · {relative_name}"
        self.editor_tabs.add(frame, text=tab_title)
        self._select_programmatic_editor(frame)
        self._show_workspace_pane("editor")
        self._sync_dirty(state)
        self._update_controls()

    def _editor_text(self, state):
        return state["editor"].get("1.0", "end-1c")

    def _cancel_draft_step_timer(self, state):
        after_id = state.get("draft_step_after_id")
        if after_id is not None:
            try:
                self.shell.after_cancel(after_id)
            except Exception:
                pass
            state["draft_step_after_id"] = None

    def _record_draft_step(self, state, *, action="edit_draft", before_text=None, after_text=None):
        self._cancel_draft_step_timer(state)
        before_text = state.get("draft_step_before", "") if before_text is None else before_text
        after_text = self._editor_text(state) if after_text is None else after_text
        state["draft_step_before"] = after_text
        if workspace.normalize_newlines(before_text) == workspace.normalize_newlines(after_text):
            return False
        steps = self._steps_api()
        before, after = steps.text_snapshots(
            before_text, after_text,
            jsonl=state["document"].path.suffix.casefold() == ".jsonl",
        )
        self._record_step(
            action, state["document"].root,
            state["document"].path.relative_to(state["document"].root).as_posix(),
            before, after, scope="draft", count=1,
        )
        return True

    def _schedule_draft_step(self, state):
        if workspace.normalize_newlines(self._editor_text(state)) == workspace.normalize_newlines(
                state.get("draft_step_before", state["document"].text)):
            self._cancel_draft_step_timer(state)
            return
        self._cancel_draft_step_timer(state)

        def record_group():
            state["draft_step_after_id"] = None
            if self.states_by_tab.get(state["tab"]) is not state:
                return
            self._record_draft_step(state)

        state["draft_step_after_id"] = self.shell.after(650, record_group)

    def _sync_dirty(self, state):
        was_dirty = state["dirty"]
        text = workspace.normalize_newlines(self._editor_text(state))
        state["dirty"] = text != workspace.normalize_newlines(state["document"].text)
        validated = state.get("validated_text")
        stale = validated is not None and text != validated
        if stale:
            del state["validated_text"]
            notice = _workspace_label("Text changed. Validate again to check syntax.")
            state["validation"].set(notice)
            if getattr(self, "_validation_status_state", None) is state:
                self._set_status(notice)
        elif state["dirty"] and not was_dirty:
            state["validation"].set("Unsaved learning data")
        if was_dirty and not state["dirty"]:
            state["validation"].set("No changes to save. The file bytes and existing recovery history were preserved.")
        doc = state["document"]
        relative_name = doc.path.relative_to(doc.root).as_posix()
        title = f"{self._root_display_label(doc.root)} · {relative_name}" + ("  * Unsaved" if state["dirty"] else "")
        self.editor_tabs.tab(state["tab"], text=title)
        self._update_controls()

    def _replace_editor_text(self, state, value, *, before_commit=None, reloaded_document=None):
        self._record_draft_step(state)
        if before_commit is not None and not before_commit():
            return False
        editor = state["editor"]
        editor.delete("1.0", "end")
        editor.insert("1.0", value)
        editor.edit_modified(False)
        state["draft_revision"] = state.get("draft_revision", 0) + 1
        if reloaded_document is not None:
            state["document"] = reloaded_document
            state.pop("validated_text", None)
        state["draft_step_before"] = value
        self._sync_dirty(state)
        return True

    def _save_state(self, state, *, before_commit=None):
        previous = state["document"]
        self._record_draft_step(state)
        if before_commit is not None and not before_commit():
            return False
        try:
            saved = workspace.save_document(
                previous.root, previous, self._editor_text(state),
            )
        except (OSError, ValueError) as error:
            self._set_status(language.text("Save failed; your editor text is still open. {0}").format(
                _workspace_error_text(str(error)),
            ))
            return False
        state["document"] = saved
        state.pop("validated_text", None)
        self._sync_dirty(state)
        if saved.snapshot == previous.snapshot:
            state["validation"].set(
                "No changes to save. The file bytes and existing recovery history were preserved."
            )
            self._set_status(language.text("No changes to save for {0}; no new recovery copy was created.").format(saved.path))
        else:
            state["validation"].set(
                language.text("Saved with a recoverable backup: {0}").format(saved.backup_path)
                if saved.backup_path else language.text("Saved; no previous bytes were available to recover.")
            )
            self._set_status(language.text("Saved {0}; previous bytes are in the selected root's recovery folder.").format(saved.path))
            steps = self._steps_api()
            before, after = steps.text_snapshots(
                previous.text, saved.text,
                jsonl=saved.path.suffix.casefold() == ".jsonl",
            )
            self._record_step(
                "save_text", saved.root, saved.path.relative_to(saved.root).as_posix(),
                before, after, scope="saved", count=1,
            )
        return True

    # OpenAI-Codex_SourceCode02: a cancelled reader cannot change the original save target.
    def _can_save_cancelled_root_switch(self, state):
        job = getattr(self, "_tree_refresh", None)
        if (state is None or job is None or not job.invalid or job.root_switch is None
                or getattr(self, "_import_context", None) is not None
                or self.shell is not job.shell or self.tree is not job.tree
                or self.active_root != job.root or tuple(self.roots) != job.roots):
            return False
        document = state["document"]
        return (document.root == job.root
                and self.documents.get(self._key(document.path)) is state)

    def save_current(self):
        state = self._current_state()
        if self._root_switch_in_progress and not self._can_save_cancelled_root_switch(state):
            return
        if state:
            self._save_state(state)

    def undo_current(self):
        self._apply_editor_history("edit_undo", "Undo")

    def redo_current(self):
        self._apply_editor_history("edit_redo", "Redo")

    def _apply_editor_history(self, method, label):
        state = self._current_state()
        if state is None:
            return
        self._record_draft_step(state)
        before_text = self._editor_text(state)
        try:
            getattr(state["editor"], method)()
        except (AttributeError, getattr(self.tk, "TclError", Exception)):
            self._set_status(f"No {label.lower()} edit is available in this tab.")
            return
        self._sync_dirty(state)
        after_text = self._editor_text(state)
        action = "undo_draft" if label == "Undo" else "redo_draft"
        if workspace.normalize_newlines(before_text) != workspace.normalize_newlines(after_text):
            steps = self._steps_api()
            before, after = steps.text_snapshots(
                before_text, after_text,
                jsonl=state["document"].path.suffix.casefold() == ".jsonl",
            )
            self._record_step(
                action, state["document"].root,
                state["document"].path.relative_to(state["document"].root).as_posix(),
                before, after, scope="draft", count=1,
            )
        state["draft_step_before"] = after_text
        self._set_status(f"{label} applied to the current editor buffer; use Save to write it.")

    def _ask_unsaved(self, count, message):
        return self.messagebox.askyesnocancel(
            "Unsaved learning data",
            _workspace_dialog_text(
                "{0}\n\nYes: save all {1} edited file(s).\nNo: discard unsaved text and continue.\nCancel: keep editing.",
                language.text(message), count,
            ),
            parent=self._parent(), default="cancel",
        )

    def _parent(self):
        return self.shell.winfo_toplevel()

    def _before_file_dialog(self, *, import_context=None):
        if self._root_switch_in_progress or self._import_blocked(allowed=import_context):
            return False
        callback = getattr(self, "before_file_dialog", None)
        if callback is None:
            return True
        try:
            if callback() is False:
                return False
        except Exception as error:
            self._set_status(
                "The file dialog was not opened because capture could not be safely paused. "
                + str(error)
            )
            return False
        return True

    def _is_dirty(self, state):
        return (
            workspace.normalize_newlines(self._editor_text(state))
            != workspace.normalize_newlines(state["document"].text)
        )

    def _run_draft_action(self, action, *, leaving=False):
        if (self._import_blocked() or self._confirming_pending_changes
                or (self._root_switch_in_progress and not leaving)):
            return False
        self._confirming_pending_changes = True
        try:
            return action(_DraftConfirmation(self))
        except self.tk.TclError:
            return False  # A widget or its interpreter closed during confirmation.
        finally:
            self._confirming_pending_changes = False

    def confirm_pending_changes(self):
        return self._run_draft_action(lambda confirmation: confirmation.resolve(
            self.documents.values(), self.database_panels.values(),
            "Leave the Learning data page or close ShadowPlayer?",
        ), leaving=True)

    # OpenAI-Codex_SourceCode04
    def confirm_pending_close(self):
        """Confirm closing, save approved text, and leave other drafts open until destruction."""
        approved = self._run_draft_action(lambda confirmation: confirmation.resolve(
            self.documents.values(), self.database_panels.values(),
            "Leave the Learning data page or close ShadowPlayer?",
            preserve_open_drafts=True,
        ), leaving=True)
        if approved:
            self.cancel_tree_refresh()
        return approved

    def _current_path_for_state(self, state):
        try:
            current = workspace.open_document(state["document"].root, state["document"].path)
        except (OSError, ValueError) as error:
            self._set_status(language.text("The file could not be checked; your editor text remains open. {0}").format(
                _workspace_error_text(str(error)),
            ))
            return False
        if current.snapshot != state["document"].snapshot:
            self._set_status(f"External change detected for {current.path}; resolve it before replacing or moving the file.")
            return False
        return True

    def _close_state_now(self, state):
        key = self._key(state["document"].path)
        if self.documents.get(key) is not state:
            return
        self._dismiss_editor_context_menu(state["editor"])
        if getattr(self, "_validation_status_state", None) is state:
            self._validation_status_state = None
        self._cancel_draft_step_timer(state)
        self.documents.pop(key, None)
        self.states_by_tab.pop(state["tab"], None)
        if state["tab"] in self.editor_tabs.tabs():
            self.editor_tabs.forget(state["tab"])
        # Notebook.forget does not destroy the owned frame or its children.
        frame = state["frame"]
        if frame.winfo_exists():
            frame.destroy()
        self._show_empty_editor()
        self._update_controls()

    def close_current_tab(self):
        self._run_draft_action(self._close_current_tab)

    def _close_current_tab(self, confirmation):
        state = self._current_state()
        if not state:
            selected_tab = self.editor_tabs.select()
            panel = self._database_panel_for_tab(selected_tab)
            view = self._steps_view_for_tab(selected_tab)
            if panel is not None:
                if not confirmation.resolve((), (panel,), "Close this database tab?") or not panel.close():
                    return
                self._show_empty_editor()
                self._set_status("Database tab closed; the database file and other game tabs were unchanged.")
                return
            if view is not None:
                view.close()
                self._show_empty_editor()
                self._set_status("Steps tab closed; in-memory history remains until this game folder closes.")
                return
            return
        if not confirmation.resolve((state,), (), "Close this editor tab?"):
            return
        self._close_state_now(state)
        self._last_editor_tab = self.editor_tabs.select()
        self._set_status("Editor tab closed.")

    def reload_current(self):
        state = self._current_state()
        if state is None:
            return False
        return self._run_draft_action(lambda confirmation: self._reload_text_state(state, confirmation))

    # OpenAI-Codex_SourceCode01: keep the approved draft in place until the guarded read succeeds.
    def _reload_text_state(self, state, confirmation):
        original = state["document"]

        def target_current():
            return self._current_state() is state or confirmation.changed()

        def current():
            return confirmation.current() and target_current()

        if not confirmation.resolve(
            (state,), (), _workspace_label("Reload this file from disk?"),
            target_current=target_current, defer_discard=True,
        ) or not current():
            return False
        document = state["document"]
        try:
            reloaded = workspace.open_document(document.root, document.path)
        except (OSError, ValueError) as error:
            if current():
                self._set_status(language.text("Reload failed; the current editor text remains open. {0}").format(
                    _workspace_error_text(str(error)),
                ))
            return False
        if not current():
            return False
        if ((reloaded.root, reloaded.path) != (document.root, document.path)
                or (document is not original and reloaded.snapshot != document.snapshot)):
            self._set_status(_workspace_label("The file changed while reloading. Your editor text remains open."))
            return False
        dirty = self._is_dirty(state)
        if reloaded.snapshot == document.snapshot and not dirty:
            return True
        discarded_draft = document is original and dirty
        if not self._replace_editor_text(
            state, reloaded.text, before_commit=current, reloaded_document=reloaded,
        ):
            return False
        if discarded_draft:
            state["editor"].edit_reset()
        state["validation"].set("Reloaded after validation-free text read; use Validate to inspect syntax.")
        self._set_status(f"Reloaded {reloaded.path} from disk.")
        return True

    def validate_current(self):
        state = self._current_state()
        if not state:
            return
        text = self._editor_text(state)
        issues = workspace.validate_document_text(text, state["document"].path.suffix)
        if issues:
            separator = "；" if language.current().startswith("zh-") else "; "
            detail = separator.join(
                language.text("line {0}, column {1}: {2}").format(
                    issue.line, issue.column, _workspace_error_text(issue.message),
                )
                for issue in issues[:10]
            )
            if len(issues) > 10:
                detail += separator + language.text("{0} more errors").format(len(issues) - 10)
            state["validation"].set(language.text("Invalid text — {0}").format(detail))
        else:
            state["validation"].set("Valid JSON." if state["document"].path.suffix.casefold() == ".json"
                                     else "Every nonblank JSONL line is valid.")
        state["validated_text"] = workspace.normalize_newlines(text)
        self._set_status(state["validation"].get())
        self._validation_status_state = state

    def format_current(self):
        state = self._current_state()
        if not state:
            return
        try:
            original = self._editor_text(state)
            formatted = workspace.format_document_text(original, state["document"].path.suffix)
            workspace.ensure_formatted_document_fits(state["document"], formatted)
        except (OSError, ValueError) as error:
            self._set_status(language.text("Format was not applied; the editor text is unchanged. {0}").format(
                _workspace_error_text(str(error)),
            ))
            return
        self._replace_editor_text(state, formatted)
        if workspace.normalize_newlines(original) != workspace.normalize_newlines(formatted):
            steps = self._steps_api()
            before, after = steps.text_snapshots(
                original, formatted,
                jsonl=state["document"].path.suffix.casefold() == ".jsonl",
            )
            self._record_step(
                "format_draft", state["document"].root,
                state["document"].path.relative_to(state["document"].root).as_posix(),
                before, after, scope="draft", count=1,
            )
        issues = workspace.validate_document_text(formatted, state["document"].path.suffix)
        state["validated_text"] = workspace.normalize_newlines(formatted)
        state["validation"].set(
            f"Formatted valid rows; kept {len(issues)} malformed line(s) unchanged."
            if issues else "Formatted in the editor buffer; Save to write the file."
        )

    def _open_workspace_dialog(self, title):
        from shadowplayer_worker.app.window_placement import configure_settings_dialog

        parent = self._parent()
        dialog = self.tk.Toplevel(parent)
        dialog.title(title)
        dialog.transient(parent)
        dialog.resizable(True, True)
        configure_settings_dialog(parent, dialog, linux_api=getattr(self, "_linux_work_area_api", None))

        def close_dialog(_event):
            dialog.destroy()
            return "break"

        dialog.bind("<Escape>", close_dialog, add="+")
        return dialog

    def _workspace_dialog_button(self, parent, label, command):
        button = self.ttk.Button(parent, command=command)

        def refresh(code):
            button.configure(text=language.text(label, code))

        button._shadowplayer_refresh_choice_labels = refresh
        refresh(language.current())
        return button

    def compare_current(self):
        state = self._current_state()
        if state is None:
            return
        document = state["document"]
        try:
            saved = workspace.open_document(document.root, document.path)
        except (OSError, ValueError) as error:
            self._set_status(f"Could not compare the draft with the current file; editor text is unchanged. {error}")
            return
        diff = workspace.diff_text(
            saved.text, self._editor_text(state),
            before_label=f"disk/{document.path.name}", after_label=f"draft/{document.path.name}",
        )
        if not diff:
            self.messagebox.showinfo("Compare draft", "The current editor buffer matches its saved version.", parent=self._parent())
            return
        title = "Draft differences — current file to editor"
        dialog = self._open_workspace_dialog(language.text(title))
        dialog._shadowplayer_refresh_choice_labels = lambda code: dialog.title(language.text(title, code))
        view = self.tk.Text(dialog, width=1, height=1, wrap="none", font="TkFixedFont",
                            undo=False, takefocus=True)
        scroll_y = self.ttk.Scrollbar(dialog, orient="vertical", command=view.yview)
        scroll_x = self.ttk.Scrollbar(dialog, orient="horizontal", command=view.xview)
        view.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        view.grid(row=0, column=0, sticky="nsew")
        scroll_y.grid(row=0, column=1, sticky="ns")
        scroll_x.grid(row=1, column=0, sticky="ew")
        dialog.rowconfigure(0, weight=1)
        dialog.columnconfigure(0, weight=1)
        view.insert("1.0", diff)
        view.configure(state="disabled")
        close = self._workspace_dialog_button(dialog, "Close", dialog.destroy)
        close.grid(row=2, column=0, columnspan=2, sticky="e", padx=8, pady=6)

    def _invalidate_zip_inspection(self, *_args):
        self._zip_inspection = None

    # OpenAI-Codex_SourceCode04: validity and worker ownership have separate lifetimes.
    def _zip_inspection_busy(self):
        if getattr(self, "_zip_inspection_active", False):
            return True
        from shadowplayer_worker.app import learning_read_ui

        # A cancelled Tk wait can return while its reader still owns the shared slot.
        return learning_read_ui.read_in_progress()

    def _inspection_blocked(self):
        if getattr(self, "_zip_inspection_active", False) or self.import_in_progress:
            return True
        from shadowplayer_worker.app.learning_import_ui import import_in_progress

        if self._zip_inspection_busy() or import_in_progress():
            self._schedule_inspect_refresh()
            return True
        return False

    def _inspect_ready(self, selected):
        return bool(selected and not selected[2] and not self._inspection_blocked())

    def _refresh_inspect_button(self):
        button = getattr(self, "action_buttons", {}).get("Inspect / verify")
        if button is None:
            return
        try:
            if self.shell.winfo_exists():
                button.configure(state="normal" if self._inspect_ready(self._selected_view()) else "disabled")
        except self.tk.TclError:
            pass  # The owning panel may have closed during the ZIP wait.

    def _schedule_inspect_refresh(self):
        if (getattr(self, "_zip_inspection_after", None) is not None
                or "Inspect / verify" not in getattr(self, "action_buttons", {})):
            return
        shell = self.shell
        marker = object()

        def refresh():
            pending = self._zip_inspection_after
            if pending is None or pending[1] is not marker:
                return
            self._zip_inspection_after = None
            if self.shell is shell:
                self._refresh_inspect_button()

        try:
            if shell.winfo_exists():
                self._zip_inspection_after = (shell, marker, shell.after(100, refresh))
        except self.tk.TclError:
            pass  # No retry after the owner closes.

    def _watch_zip_inspection_context(self):
        window = self.shell.winfo_toplevel()

        def ancestor_unmapped(event):
            # Hiding a page or notebook tab can unmap an ancestor of the panel.
            widget = self.shell
            context = getattr(self, "_import_context", None)
            while widget is not None and (
                self._zip_inspection is not None or context is not None or self.tree_refresh_in_progress
                or getattr(self, "_workspace_analysis", None) is not None
            ):
                if event.widget is widget:
                    self.cancel_tree_refresh()
                    self._invalidate_workspace_analysis()
                    self._invalidate_zip_inspection()
                    if context is not None:
                        context.invalid = True
                    return
                widget = widget.master

        unmap_binding = window.bind("<Unmap>", ancestor_unmapped, add="+")
        options = (self.query_var, self.filter_var, self.sort_var, self.scope_var, self.selection_mode_var)

        def options_changed(*_args):
            self.cancel_tree_refresh()
            self._invalidate_zip_inspection()

        traces = tuple((option, option.trace_add("write", options_changed)) for option in options)
        traces += ((self.status_var, self.status_var.trace_add("write", self._invalidate_zip_inspection)),)

        def stop_watching(_event):
            manual = getattr(self, "_manual_tree_selection", None)
            if manual is not None:
                self._release_manual_tree_selection(manual)
            if self.tree_refresh_in_progress:
                self._finish_tree_refresh(self._tree_refresh, destroying=True)
            self._invalidate_workspace_analysis()
            self._invalidate_zip_inspection()
            pending = getattr(self, "_zip_inspection_after", None)
            self._zip_inspection_after = None
            if pending is not None:
                shell, _marker, timer = pending
                try:
                    shell.after_cancel(timer)
                except self.tk.TclError:
                    pass
            try:
                if unmap_binding:
                    window.unbind("<Unmap>", unmap_binding)
                for option, trace in traces:
                    option.trace_remove("write", trace)
            except self.tk.TclError:
                pass  # The Tk window may already be closing.

        self.shell.bind("<Destroy>", stop_watching, add="+")

    def _inspect_zip(self, root, path):
        if self._inspection_blocked():
            return None
        from shadowplayer_worker.app.learning_read_ui import (
            ZipReadBusy, ZipReadCancelled, ZipReadFailed, read_zip_responsively,
        )

        shell = self.shell
        roots = tuple(self.roots)
        active_root = self.active_root
        selection = self._selected_views()
        if root not in roots or not selection or selection[0] != (root, path, False):
            return None
        ticket = object()
        self._zip_inspection = ticket
        self._zip_inspection_active = True

        def current():
            if (self._zip_inspection is not ticket or self.shell is not shell or self.import_in_progress
                    or self.active_root != active_root or tuple(self.roots) != roots):
                return False
            try:
                return bool(shell.winfo_viewable()) and self._selected_views() == selection
            except self.tk.TclError:
                return False

        try:
            self._refresh_inspect_button()
            if not current():
                return None
            report = read_zip_responsively(shell, workspace.check_file_integrity, root, path, current=current)
            return report if current() else None
        except (ZipReadCancelled, ZipReadBusy, ZipReadFailed) as error:
            if current():
                if isinstance(error, ZipReadCancelled):
                    message = "ZIP inspection cancelled."
                elif isinstance(error, ZipReadBusy):
                    message = "Another ZIP is being read. Try again when it finishes."
                else:
                    message = "The ZIP could not be checked. The file was not changed."
                self._set_status(_workspace_label(message))
            return None
        finally:
            if self._zip_inspection is ticket:
                self._invalidate_zip_inspection()
            self._zip_inspection_active = False
            self._refresh_inspect_button()

    def inspect_selected(self):
        if self._inspection_blocked():
            self._refresh_inspect_button()
            return
        selected = self._selected_view()
        if selected is None or selected[2]:
            self._set_status("Select a JSON, JSONL, SQLite database, or learning ZIP to inspect.")
            return
        root, path, _is_directory = selected
        if path.suffix.casefold() == ".sqlite3":
            try:
                self._register_current_root(root)
                database = self._workspace_store().open_database(root, path)
                self._set_localized_details(
                    ("SQLite learning database · {0} bytes", f"{database.snapshot.size:,}"),
                    ("SHA-256: {0}", database.snapshot.sha256),
                    ("Validated rows: {0}", f"{len(database.rows):,}"),
                    ("Schema, application identity, sidecars, file type, and stable bytes were checked.",),
                    ("Row payloads were not displayed or changed by this integrity inspection.",),
                )
                self._set_status(language.text("Inspected {0} without changing it.").format(path.name))
            except (OSError, ValueError) as error:
                self._set_status(f"Database integrity inspection failed without changing the file. {error}")
            return
        is_zip = path.suffix.casefold() == ".zip"
        if is_zip:
            report = self._inspect_zip(root, path)
            if report is None:
                return
        else:
            try:
                report = workspace.check_file_integrity(root, path)
            except (OSError, ValueError, UnicodeError) as error:
                self._set_status(f"Integrity inspection failed without changing the file. {error}")
                return
        state = self.documents.get(self._key(path))
        external_change = bool(
            state and state["document"].snapshot.sha256 != report["sha256"]
        )
        verdict = "Format/schema check: valid" if report["valid"] else "Format/schema check: invalid"
        lines = [
            ("{0} · {1} bytes", report["format"], f"{report['size_bytes']:,}"),
            ("SHA-256: {0}", report["sha256"]),
            (verdict,),
        ]
        if report["format"] == "JSONL":
            lines.append(("Nonblank rows: {0}", f"{report['record_count']:,}"))
        elif report["format"] == "JSON":
            lines.append(("JSON values/array records: {0}", f"{report['record_count']:,}"))
        if report["model"]:
            model = report["model"]
            actions = model["action_counts"]
            lines.extend((
                (
                    "Model data: {0} · v{1} package · {2} Signal Catch sample(s) · actions left/neutral/right: {3}/{4}/{5}",
                    model["algorithm"], model["package_version"], f"{model['sample_count']:,}",
                    actions[-1], actions[0], actions[1],
                ),
                ("Teach quality: {0}", workspace.format_quality_summary(model.get("teach_quality"))),
                ("The ZIP was inspected without replacing the active in-memory model.",),
            ))
            review_base_version = model.get("review_base_version")
            data_version = review_base_version or model["package_version"]
            if model.get("visual_example_count", 0):
                visual_actions = model["visual_action_counts"]
                if data_version == 7:
                    visual_unit_name = "independent visual project(s)"
                else:
                    visual_unit_name = "packaged visual dataset(s)"
                lines.append((
                    "Visual teaching data only: {0} example(s) across {1} {2}, {3} confirmed label(s); actions left/neutral/right/unlabeled: {4}/{5}/{6}/{7}. Inspection did not fit or activate a visual model.",
                    f"{model['visual_example_count']:,}", f"{model['visual_project_count']:,}",
                    (visual_unit_name,), f"{model['visual_label_count']:,}",
                    visual_actions["left"], visual_actions["neutral"],
                    visual_actions["right"], visual_actions["unlabeled"],
                ))
                for project_index, project in enumerate(
                        model.get("visual_project_counts", ()), start=1):
                    unit_name = "Visual project" if data_version == 7 else "Packaged visual dataset"
                    lines.append((
                        "{0} {1}: {2} example(s), {3} confirmed label(s).",
                        (unit_name,), project_index, f"{project['examples']:,}", f"{project['labels']:,}",
                    ))
                if data_version == 6:
                    lines.append(("Import may separate a v6 dataset into region projects by normalized region.",))
            if model.get("continuous_action_min") is not None:
                lines.append((
                    "Continuous action range retained: {0} to {1}.",
                    f"{model['continuous_action_min']:+.3f}", f"{model['continuous_action_max']:+.3f}",
                ))
            lines.append((
                "Temporal policy: {0} · {1} mapped demonstration row(s).",
                model["temporal_status"], f"{model['temporal_sample_count']:,}",
            ))
            visual_count = model.get("visual_example_count", 0)
            if data_version in (6, 7):
                source_counts = model.get("sample_source_counts") or {}
                if model.get("sample_count", 0) and source_counts:
                    ai_rows = source_counts.get("reviewed_ai_annotation", 0)
                    lines.append((
                        "PlayStyle row provenance is present; {0} explicitly reviewed AI label(s).",
                        f"{ai_rows:,}",
                    ))
                elif visual_count:
                    lines.append(("Visual example rows carry their own input-source labels; "
                                  "the PlayStyle source category does not describe those rows.",))
                elif model.get("sample_count", 0):
                    lines.append(("PlayStyle per-row provenance is unavailable.",))
                if model.get("sample_count", 0):
                    lines.append(("PlayStyle source category: {0}.", model["source_category"]))
                lines.append((
                    "Export scope: {0}. PlayStyle sample times are relative seconds; visual times are relative milliseconds within each segment. Neither stores wall-clock timestamps.",
                    model["consent_scope"],
                ))
            else:
                if model.get("sample_source_counts") is not None:
                    ai_rows = model["sample_source_counts"].get("reviewed_ai_annotation", 0)
                    lines.append((
                        "Per-row provenance is present; {0} explicitly reviewed AI label(s).",
                        f"{ai_rows:,}",
                    ))
                lines.append((
                    "Source category: {0} · export scope: {1} · sample times are relative elapsed seconds, not wall-clock timestamps.",
                    model["source_category"], model["consent_scope"],
                ))
            review = model.get("review_summary")
            if review is not None:
                lines.append((
                    "Review validated v8 from v{0}. {1} completed, {2} interrupted and {3} with unknown round status. "
                    "AI modes include {4} local, {5} cloud and {6} not recorded. "
                    "These fields are unverified claims from the saved file.\n\n",
                    review_base_version, review["completed"], review["interrupted"], review["round_unknown"],
                    review["ai_local"], review["ai_cloud"], review["ai_unknown"],
                ))
        if external_change:
            lines.append(("Disk SHA-256 differs from the open editor snapshot; reload or compare before saving.",))
        if report["issues"]:
            if is_zip:
                lines.append(("The ZIP did not pass validation or changed during inspection.",))
            else:
                lines.append(("Issues: {0}", "; ".join(report["issues"][:8])))
        else:
            lines.append(("Content hash and supported data format checks completed; SHA-256 does not prove authorship.",))
        self._set_localized_details(*lines)
        subject = language.text("Learning ZIP") if is_zip else path.name
        self._set_status(language.text("Inspected {0} without changing it.").format(subject))

    def _invalidate_workspace_analysis(self):
        self._workspace_analysis = None

    def analyze_workspace(self):
        # OpenAI-Codex_SourceCode04: keep Tk and drafts outside the read-only worker.
        if self.active_root is None:
            self._set_status("Select a workspace root first.")
            return
        if getattr(self, "_workspace_analysis", None) is not None or self.import_in_progress:
            return
        from shadowplayer_worker.app.learning_read_ui import (
            WorkspaceReadTimeout, ZipReadBusy, ZipReadCancelled, ZipReadFailed, read_workspace_responsively,
        )

        root, shell = self.active_root, self.shell
        self._set_status(language.text("Analyzing workspace…"))
        ticket = self._workspace_analysis = object()

        def current():
            try:
                return (self._workspace_analysis is ticket and self.shell is shell
                        and self.active_root == root and not self.import_in_progress
                        and bool(shell.winfo_exists()) and bool(shell.winfo_viewable()))
            except Exception:
                return False

        try:
            summary = read_workspace_responsively(shell, workspace.summarize_workspace, root, current=current)
            if not current():
                return
        except ZipReadCancelled:
            if current():
                self._workspace_analysis = None
                self._set_status(language.text("Workspace analysis cancelled."))
            return
        except (ZipReadBusy, WorkspaceReadTimeout, ZipReadFailed) as error:
            if current():
                self._workspace_analysis = None
                message = (
                    "A workspace read is already in progress. Try again when it finishes."
                    if isinstance(error, ZipReadBusy) else
                    "Workspace analysis timed out. No files were changed."
                    if isinstance(error, WorkspaceReadTimeout) else
                    "Workspace analysis could not be completed. No files were changed."
                )
                self._set_status(language.text(message))
            return
        finally:
            if self._workspace_analysis is ticket:
                self._workspace_analysis = None
        counts = summary["model_action_counts"]
        lines = [
            ("Learning data: {0} files · {1} bytes scanned",
             summary["files_scanned"], f"{summary['bytes_scanned']:,}"),
            ("JSON: {0} valid / {1} invalid", summary["valid_json_files"], summary["invalid_json_files"]),
            ("JSONL: {0} nonblank rows / {1} invalid rows",
             summary["jsonl_records"], summary["jsonl_invalid_lines"]),
            ("Learning ZIPs: {0} valid / {1} invalid · {2} model samples",
             summary["valid_models"], summary["invalid_models"], summary["model_samples"]),
            ("SQLite databases: {0} valid / {1} invalid · {2} rows",
             summary["valid_sqlite_databases"], summary["invalid_sqlite_databases"], f"{summary['sqlite_rows']:,}"),
            ("ZIP action rows left/neutral/right: {0}/{1}/{2}", counts[-1], counts[0], counts[1]),
            (
                "Visual teaching data: {0} example(s), {1} dataset/project-scoped confirmed label entries "
                "across {2} packaged visual dataset(s) and {3} independent visual project(s). "
                "These counts exclude Signal Catch samples.",
                summary["visual_examples"], summary["visual_labels"],
                summary["visual_datasets"], summary["visual_projects"],
            ),
            ("Skipped: {0} by analysis bounds · {1} sensitive paths · {2} links",
             summary["skipped_files"], summary["skipped_sensitive"], summary["skipped_links"]),
        ]
        if summary["model_continuous_action_min"] is not None:
            lines.append((
                "Continuous action range across scanned ZIPs: {0} to {1}.",
                f"{summary['model_continuous_action_min']:+.3f}",
                f"{summary['model_continuous_action_max']:+.3f}",
            ))
        if summary["truncated"]:
            lines.append(("Statistics reached a file, byte, or tree-scan limit; displayed totals are partial.",))
        lines.append(self._active_model_message())
        self._set_localized_details(*lines)
        self._set_status("Read-only workspace statistics calculated; files and model state were not changed.")

    def _active_model_description(self):
        return _workspace_message(self._active_model_message())

    def _active_model_message(self):
        model = self.get_model() if self.get_model is not None else None
        strategy = self.get_active_strategy() if self.get_active_strategy is not None else "PlayStyle"
        temporal_selected = strategy == "Temporal"
        sample_count = getattr(model, "sample_count", 0)
        if not sample_count and not temporal_selected:
            return ("Active model: none · Train a varied in-app Teach sample set or load a validated learning ZIP.",)
        playstyle_ready = getattr(model, "ready", False) is True
        readiness = "ready" if playstyle_ready else "not trained / insufficient action diversity"
        source = self.get_model_source() if self.get_model_source is not None else None
        source_label = Path(source).name if source else ("in-memory Teach session",)
        samples = ()
        if sample_count:
            samples = model.trained_samples() if playstyle_ready else model.recorded_samples()
        action_summary = workspace.summarize_model_actions(samples)
        actions = action_summary["action_counts"]
        temporal_model = self.get_temporal_model() if self.get_temporal_model is not None else None
        if temporal_selected:
            runtime_getter = getattr(self, "get_temporal_runtime_policy", None)
            if runtime_getter is None or runtime_getter() is None:
                readiness = "Unavailable"
                algorithm = ("unavailable (Temporal is selected; no fallback is used)",)
            else:
                readiness = "ready"
                algorithm = workspace.model_algorithm(model, samples, temporal_model)
        else:
            algorithm = workspace.model_algorithm(model, samples, None)
        optional_temporal = ""
        if temporal_model is not None and strategy != "Temporal":
            temporal_name = temporal_model.to_dict().get("algorithm", "unknown")
            optional_temporal = (" · opt-in Temporal {0} is loaded but not selected", temporal_name)
        continuous = ""
        if action_summary["continuous_action_min"] is not None:
            continuous = (
                " · continuous action range {0} to {1}",
                f"{action_summary['continuous_action_min']:+.3f}",
                f"{action_summary['continuous_action_max']:+.3f}",
            )
        return (
            "Active strategy: {0} · algorithm {1} · {2} samples · {3} · source {4} · left/neutral/right "
            "{5}/{6}/{7}{8}{9} · sample times are relative elapsed seconds; no wall-clock timestamp is stored.",
            strategy, algorithm, sample_count, (readiness,), source_label,
            actions[-1], actions[0], actions[1], continuous, optional_temporal,
        )

    def update_active_model(self):
        self.active_model_var.set(self._active_model_description())

    def create_file(self):
        folder = self._target_folder()
        if folder is None:
            return
        name = self.simpledialog.askstring("New data file", "Enter a .json or .jsonl file name:", parent=self._parent())
        if name is None:
            return
        try:
            root = self.active_root
            self._register_current_root(root)
            path = workspace.create_file(root, folder, name, "")
            relative = path.relative_to(root).as_posix()
            self._record_paths_step(
                "create_file", root, ((None, relative),), target=relative, count=1,
            )
            self.refresh_tree(select_root=root)
            self._open_path(root, path)
            self._set_status(language.text("Created {0} without replacing existing files.").format(path))
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def create_folder(self):
        folder = self._target_folder()
        if folder is None:
            return
        name = self.simpledialog.askstring("New folder", "Enter a folder name:", parent=self._parent())
        if name is None:
            return
        try:
            root = self.active_root
            self._register_current_root(root)
            path = workspace.create_folder(root, folder, name)
            relative = path.relative_to(root).as_posix()
            self._record_paths_step(
                "create_folder", root, ((None, relative),), target=relative, count=1,
            )
            self.refresh_tree(select_root=root)
            self._set_status(language.text("Created folder {0}.").format(path))
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def _open_path(self, root, path):
        if Path(path).suffix.casefold() == ".sqlite3":
            self._open_database(root, path)
            return
        key = self._key(path)
        if key in self.documents:
            self._select_programmatic_editor(self.documents[key]["tab"])
            return
        document = workspace.open_document(root, path)
        self._create_editor(document)

    def _open_database(self, root, path):
        self._register_current_root(root)
        store = self._workspace_store()
        document = store.open_database(root, path)
        key = self._key(document.path)
        existing = self.database_panels.get(key)
        if existing is not None:
            self._select_programmatic_editor(existing.tab)
            self._show_workspace_pane("editor")
            return existing
        self._remove_empty_editor()
        from shadowplayer_worker.app.learning_database_ui import LearningDatabaseEditor
        panel = LearningDatabaseEditor(
            self, root, document.path, document,
            lambda action, target, before, after, scope, count: self._record_step(
                action, root, target, before, after, scope=scope, count=count,
            ),
        )
        self.database_panels[key] = panel
        self._select_programmatic_editor(panel.tab)
        self._show_workspace_pane("editor")
        self._last_editor_tab = panel.tab
        self._editor_tab_changed()
        self._set_status(f"Opened {document.path.name} with database validation; payload values remain in the selected database.")
        return panel

    def open_selected_database(self):
        try:
            root, path, is_directory = self._selected_path()
            if is_directory or path.suffix.casefold() != ".sqlite3":
                raise workspace.WorkspaceError("Select one .sqlite3 file to open its validated database table.")
            self._open_database(root, path)
        except (OSError, ValueError) as error:
            self._set_status(f"Database open failed without changing the file. {error}")

    def create_database_dialog(self):
        if self.active_root is None:
            self._set_status("Select a game-data folder before creating a SQLite database.")
            return
        if not self._before_file_dialog():
            return
        folder = self._target_folder()
        if folder is None:
            return
        root = self.active_root
        name = self.simpledialog.askstring(
            "Create SQLite database", "Enter a new .sqlite3 file name:", parent=self._parent(),
        )
        if name is None:
            self._set_status("Database creation cancelled; no file or Step was created.")
            return
        try:
            name = workspace._validate_name(name)
            if Path(name).suffix.casefold() != ".sqlite3":
                raise workspace.WorkspaceError("Use a .sqlite3 file name for a learning database")
            self._assert_transfer_context(root, folder)
            candidate = workspace.resolve_in_root(root, folder / name, allow_missing=True)
            steps = self._steps_api()
            relative = candidate.relative_to(root).as_posix()
            before = steps.file_snapshot(relative, present=False, size_bytes=None)
            document = self._workspace_store().create_database(root, candidate)
            after = steps.file_snapshot(relative, present=True, size_bytes=document.snapshot.size)
            self._record_step(
                "create_database", root, relative, before, after, scope="saved", count=1,
            )
            self.refresh_tree(select_root=root)
        except (OSError, ValueError) as error:
            self._set_status(f"Database was not created. {error}")
            return
        try:
            self._open_database(root, document.path)
        except (OSError, ValueError) as error:
            self._set_status(
                f"Created {relative}, but the database table could not be opened. "
                f"The file remains in the selected game folder. {error}"
            )
            return
        self._set_status(f"Created and opened {relative} in the selected game folder.")

    def open_steps(self):
        root = self.active_root
        if root is None:
            self._set_status("Select a game-data folder before opening its Steps.")
            return
        try:
            self._register_current_root(root)
            store = self._workspace_store()
            game_id = store.game_identity(root)
            history_module = self._steps_api()
            existing = self.step_views.get(game_id)
            if existing is not None:
                self._select_programmatic_editor(existing.tab)
                self._show_workspace_pane("editor")
                return
            self._remove_empty_editor()
            from shadowplayer_worker.app.learning_steps_ui import LearningStepsView
            view = LearningStepsView(self, root, game_id, self.step_history)
            self.step_views[game_id] = view
            self._select_programmatic_editor(view.tab)
            self._show_workspace_pane("editor")
            self._last_editor_tab = view.tab
            self._editor_tab_changed()
        except (OSError, ValueError) as error:
            self._set_status(f"Steps could not be opened. {error}")

    def _open_selected_for_action(self):
        try:
            root, path, is_directory = self._selected_path()
            if is_directory:
                return None
            return root, path
        except (OSError, ValueError) as error:
            self._set_status(str(error))
            return None

    def _affected_states(self, root, path):
        return [state for state in self.documents.values()
                if state["document"].root == root
                and (state["document"].path == path or path in state["document"].path.parents)]

    def _ensure_database_tabs_closed(self, root, paths):
        if isinstance(paths, (str, os.PathLike)):
            paths = (paths,)
        selected = tuple(Path(path) for path in paths)
        affected = tuple(
            panel for panel in self.database_panels.values()
            if panel.root == root
            and any(panel.path == path or path in panel.path.parents for path in selected)
        )
        if affected:
            targets = ", ".join(
                panel.path.relative_to(root).as_posix() for panel in affected[:4]
            )
            if len(affected) > 4:
                targets += f", and {len(affected) - 4} more"
            raise workspace.WorkspaceConflict(
                "Close the open SQLite tab(s) before renaming, moving, or recovering "
                f"the selected database path(s): {targets}."
            )

    def open_file_from_tree(self):
        opened = self._open_selected_for_action()
        if opened:
            root, path = opened
            self._open_path(root, path)

    def _rebase_states(self, source, destination, states):
        for state in states:
            old_path = state["document"].path
            relative = old_path.relative_to(source)
            new_path = destination / relative
            new_document = workspace.open_document(state["document"].root, new_path)
            self.documents.pop(self._key(old_path), None)
            state["document"] = new_document
            self.documents[self._key(new_path)] = state
            self.editor_path_var.set(
                f"{self._root_display_label(state['document'].root)} · "
                f"{new_path.relative_to(state['document'].root).as_posix()}"
            )
            self._sync_dirty(state)

    def _check_relocation_states(self, states):
        dirty = [state for state in states if self._is_dirty(state)]
        if dirty:
            answer = self.messagebox.askyesnocancel(
                "Unsaved data before move",
                "Move or rename these open files? Yes saves first; No keeps the unsaved text open at the new path; Cancel stops the operation.",
                parent=self._parent(), default="cancel",
            )
            if answer is None:
                return False
            if answer:
                for state in dirty:
                    if not self._save_state(state):
                        return False
        return all(self._current_path_for_state(state) for state in states)

    def rename_selected(self):
        try:
            root, source, is_directory = self._selected_path()
            if source == root:
                raise workspace.WorkspaceError("A selected root cannot be renamed here")
            new_name = self.simpledialog.askstring("Rename item", "Enter the new name:", initialvalue=source.name,
                                                   parent=self._parent())
            if new_name is None:
                return
            self._ensure_database_tabs_closed(root, (source,))
            states = self._affected_states(root, source)
            if (states and not is_directory
                    and Path(new_name).suffix.casefold() not in workspace.EDITABLE_SUFFIXES):
                raise workspace.WorkspaceError("An open editor tab can only be renamed to .json or .jsonl")
            if not self._check_relocation_states(states):
                return
            target_preview = source.parent / new_name
            if not self.messagebox.askyesno(
                "Confirm rename", f"Rename:\n{source}\n\nTo:\n{target_preview}\n\nExisting items are never overwritten.",
                parent=self._parent(),
            ):
                return
            if self.active_root != root or self._selected_path()[:2] != (root, source):
                raise workspace.WorkspaceConflict("The selected game or item changed during rename confirmation")
            self._ensure_database_tabs_closed(root, (source,))
            self._register_current_root(root)
            target = workspace.rename_entry(root, source, new_name)
            self._rebase_states(source, target, states)
            self._record_paths_step(
                "rename_item", root,
                ((source.relative_to(root).as_posix(), target.relative_to(root).as_posix()),),
                target=target.relative_to(root).as_posix(), count=1,
            )
            self.refresh_tree()
            self._set_status(language.text("Renamed to {0}.").format(target))
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def move_selected(self):
        try:
            views = self._selected_views()
            if not views:
                raise workspace.WorkspaceError("Select one or more files or folders to move")
            root = views[0][0]
            paths = tuple(view[1] for view in views)
            if any(view[0] != root for view in views) or any(path == root for path in paths):
                raise workspace.WorkspaceError("Move selected items from one workspace root; roots cannot be moved")
            self._ensure_database_tabs_closed(root, paths)
            if not self._before_file_dialog():
                return
            destination = self.filedialog.askdirectory(
                parent=self._parent(), title="Choose a destination inside the selected root",
                initialdir=str(root), mustexist=True,
            )
            if not destination:
                return
            destination = workspace.resolve_in_root(root, destination)
            plan = workspace.plan_move_entries(root, paths, destination)
            states_by_source = [(source, self._affected_states(root, source)) for source in paths]
            states = list({id(state): state for _source, affected in states_by_source for state in affected}.values())
            if not self._check_relocation_states(states):
                return
            targets = "\n".join(f"{source}  →  {target}" for source, target in plan[:8])
            if len(plan) > 8:
                targets += f"\n…and {len(plan) - 8} more item(s)"
            if not self.messagebox.askyesno(
                "Confirm move", language.text("Move {0} item(s) within the selected root?\n\n{1}\n\nExisting items are never overwritten. A failed batch is rolled back.").format(len(paths), targets),
                parent=self._parent(),
            ):
                return
            if self.active_root != root or self._selected_views() != views:
                raise workspace.WorkspaceConflict("The selected game or items changed during move confirmation")
            self._ensure_database_tabs_closed(root, paths)
            self._register_current_root(root)
            if workspace.plan_move_entries(root, paths, destination) != plan:
                raise workspace.WorkspaceConflict("The move preview changed; review the current items again")
            moved = workspace.move_entries(root, paths, destination)
            for source, target, affected in zip(paths, moved, (item[1] for item in states_by_source)):
                self._rebase_states(source, target, affected)
            changes = tuple(
                (source.relative_to(root).as_posix(), target.relative_to(root).as_posix())
                for source, target in zip(paths, moved)
            )
            self._record_paths_step(
                "move_items", root, changes, target=destination.relative_to(root).as_posix(),
                count=len(moved),
            )
            self.checked_paths.clear()
            self.refresh_tree(select_root=root)
            self._set_status(language.text(
                "Moved {0} item(s). Existing paths were not overwritten."
            ).format(len(moved)))
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def delete_selected(self):
        self._run_draft_action(self._move_selected_to_recovery)

    def _move_selected_to_recovery(self, confirmation):
        try:
            views = self._selected_views()
            if not views:
                raise workspace.WorkspaceError("Select one or more files or folders to move to recovery")
            root = views[0][0]
            if any(view[0] != root or view[1] == root for view in views):
                raise workspace.WorkspaceError("Delete selected items from one workspace root; roots cannot be deleted")
            selection = tuple(view[1] for view in views)
            self._ensure_database_tabs_closed(root, selection)
            plan = workspace.plan_recovery(root, selection)
            paths = plan.paths
            self._ensure_database_tabs_closed(root, paths)
            states = list({
                id(state): state
                for path in paths
                for state in self._affected_states(root, path)
            }.values())
            checked_before_save = False

            def target_current():
                if self.active_root != root or self._selected_views() != views:
                    return confirmation.changed()
                self._ensure_database_tabs_closed(root, paths)
                plan.check_targets()
                return all(self._current_path_for_state(state) for state in states)

            def save_for_recovery(state, *, before_commit):
                nonlocal checked_before_save
                if not checked_before_save:
                    plan.check_current(root, selection)
                    checked_before_save = True
                previous = state["document"]
                plan.check_save_target(previous)
                # The authorized save records its own Step even if Recovery is later cancelled.
                if not self._save_state(state, before_commit=before_commit):
                    return False
                saved = state["document"]
                if saved.snapshot != previous.snapshot:
                    plan.note_saved_document(saved)
                return True

            if not confirmation.current() or not target_current():
                return
            preview = "\n".join(str(path) for path in paths[:8])
            if len(paths) > 8:
                preview += "\n" + language.text("…and {0} more item(s)").format(len(paths) - 8)
            if self.messagebox.askyesno(
                "Move to recoverable workspace trash?",
                _workspace_dialog_text(
                    "Move {0} item(s) to the recovery folder? Nothing is permanently deleted.\n\n{1}\n\nA failed batch is rolled back. Use Recycle bin to restore individual items or Undo delete for the latest batch.",
                    len(paths), preview,
                ),
                parent=self._parent(), default="no",
            ) is not True:
                return
            if not confirmation.current() or not target_current():
                return
            if not _confirm_final_removal(self.messagebox, self._parent()):
                return
            if not confirmation.resolve(
                states, (),
                "Save edited files into recovery first, or discard their unsaved text and recover the last saved versions?",
                target_current=target_current, defer_discard=True, save_state=save_for_recovery,
            ):
                return
            if not confirmation.current() or not target_current():
                return
            self._register_current_root(root)
            if not confirmation.current():
                return
            trashed = workspace.trash_entries(root, selection, expected=plan)
            changes = tuple((path.relative_to(root).as_posix(), None) for path in paths)
            self._record_paths_step(
                "move_to_recovery", root, changes, target="recoverable workspace trash",
                count=len(trashed),
            )
            self.checked_paths.clear()
            for state in states:
                if self._is_dirty(state):
                    self._record_draft_step(state)
                self._close_state_now(state)
            self.refresh_tree(select_root=root)
            self._set_status(language.text(
                "Moved {0} item(s) to recoverable workspace trash; no data was permanently deleted."
            ).format(len(trashed)))
        except workspace.RecoveryConflict:
            confirmation.changed()
        except (OSError, ValueError) as error:
            self._set_status(_workspace_error_text(str(error)))

    def undo_delete(self):
        if self.active_root is None:
            return
        try:
            root = self.active_root
            self._register_current_root(root)
            before_items = workspace.list_recoverable_deletions(root)
            restored = workspace.undo_last_delete(root)
            after_items = workspace.list_recoverable_deletions(root)
            remaining = {
                (item["bucket_id"], item["relative_path"])
                for item in after_items
            }
            restored_items = tuple(
                item for item in before_items
                if (item["bucket_id"], item["relative_path"]) not in remaining
            )
            relative_paths = tuple(item["relative_path"] for item in restored_items)
            if not relative_paths:
                relative_paths = (restored.relative_to(root).as_posix(),)
            changes = tuple((None, Path(relative).as_posix()) for relative in relative_paths)
            self._record_paths_step(
                "undo_recovery_batch", root, changes,
                target=Path(relative_paths[0]).as_posix(), count=len(relative_paths),
            )
            self.refresh_tree(select_root=root)
            self._set_status(language.text(
                "Restored {0}; no existing path was overwritten."
            ).format(restored))
        except (OSError, ValueError) as error:
            self._set_status(str(error))

    def open_recycle_bin(self):
        if self.active_root is None:
            self._set_status("Select a workspace root first.")
            return
        root = self.active_root
        title = ("Recycle bin — {0}", root.name)
        dialog = self._open_workspace_dialog(_workspace_message(title))
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(1, weight=1)
        columns = ("kind", "deleted")
        tree = self.ttk.Treeview(dialog, columns=columns, show=("tree", "headings"),
                                 selectmode="browse", height=1)
        headings = (("#0", "Original path"), ("kind", "Item"), ("deleted", "Moved to recovery"))
        tree.column("#0", width=390, stretch=True)
        tree.column("kind", width=100, stretch=False)
        tree.column("deleted", width=190, stretch=False)
        tree.grid(row=1, column=0, sticky="nsew", padx=8, pady=4)
        scroll_y = self.ttk.Scrollbar(dialog, orient="vertical", command=tree.yview)
        scroll_x = self.ttk.Scrollbar(dialog, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        scroll_y.grid(row=1, column=1, sticky="ns", pady=4)
        scroll_x.grid(row=2, column=0, sticky="ew", padx=8)
        feedback_message = ("Items are recoverable. This view has no permanent-delete action.",)
        feedback = self.tk.StringVar()
        feedback_label = _fit_label(self.ttk.Label(dialog, textvariable=feedback, wraplength=240, justify="left"))
        feedback_label.grid(row=3, column=0, columnspan=2, sticky="ew", padx=8)
        items_by_id = {}
        dates_by_id = {}

        def row_values(item, moved_at, code):
            kind = "Folder" if item["is_directory"] else "File"
            date = language.text("Unavailable", code) if moved_at is None else moved_at
            return _workspace_item_kind(kind, code), date

        def refresh_locale(code):
            dialog.title(_workspace_message(title, code))
            for column, heading in headings:
                tree.heading(column, text=language.text(heading, code))
            for iid, item in items_by_id.items():
                tree.item(iid, values=row_values(item, dates_by_id[iid], code))
            feedback.set(_workspace_message(feedback_message, code))

        def set_feedback(message, *values):
            nonlocal feedback_message
            feedback_message = (message, *values)
            feedback.set(_workspace_message(feedback_message))

        def refresh_items():
            tree.delete(*tree.get_children(""))
            items_by_id.clear()
            dates_by_id.clear()
            try:
                items = workspace.list_recoverable_deletions(root)
            except (OSError, ValueError) as error:
                set_feedback("Could not read recovery metadata. {0}", str(error))
                return
            for index, item in enumerate(items):
                iid = f"recovery-{index}"
                try:
                    moved_at = datetime.fromtimestamp(item["deleted_ns"] / 1_000_000_000).astimezone().strftime("%Y-%m-%d %H:%M:%S")
                except (OSError, OverflowError, ValueError):
                    moved_at = None
                tree.insert("", "end", iid=iid, text=item["relative_path"],
                            values=row_values(item, moved_at, language.current()))
                items_by_id[iid] = item
                dates_by_id[iid] = moved_at
            set_feedback("{0} recoverable item(s). Restore is explicit; files are never overwritten.", len(items))

        def restore_selected():
            selected = tree.selection()
            if not selected or selected[0] not in items_by_id:
                set_feedback("Select a recovery item to restore.")
                return
            item = items_by_id[selected[0]]
            try:
                before_relative = item["relative_path"]
                restored = workspace.restore_recoverable_item(
                    root, item["bucket_id"], item["relative_path"],
                )
            except (OSError, ValueError) as error:
                set_feedback("Restore stopped; the recovery item remains available. {0}", str(error))
                return
            refresh_items()
            self.refresh_tree(select_root=root)
            self._record_paths_step(
                "restore_recovery_item", root,
                ((None, Path(before_relative).as_posix()),),
                target=Path(before_relative).as_posix(), count=1,
            )
            set_feedback("Restored {0}; no existing path was overwritten.", restored)

        actions = self.ttk.Frame(dialog, style="Panel.TFrame")
        actions.grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=8)
        restore = self._workspace_dialog_button(actions, "Restore selected", restore_selected)
        close = self._workspace_dialog_button(actions, "Close", dialog.destroy)
        _wrap_controls(actions, (restore, close))
        tree._shadowplayer_refresh_choice_labels = refresh_locale
        refresh_items()
        refresh_locale(language.current())

    def export_selected(self):
        return self._run_workspace_export("batch")

    @property
    def import_in_progress(self):
        """Allow the app to reject close requests before opening other confirmations."""
        return getattr(self, "_import_context", None) is not None

    def _import_blocked(self, allowed=None):
        active = getattr(self, "_import_context", None)
        if active is None or active is allowed:
            return False
        if getattr(active, "exporting", False):
            self._export_status("A workspace export is in progress. Wait for it to finish.")
        else:
            self._import_status("Another learning import is in progress. Wait for it to finish.")
        return True

    def _import_status(self, key, *args, scan_notice=""):
        try:
            result = _import_text(key, *args)
            self._set_status(f"{result} {scan_notice}" if scan_notice else result)
        except self.tk.TclError:
            pass  # A completed copy stays complete even if its owner has closed.

    def _run_workspace_import(self, choose_sources, *, dropped=False):
        from shadowplayer_worker.app.learning_import_ui import (
            ImportBusy, ImportCommittedWarning, import_in_progress, run_import_dialog,
        )

        if self._zip_inspection_busy() or self._root_switch_in_progress:
            return False
        if self._import_blocked() or getattr(self, "_confirming_pending_changes", False):
            return False
        # The caller's Tk dialog can be gone while its cancelled preflight still owns the slot.
        if import_in_progress():
            self._import_status("Another learning import is in progress. Wait for it to finish.")
            return False
        if self.active_root is None or self._target_folder() is None:
            self._import_status("Select a workspace root first.")
            return False

        context = _WorkspaceImportContext(self)
        if context.root not in context.roots or not context.current(self):
            self._import_status("The workspace view changed during import.")
            return False
        self.cancel_tree_refresh()
        self._import_context = context
        traces = []
        publication = None
        committed_targets = ()

        def invalidate(*_args):
            context.invalid = True

        def current():
            return self._import_context is context and context.current(self)

        def confirm_context(plan):
            if not current() or plan.root != context.root or plan.destination != context.destination:
                raise workspace.WorkspaceConflict("The workspace view changed during import.")
            return True

        def on_committed(plan, targets):
            nonlocal committed_targets
            if committed_targets:
                raise workspace.WorkspaceConflict("The import Step was already recorded.")
            committed_targets = targets
            changes = tuple(
                (self._step_path(plan.root, item.source), target.relative_to(plan.root).as_posix())
                for item, target in zip(plan.items, targets, strict=True)
            )
            recorded_target = targets[0] if len(targets) == 1 and not dropped else plan.destination
            if self._record_paths_step(
                "import_items", plan.root, changes, count=len(targets),
                target=recorded_target.relative_to(plan.root).as_posix(),
            ) is None:
                self._pending_step_warning = None
                raise workspace.WorkspaceError("The import Step could not be recorded.")

        def report_saved_warning(targets):
            self._pending_step_warning = None
            self._import_status("Imported {0} item(s). Copies are saved. Review Steps and refresh the workspace.",
                                len(targets))

        def publish(result):
            nonlocal publication
            if not current():
                raise workspace.WorkspaceConflict("The workspace view changed during import.")
            publication = self._render_workspace_tree(
                context.roots, result, context.root,
                prefix=self._next_tree_prefix(), import_context=context,
            )
            return publication

        try:
            for option in (self.query_var, self.filter_var, self.sort_var,
                           self.scope_var, self.selection_mode_var):
                traces.append((option, option.trace_add("write", invalidate)))
            self._invalidate_zip_inspection()
            self._update_controls()
            if not self._before_file_dialog(import_context=context):
                return False
            if not current():
                self._import_status("The workspace view changed during import.")
                return False
            if import_in_progress():
                raise ImportBusy
            sources = tuple(choose_sources())
            if not sources:
                self._import_status("Import cancelled; sources and workspace files were unchanged.")
                return False
            if not current():
                self._import_status("The workspace view changed during import.")
                return False
            arguments = (context.root, context.destination, sources, context.roots)
            query, filter_kind, sort_by, scope = context.options
            targets = run_import_dialog(
                self._parent(),
                preflight=partial(_plan_workspace_import, *arguments),
                confirm_context=confirm_context,
                commit=partial(_commit_workspace_import, *arguments),
                on_committed=on_committed,
                scan=partial(
                    _scan_workspace_tree, self._roots_to_scan(context.roots, context.root, scope),
                    (query, filter_kind, sort_by), required_root=context.root,
                ),
                publish=publish,
                current=current,
            )
            if targets is None:
                if committed_targets:
                    report_saved_warning(committed_targets)
                    return True
                key = ("Import cancelled; sources and workspace files were unchanged." if current()
                       else "The workspace view changed during import.")
                self._import_status(key)
                return False
            committed_targets = targets
            self._import_status(
                "Imported {0} item(s) into {1}; sources remain in place.",
                len(targets), context.destination, scan_notice=context.scan_notice,
            )
            return True
        except ImportBusy:
            self._import_status("Another learning import is in progress. Wait for it to finish.")
            return False
        except ImportCommittedWarning as warning:
            committed_targets = warning.targets
            report_saved_warning(committed_targets)
            return True
        except Exception as error:
            if committed_targets:
                report_saved_warning(committed_targets)
                return True
            if isinstance(error, self.tk.TclError):
                return False
            if not isinstance(error, (OSError, TypeError, ValueError)):
                raise
            detail = str(error)
            if detail == "The workspace view changed during import.":
                self._import_status(detail)
            else:
                if detail in (
                    "The selected game folder is no longer connected",
                    "The selected import destination changed.",
                    "The import preview changed. Review the current items again.",
                    "Transfers from or containing another open game folder are blocked. "
                    "Choose a file outside all other open games or close that game first.",
                ):
                    detail = _import_text(detail)
                else:
                    detail = _workspace_error_text(detail)
                self._import_status("Import could not be completed. {0}", detail)
            return False
        finally:
            try:
                if publication is not None:
                    publication.close()
            except Exception:
                if committed_targets:
                    report_saved_warning(committed_targets)
            finally:
                for option, trace in traces:
                    try:
                        option.trace_remove("write", trace)
                    except self.tk.TclError:
                        pass
                self._import_context = None
                try:
                    if context.shell.winfo_exists():
                        self._update_controls()
                except self.tk.TclError:
                    pass
                except Exception:
                    if committed_targets:
                        report_saved_warning(committed_targets)

    def import_file_dialog(self):
        self._run_workspace_import(lambda: self.filedialog.askopenfilenames(
            parent=self._parent(),
            title=_import_text("Import copies into the selected workspace"),
            filetypes=(
                (_import_text("Learning data and package files"), "*.json *.jsonl *.sqlite3 *.zip"),
                (_import_text("All files"), "*.*"),
            ),
        ))

    def import_folder_dialog(self):
        def choose():
            source = self.filedialog.askdirectory(
                parent=self._parent(), title=_import_text("Choose a folder to copy"), mustexist=True,
            )
            return (source,) if source else ()
        self._run_workspace_import(choose)

    def handle_drop(self, paths):
        """Return success only once the approved native drop has committed."""
        return self._run_workspace_import(lambda: paths, dropped=True)


    def export_file_dialog(self):
        return self._run_workspace_export("file")

    def export_folder_dialog(self):
        return self._run_workspace_export("folder")

    def _export_has_drafts(self, root, entries):
        paths = tuple(path for path, _ in entries)

        def included(path):
            return path in paths or any(parent in paths for parent in path.parents)

        return (
            any(state["document"].root == root and included(state["document"].path)
                and self._is_dirty(state) for state in self.documents.values())
            or any(panel.root == root and included(panel.path)
                   and panel.has_unsaved_row_draft() is not False
                   for panel in self.database_panels.values())
        )

    def _export_status(self, key, *args):
        try:
            self._set_status(language.text(key).format(*args))
        except self.tk.TclError:
            pass  # Report only through a live owner; copies already committed stay saved.

    def _run_workspace_export(self, kind):
        from shadowplayer_worker.app.learning_import_ui import (
            ExportCommittedWarning, ImportBusy, import_in_progress, run_export_dialog,
        )

        if (self._root_switch_in_progress or self._import_blocked()
                or getattr(self, "_confirming_pending_changes", False)):
            return False
        if self._zip_inspection_busy():
            self._export_status("Wait for the current ZIP read before exporting.")
            return False
        if import_in_progress():
            self._export_status("A workspace transfer is in progress. Wait for it to finish.")
            return False
        context = _WorkspaceImportContext(self, exporting=True)
        views = context.views if kind == "batch" else context.views[:1]
        if (not views or context.root not in context.roots
                or any(root != context.root or source == root for root, source, _ in views)):
            self._export_status("Select files or folders from one open game folder to export.")
            return False
        if kind == "file" and views[0][2]:
            self._export_status("Select a file to export.")
            return False
        if kind == "folder" and not views[0][2]:
            self._export_status("Select a folder to export.")
            return False
        if not context.current(self):
            self._export_status("The export selection or destination changed. Review it again.")
            return False

        root = context.root
        entries = tuple((source, is_directory) for _, source, is_directory in views)
        single_file = kind == "file"
        self.cancel_tree_refresh()
        self._import_context = context
        traces = []
        committed_targets = ()

        def invalidate(*_args):
            context.invalid = True

        def current():
            return (self._import_context is context and context.current(self)
                    and not self._zip_inspection_busy())

        def check_current():
            if not current():
                raise workspace.WorkspaceConflict("The export selection or destination changed. Review it again.")

        def report_saved(targets):
            self._pending_step_warning = None
            self._export_status(
                "Exported {0} item(s). The copies are saved. Check the destination and Steps.",
                len(targets),
            )

        try:
            for option in (self.query_var, self.filter_var, self.sort_var,
                           self.scope_var, self.selection_mode_var):
                traces.append((option, option.trace_add("write", invalidate)))
            self._invalidate_zip_inspection()
            self._update_controls()
            if not self._before_file_dialog(import_context=context):
                return False
            check_current()
            if import_in_progress():
                raise ImportBusy
            if single_file:
                chosen = self.filedialog.asksaveasfilename(
                    parent=self._parent(), title=language.text("Export a copy outside this workspace"),
                    initialfile=entries[0][0].name, confirmoverwrite=False,
                )
            else:
                title = ("Choose an export parent folder" if kind == "folder"
                         else "Choose an empty local folder for exported copies")
                chosen = self.filedialog.askdirectory(
                    parent=self._parent(), title=language.text(title), mustexist=True,
                )
            check_current()
            if not chosen:
                self._export_status("Export cancelled; no file or Step was created.")
                return False

            destination = Path(chosen)
            has_drafts = self._export_has_drafts(root, entries)

            def confirm_context(plan):
                check_current()
                _assert_workspace_export_intent(plan, root, entries, destination, single_file=single_file)
                if self._export_has_drafts(root, entries) is not has_drafts:
                    raise workspace.WorkspaceConflict("Export draft status changed. Review the export again.")
                return True

            def on_committed(plan, targets):
                nonlocal committed_targets
                if committed_targets:
                    raise ExportCommittedWarning(committed_targets)
                committed_targets = targets
                if not current():
                    raise ExportCommittedWarning(targets)
                try:
                    changes = tuple(
                        (item.source.relative_to(root).as_posix(), str(target))
                        for item, target in zip(plan.items, targets, strict=True)
                    )
                    subject = ("external backup copy" if kind == "batch"
                               else plan.items[0].source.relative_to(root).as_posix())
                    if self._record_paths_step(
                        "export_items", root, changes, target=subject, count=len(targets),
                    ) is None:
                        raise ExportCommittedWarning(targets)
                except ExportCommittedWarning:
                    raise
                except Exception:
                    raise ExportCommittedWarning(targets) from None

            arguments = (root, entries, destination, context.roots)
            targets = run_export_dialog(
                self._parent(), preflight=partial(_plan_workspace_export, *arguments, single_file=single_file),
                confirm_context=confirm_context,
                commit=partial(_commit_workspace_export, *arguments, single_file=single_file),
                on_committed=on_committed, current=current, has_drafts=has_drafts,
            )
            if targets is None:
                if committed_targets:
                    raise ExportCommittedWarning(committed_targets)
                check_current()
                self._export_status("Export cancelled; no file or Step was created.")
                return False
            if not committed_targets or targets != committed_targets or not current():
                raise ExportCommittedWarning(committed_targets or targets)
            self._set_status(language.text(
                "Exported {0} item(s) as copies. Workspace originals were unchanged."
            ).format(len(targets)))
            return True
        except ExportCommittedWarning as warning:
            committed_targets = warning.targets
            report_saved(committed_targets)
            return True
        except ImportBusy:
            self._export_status("A workspace transfer is in progress. Wait for it to finish.")
            return False
        except workspace.ExportRollbackIncomplete:
            self._export_status("Export rollback was incomplete. Check the destination before trying again.")
            return False
        except Exception as error:
            if committed_targets:
                report_saved(committed_targets)
                return True
            if isinstance(error, self.tk.TclError):
                return False
            if not isinstance(error, (OSError, TypeError, ValueError)):
                raise
            detail = str(error)
            if not current():
                detail = "The export selection or destination changed. Review it again."
            elif detail not in (
                "The export selection or destination changed. Review it again.",
                "The connected game folders changed. Review the export again.",
                "Choose an export destination outside all connected game folders.",
                "Export draft status changed. Review the export again.",
            ):
                detail = "Export could not be completed. Check the destination before trying again."
            self._export_status(detail)
            return False
        finally:
            try:
                for option, trace in traces:
                    try:
                        option.trace_remove("write", trace)
                    except self.tk.TclError:
                        pass
            except Exception:
                if not committed_targets:
                    raise
                report_saved(committed_targets)
            finally:
                if self._import_context is context:
                    self._import_context = None
                try:
                    if context.shell.winfo_exists():
                        self._update_controls()
                except self.tk.TclError:
                    pass
                except Exception:
                    if not committed_targets:
                        raise
                    report_saved(committed_targets)

    def _set_status(self, message):
        self._invalidate_workspace_analysis()
        self._validation_status_state = None
        warning = getattr(self, "_pending_step_warning", None)
        if warning:
            message = f"{message} {warning}"
            self._pending_step_warning = None
        self.status_var.set(message)
# Signature: OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_DesktopFix01_SC04
# Signature: OpenAI-Codex_SourceCode05
