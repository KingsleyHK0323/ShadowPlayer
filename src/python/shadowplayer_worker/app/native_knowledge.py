"""Controller for the manual game knowledge workspace. Storage is supplied by the host.

OpenAI-Codex_BindingsServiceAD
OpenAI-Codex_BindingServiceAF
OpenAI-Codex_BindingTextAF
OpenAI-Codex_CatalogueImportAD
OpenAI-Codex_GamePublishAE

OpenAI-Codex_ChangeLanguageAC

OpenAI-Codex_KnowledgeService53
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
import math
import re
from uuid import uuid4

from shadowplayer_worker.workspace.game_bindings import (
    Binding, BindingLibrary, Control, GameBindings, Profile, Stroke,
)
from shadowplayer_worker.workspace.game_knowledge import (
    FieldSpec, GameKnowledge, KnowledgeError, KnowledgeLibrary, MAX_BATCH,
    _fields as _domain_fields, _value as _domain_value,
)


LANGUAGES = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
SCHEMA = "shadowplayer-knowledge-domain/1"
MAX_BYTES = 12 * 1024 * 1024
MAX_ROWS = 100
MAX_STEPS = 20_000
_UUID = re.compile(r"[0-9a-f]{32}", re.ASCII)
_ITEM_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", re.ASCII)
_KEY = re.compile(r"[a-z][a-z0-9_]{0,47}", re.ASCII)
_ACTIONS = frozenset(("create-game", "save", "delete", "create-field", "edit-field",
                      "delete-field", "new-profile", "copy-profile", "edit-profile",
                      "use-profile", "import", "restore"))
_REQUESTS = frozenset(("refresh", "edit", "field-edited", "game", "new-game", "section", "search", "filter",
                       "page", "select", "new", "save", "discard", "review-delete", "locate",
                       "preview-import", "review-export", "select-step", "review-restore",
                       "confirm", "cancel-review", "fields", "new-field", "review-delete-field",
                       "profiles", "new-profile", "copy-profile", "edit-profile", "use-profile",
                       "preview-restore-file", "restore-game", "binding-step"))


class KnowledgeServiceError(ValueError):
    """Only fixed codes cross the controller boundary."""


def _require(condition, code="invalid"):
    if not condition:
        raise KnowledgeServiceError(code)


def _string(value, limit, *, nonempty=False):
    _require(type(value) is str and len(value) <= limit, "invalid")
    try:
        value.encode("utf-8", "strict")
    except UnicodeError:
        raise KnowledgeServiceError("invalid") from None
    _require("\0" not in value and (not nonempty or bool(value.strip())), "invalid")
    return value


def _binding_text(value, limit):
    # Binding names and actions follow the single-line domain text contract.
    value = _string(value, limit, nonempty=True)
    _require(not any(ord(char) < 32 or ord(char) == 127 for char in value), "invalid")
    return value


def _game_id(value):
    _require(type(value) is str and _UUID.fullmatch(value), "invalid")
    return value


def _binding_id(value):
    # Profiles and bindings use the UUID format enforced by game_bindings.
    _require(type(value) is str and _UUID.fullmatch(value), "invalid")
    return value


def _record_id(value):
    # Match GameKnowledge and the desktop's portable item identifier contract.
    _require(type(value) is str and _ITEM_ID.fullmatch(value), "invalid")
    return value


def _step_subject(action, section, subject):
    if type(subject) is not str:
        return False
    if action in ("import", "restore"):
        return subject == ""
    if action == "create-game":
        return section == 0 and _UUID.fullmatch(subject) is not None
    if action in ("create-field", "edit-field", "delete-field"):
        return section in (0, 2) and _KEY.fullmatch(subject) is not None
    if action in ("new-profile", "copy-profile", "edit-profile", "use-profile"):
        return section == 1 and _UUID.fullmatch(subject) is not None
    if action in ("save", "delete"):
        pattern = _UUID if section == 1 else _ITEM_ID if section in (0, 2) else None
        return pattern is not None and pattern.fullmatch(subject) is not None
    return False


def _keys(value, keys):
    _require(type(value) is dict and set(value) == set(keys), "invalid")


def _json(value):
    try:
        result = json.dumps(value, ensure_ascii=False, allow_nan=False,
                            sort_keys=True, separators=(",", ":"))
        _require(len(result.encode("utf-8", "strict")) <= MAX_BYTES, "invalid")
        return result
    except (TypeError, ValueError, UnicodeError, RecursionError):
        raise KnowledgeServiceError("invalid") from None


def _parse(text):
    _string(text, MAX_BYTES)
    _require(len(text.encode("utf-8")) <= MAX_BYTES)

    def pairs(items):
        result = {}
        for key, value in items:
            _require(key not in result)
            result[key] = value
        return result

    def constant(_value):
        raise KnowledgeServiceError("invalid")

    try:
        value = json.loads(text, object_pairs_hook=pairs, parse_constant=constant)
        _json(value)
        return value
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise KnowledgeServiceError("invalid") from None


def _hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _words(en, hk, tw, cn, gb=None):
    return (en, gb or en, hk, tw, cn)


_TEXT = {
    "ready": _words("Ready", "準備就緒", "已就緒", "已就绪"),
    "filter-invalid": _words("Enter a valid field=value filter.", "請輸入有效的欄位=值篩選。", "請輸入有效的欄位=值篩選。", "请输入有效的字段=值筛选。"),
    "key-source": _words("Keyboard", "鍵盤", "鍵盤", "键盘"),
    "mouse-source": _words("Mouse", "滑鼠", "滑鼠", "鼠标"),
    "controller-source": _words("Controller", "控制器", "控制器", "控制器"),
    "no-strokes": _words("No steps", "沒有步驟", "沒有步驟", "没有步骤"),
    "invalid-strokes": _words("Check the stroke JSON.", "請核對按鍵序列 JSON。", "請核對按鍵序列 JSON。", "请核对按键序列 JSON。"),
    "more-strokes": _words("More steps", "其餘步驟", "其餘步驟", "其余步骤"),
    "choose": _words("Choose a game first.", "請先選擇遊戲。", "請先選擇遊戲。", "请先选择游戏。"),
    "invalid": _words("Check the entered values.", "請核對輸入值。", "請核對輸入值。", "请核对输入值。"),
    "unknown": _words("Unknown item", "未知項目", "未知項目", "未知项"),
    "dirty": _words("Save or discard the current draft first.", "請先儲存或捨棄目前草稿。", "請先儲存或捨棄目前草稿。", "请先保存或放弃当前草稿。"),
    "stale": _words("The data changed. Refresh and review it again.", "資料已變更。請重新整理並再次核對。", "資料已變更。請重新整理並再次核對。", "数据已更改。请刷新并重新核对。"),
    "failed": _words("The operation could not be completed.", "無法完成操作。", "無法完成操作。", "无法完成操作。"),
    "uncertain": _words("The write result is unknown. Refresh and check before continuing.", "寫入結果不明。繼續前請重新整理並核對。", "寫入結果不明。繼續前請重新整理並核對。", "写入结果不明。继续前请刷新并核对。"),
    "created_partial": _words("The game was created but knowledge initialization was not confirmed. Refresh and check.", "遊戲已建立，但無法確認資料初始化。請重新整理並核對。", "遊戲已建立，但無法確認資料初始化。請重新整理並核對。", "游戏已创建，但无法确认数据初始化。请刷新并核对。"),
    "saved": _words("Knowledge updated.", "資料庫已更新。", "知識庫已更新。", "知识库已更新。"),
    "cancelled": _words("Review cancelled.", "已取消預覽。", "已取消檢閱。", "已取消预览。"),
    "unchanged": _words("No change was made.", "未作變更。", "未作變更。", "未作更改。"),
    "review": _words("Review the proposed change", "預覽建議變更", "檢閱建議變更", "预览拟议更改"),
    "export": _words("Export to a new file", "匯出至新檔案", "匯出至新檔案", "导出至新文件"),
    "import": _words("Review import", "預覽匯入", "檢閱匯入", "预览导入"),
    "restore": _words("Review restoration", "預覽還原", "檢閱還原", "预览恢复"),
    "new": _words("New", "新增", "新增", "新增"),
    "update": _words("Update", "更新", "更新", "更新"),
    "duplicate": _words("Duplicate", "重複", "重複", "重复"),
    "error": _words("Invalid", "無效", "無效", "无效"),
    "skipped": _words("Deleted entry skipped", "已略過刪除項目", "已略過刪除項目", "已跳过删除项"),
    "conflict": _words("Conflicting binding", "配置衝突", "配置衝突", "配置冲突"),
    "samples": _words("Training samples are not part of manual knowledge.", "訓練樣本不屬於手動資料庫。", "訓練樣本不屬於手動知識庫。", "训练样本不属于手动知识库。"),
    "name": _words("Name", "名稱", "名稱", "名称"),
    "cost": _words("Cost", "費用", "費用", "费用"),
    "value": _words("Value", "數值", "數值", "数值"),
    "effect": _words("Effect", "效果", "效果", "效果"),
    "trigger": _words("Trigger condition", "觸發條件", "觸發條件", "触发条件"),
    "game-id": _words("Game ID", "遊戲識別碼", "遊戲識別碼", "游戏标识"),
    "game-name": _words("Game name", "遊戲名稱", "遊戲名稱", "游戏名称"),
    "field-key": _words("Field key", "欄位識別碼", "欄位識別碼", "字段标识"),
    "field-label": _words("Field label", "欄位名稱", "欄位名稱", "字段名称"),
    "field-kind": _words("Field type", "欄位型別", "欄位類型", "字段类型"),
    "required": _words("Required", "必填", "必填", "必填"),
    "profile-name": _words("Profile name", "配置名稱", "配置名稱", "配置名称"),
    "binding-action": _words("Action", "動作", "動作", "动作"),
    "strokes": _words("Strokes (JSON)", "按鍵序列（JSON）", "按鍵序列（JSON）", "按键序列（JSON）"),
    "strokes-help": _words("Enter ordered strokes with duration_ms and controls (source, code, slot).",
                           "輸入依序排列的按鍵及 duration_ms、controls（source、code、slot）。",
                           "輸入依序排列的按鍵及 duration_ms、controls（source、code、slot）。",
                           "输入按顺序排列的按键及 duration_ms、controls（source、code、slot）。"),
    "text": _words("Text", "文字", "文字", "文本"),
    "integer": _words("Integer", "整數", "整數", "整数"),
    "number": _words("Number", "數字", "數字", "数字"),
    "boolean": _words("Boolean", "布林值", "布林值", "布尔值"),
    "yes": _words("Yes", "是", "是", "是"),
    "no": _words("No", "否", "否", "否"),
    "manual": _words("Manual", "手動", "手動", "手动"),
    "delete": _words("Delete", "刪除", "刪除", "删除"),
    "save": _words("Save", "儲存", "儲存", "保存"),
    "create-game": _words("Create game", "建立遊戲", "建立遊戲", "创建游戏"),
    "restore-game": _words("Create game from backup", "從備份建立遊戲", "從備份建立遊戲", "从备份创建游戏"),
    "restore-path": _words("Knowledge backup JSON path", "知識備份 JSON 路徑", "知識備份 JSON 路徑", "知识备份 JSON 路径"),
    "source-id": _words("Original game ID", "原遊戲識別碼", "原遊戲識別碼", "原游戏标识"),
    "source-path": _words("Backup source", "備份來源", "備份來源", "备份来源"),
    "new-id": _words("New game ID", "新遊戲識別碼", "新遊戲識別碼", "新游戏标识"),
    "source-digest": _words("Backup SHA-256", "備份 SHA-256", "備份 SHA-256", "备份 SHA-256"),
    "catalogue": _words("Catalogue records", "圖鑑項目", "圖鑑項目", "图鉴条目"),
    "profiles": _words("Binding profiles", "按鍵配置", "按鍵配置", "按键配置"),
    "manual-records": _words("Manual records", "手動資料", "手動資料", "手动数据"),
    "restore-copy-note": _words("Create a separate game. Workspace changes, training, permissions and video are not copied.",
                                "建立獨立遊戲。不複製工作區變更、訓練、權限及影片。",
                                "建立獨立遊戲。不複製工作區變更、訓練、權限及影片。",
                                "创建独立游戏。不复制工作区更改、训练、权限和视频。"),
    "create-field": _words("Create field", "建立欄位", "建立欄位", "创建字段"),
    "edit-field": _words("Edit field", "編輯欄位", "編輯欄位", "编辑字段"),
    "delete-field": _words("Delete field", "刪除欄位", "刪除欄位", "删除字段"),
    "new-profile": _words("Create profile", "建立配置", "建立配置", "创建配置"),
    "copy-profile": _words("Copy profile", "複製配置", "複製配置", "复制配置"),
    "edit-profile": _words("Edit profile", "編輯配置", "編輯配置", "编辑配置"),
    "use-profile": _words("Select active profile", "選用配置", "選用配置", "选用配置"),
    "active-profile": _words("Active profile", "使用中", "已啟用", "使用中"),
}

_CHANGE_LABELS = {
    "create-game": _words("Created game", "建立遊戲", "建立遊戲", "创建游戏"),
    "save": _words("Saved knowledge", "儲存資料", "儲存知識資料", "保存知识数据"),
    "delete": _words("Deleted entry", "刪除項目", "刪除項目", "删除条目"),
    "create-field": _words("Created field", "建立欄位", "建立欄位", "创建字段"),
    "edit-field": _words("Edited field", "編輯欄位", "編輯欄位", "编辑字段"),
    "delete-field": _words("Deleted field", "刪除欄位", "刪除欄位", "删除字段"),
    "new-profile": _words("Created profile", "建立配置", "建立配置", "创建配置"),
    "copy-profile": _words("Copied profile", "複製配置", "複製配置", "复制配置"),
    "edit-profile": _words("Edited profile", "編輯配置", "編輯配置", "编辑配置"),
    "use-profile": _words("Selected profile", "選用配置", "選用配置", "选用配置"),
    "import": _words("Imported knowledge", "匯入資料", "匯入知識資料", "导入知识数据"),
    "restore": _words("Restored knowledge", "還原資料", "還原知識資料", "恢复知识数据"),
    "review": _words("Reviewed video", "檢閱影片", "檢閱影片", "审阅视频"),
    "storage-reference": _words("Updated video storage reference", "更新影片儲存參照", "更新影片儲存參照", "更新视频存储引用"),
    "independent-result": _words("Recorded independent video result", "記錄獨立影片結果", "記錄獨立影片結果", "记录独立视频结果"),
    "add-clip": _words("Added clip", "新增片段", "新增片段", "添加片段"),
    "add-clips": _words("Added clips", "新增多個片段", "新增多個片段", "添加多个片段"),
    "review-area": _words("Reviewed area", "檢閱區域", "檢閱區域", "审阅区域"),
    "add-mask": _words("Added mask", "新增遮罩", "新增遮罩", "添加遮罩"),
    "remove-mask": _words("Removed mask", "移除遮罩", "移除遮罩", "移除遮罩"),
    "analyze": _words("Analyzed video", "分析影片", "分析影片", "分析视频"),
    "save-annotation": _words("Saved annotation", "儲存標註", "儲存標註", "保存标注"),
    "confirm-observation": _words("Confirmed observation", "確認觀察", "確認觀察", "确认观察"),
    "reject-observation": _words("Rejected observation", "拒絕觀察", "拒絕觀察", "拒绝观察"),
    "save-configuration": _words("Saved configuration", "儲存設定", "儲存設定", "保存设置"),
    "save-sync": _words("Saved synchronization", "儲存同步設定", "儲存同步設定", "保存同步设置"),
    "relink": _words("Relinked source", "重新連結來源", "重新連結來源", "重新关联来源"),
    "reload": _words("Reloaded source", "重新載入來源", "重新載入來源", "重新加载来源"),
    "merge": _words("Merged clips", "合併片段", "合併片段", "合并片段"),
    "unlink": _words("Unlinked source", "取消連結來源", "取消連結來源", "解除关联来源"),
    "clear-cache": _words("Cleared cache", "清除快取", "清除快取", "清除缓存"),
    "delete-source": _words("Deleted source", "刪除來源", "刪除來源", "删除来源"),
    "recover-source": _words("Recovered source", "復原來源", "復原來源", "恢复来源"),
    "changed": _words("Changed", "已變更", "已變更", "已更改"),
}

_VIDEO_CHANGE_ACTIONS = frozenset((
    "review", "storage-reference", "independent-result", "add-clip", "add-clips",
    "review-area", "add-mask", "remove-mask", "analyze", "save-annotation",
    "confirm-observation", "reject-observation", "save-configuration", "save-sync",
    "relink", "reload", "merge", "unlink", "clear-cache", "delete-source", "recover-source",
))
_TEXT.update({
    "choose-profile": _words("Create or select a binding profile first.", "請先建立或選取按鍵配置。",
                             "請先建立或選取按鍵配置。", "请先创建或选择按键配置。"),
    "field-in-use": _words("Records contain this field. Clear or resolve their values first; make a required field optional before clearing it.",
                           "記錄含有此欄位。請先清空或處理其值；必填欄位須先改為選填。",
                           "記錄含有此欄位。請先清空或處理其值；必填欄位須先改為選填。",
                           "记录含有此字段。请先清空或处理其值；必填字段须先改为选填。"),
    "field-required-existing": _words(
        "Existing records lack this value. Create or keep the field optional, fill every record in this category, then make it required.",
        "現有記錄缺少此值。請先建立或保留為選填欄位，填妥此類別所有記錄後再改為必填。",
        "現有記錄缺少此值。請先建立或保留為選填欄位，填妥此類別所有記錄後再改為必填。",
        "现有记录缺少此值。请先创建或保留为选填字段，填完此类别的所有记录后再改为必填。"),
    "field-key-invalid": _words(
        "Enter a valid field key: start with a lowercase letter, then use lowercase letters, digits or underscores.",
        "請輸入有效欄位識別碼，先用小寫字母，其後可用小寫字母、數字或底線。",
        "請輸入有效的欄位識別碼，以小寫字母開頭，其後可用小寫字母、數字或底線。",
        "请输入有效字段标识，以小写字母开头，其后可用小写字母、数字或下划线。"),
    "field-key-reserved": _words(
        "This key belongs to a built-in field. Choose another key for the new field.",
        "此識別碼屬於內建欄位。請為新欄位選用其他識別碼。",
        "此識別碼屬於內建欄位。請為新欄位選用其他識別碼。",
        "此标识属于内置字段。请为新字段选用其他标识。"),
    "field-key-duplicate": _words(
        "This key is already used in this category. Choose another key or edit the existing field.",
        "此類別已使用此識別碼。請改用其他識別碼或編輯現有欄位。",
        "此類別已使用此識別碼。請改用其他識別碼或編輯現有欄位。",
        "此类别已使用此标识。请改用其他标识或编辑现有字段。"),
    "field-label-invalid": _words(
        "Enter a nonempty field label of at most 80 characters.",
        "請輸入不超過 80 字元的非空白欄位名稱。",
        "請輸入不超過 80 字元的非空白欄位名稱。",
        "请输入不超过 80 个字符的非空字段名称。"),
    "field-format-invalid": _words(
        "Choose a valid field type and required setting, then review the draft.",
        "請選擇有效的欄位型別及必填設定，再檢查草稿。",
        "請選擇有效的欄位類型及必填設定，再檢查草稿。",
        "请选择有效的字段类型和必填设置，再检查草稿。"),
    "field-limit": _words(
        "This category has reached its custom field limit. Edit an existing field instead.",
        "此類別的自訂欄位已達上限。請編輯現有欄位。",
        "此類別的自訂欄位已達上限。請編輯現有欄位。",
        "此类别的自定义字段已达上限。请编辑现有字段。"),
    "field-type-conflict": _words(
        "Existing values do not match this field type. Keep the current type or resolve the values before changing it.",
        "現有值與此欄位型別不符。請保留現有型別，或先處理記錄值再變更。",
        "現有值與此欄位類型不符。請保留現有類型，或先處理記錄值再變更。",
        "现有值与此字段类型不符。请保留现有类型，或先处理记录值再更改。"),
    "current-version": _words("Current version", "現有版本", "目前版本", "现有版本"),
    "planned-version": _words("Planned version", "預計版本", "預計版本", "预计版本"),
    "import-id": _words("Invalid identifier", "識別碼無效", "識別碼無效", "标识无效"),
    "import-repeat": _words("Repeated identifier", "識別碼重複", "識別碼重複", "标识重复"),
    "import-deleted": _words("Record is deleted", "記錄已刪除", "記錄已刪除", "记录已删除"),
    "import-field": _words("Unknown field", "未知欄位", "未知欄位", "未知字段"),
    "import-required": _words("Required value missing", "缺少必填值", "缺少必填值", "缺少必填值"),
    "import-type": _words("Invalid value type", "值的型別無效", "值的類型無效", "值的类型无效"),
    "import-invalid": _words("Invalid record", "記錄無效", "記錄無效", "记录无效"),
})
_IMPORT_ERRORS = {
    "invalid_id": "import-id", "duplicate_batch_id": "import-repeat",
    "deleted_record": "import-deleted", "unknown_field": "import-field",
    "required_field": "import-required", "invalid_type": "import-type",
}

# Cover the store limit of 200,000 changes at 20 per page.
_MAX_CHANGE_PAGES = 10000
_TEXT.update({
    "knowledge-path-format": _words("Use a local .json or .spknowledge file for knowledge.",
        "知識資料請使用本機 .json 或 .spknowledge 檔案。", "知識資料請使用本機 .json 或 .spknowledge 檔案。",
        "知识数据请使用本地 .json 或 .spknowledge 文件。"),
    "scope-note": _words("Manual knowledge only. Training, video and permissions are excluded.",
        "僅包含手動知識，不含訓練、影片及權限。", "僅包含手動知識，不含訓練、影片及權限。",
        "仅包含手动知识，不含训练、视频和权限。"),
    "manual-fields": _words("Manual fields", "手動欄位", "手動欄位", "手动字段"),
    "catalogue-fields": _words("Catalogue fields", "圖鑑欄位", "圖鑑欄位", "图鉴字段"),
    "binding-count": _words("Bindings", "按鍵項目", "按鍵項目", "按键项"),
    "nested-history": _words("Record history steps", "資料歷史步驟", "資料歷史步驟", "数据历史步骤"),
    "change-knowledge": _words("Knowledge", "知識資料", "知識資料", "知识数据"),
    "change-video": _words("Video", "影片", "影片", "视频"),
    "change-revision": _words("Revision", "修訂", "修訂", "修订"),
})


def _t(language, key):
    # Unknown internal keys must never be shown as user-provided text.
    return _TEXT.get(key, _TEXT["unknown"])[LANGUAGES.index(language)]


# OpenAI-Codex_CopyServiceAK: Only fixed presentation keys and bounded numbers are copied.
def _checked_copy(values):
    _require(type(values) in (tuple, list) and len(values) == len(LANGUAGES))
    for text in values:
        _require(type(text) is str and bool(text) and len(text.encode("utf-8")) <= 1024
                 and not any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in text))
    return list(values)


def _copy_variants(key, count=None):
    _require(key in _TEXT)
    if count is None:
        return _checked_copy(_TEXT[key])
    _require(type(count) is int and 0 <= count <= 2**63 - 1)
    return _checked_copy([f"{text} ({count})" for text in _TEXT[key]])


def _set_snapshot_notice(snapshot, key, language):
    snapshot["notice"] = _t(language, key)
    if "ui_copy" in snapshot:
        snapshot["ui_copy"]["notice"] = _copy_variants(key)


def _new_id():
    return uuid4().hex


def _empty(game_id):
    return Domain(game_id, GameKnowledge(game_id), GameKnowledge(game_id),
                  BindingLibrary((GameBindings(game_id),)), [])


@dataclass
class Domain:
    game_id: str
    manual: GameKnowledge
    catalogue: GameKnowledge
    bindings: BindingLibrary
    steps: list

    def data(self):
        return {"schema": SCHEMA, "game_id": self.game_id, "manual": self.manual.to_dict(),
                "catalogue": self.catalogue.to_dict(), "bindings": _parse(self.bindings.to_json()),
                "steps": list(self.steps)}

    def clone(self):
        return _domain(self.game_id, self.data())

    def add_step(self, action, section, subject):
        _require(action in _ACTIONS and type(section) is int and 0 <= section <= 4
                 and len(self.steps) < MAX_STEPS)
        _require(_step_subject(action, section, subject))
        self.steps.append({"number": len(self.steps) + 1, "action": action,
                           "section": section, "subject": subject})
        _json(self.data())


def _domain(game_id, data):
    _game_id(game_id)
    _keys(data, ("schema", "game_id", "manual", "catalogue", "bindings", "steps"))
    _require(data["schema"] == SCHEMA and data["game_id"] == game_id)
    manual = GameKnowledge.from_dict(data["manual"])
    catalogue = GameKnowledge.from_dict(data["catalogue"])
    bindings = BindingLibrary.from_json(_json(data["bindings"]))
    _require(manual.game_id == catalogue.game_id == game_id and len(bindings.games) == 1
             and bindings.games[0].game_id == game_id)
    steps = data["steps"]
    _require(type(steps) is list and len(steps) <= MAX_STEPS)
    for index, step in enumerate(steps, 1):
        _keys(step, ("number", "action", "section", "subject"))
        _require(type(step["number"]) is int and step["number"] == index
                 and type(step["action"]) is str and step["action"] in _ACTIONS
                 and type(step["section"]) is int and 0 <= step["section"] <= 4
                 and _step_subject(step["action"], step["section"], step["subject"]))
    return Domain(game_id, manual, catalogue, bindings, [dict(step) for step in steps])


def _games(repository):
    rows = repository.games()
    _require(type(rows) is list and len(rows) <= 256)
    result = {}
    for row in rows:
        _keys(row, ("id", "name"))
        key = _game_id(row["id"])
        name = _string(row["name"], 80, nonempty=True)
        _require(key not in result)
        result[key] = name
    return result



def _read_domain(repository, game_id):
    revision, value = repository.read(_game_id(game_id), "knowledge")
    _require(type(revision) is int and 0 <= revision <= MAX_STEPS)
    if revision == 0:
        _require(value is None)
        return revision, _empty(game_id)
    domain = _domain(game_id, value)
    _require(len(domain.steps) == revision)
    return revision, domain


def _row(**values):
    row = dict.fromkeys(("id", "title", "detail", "origin", "version", "cost", "effect",
                         "trigger", "profile", "combination", "duration", "device",
                         "conflict_id", "conflict_text"), "")
    row.update(values)
    return row


def _field_row(key, label, kind, value, required=False, *, readonly=False, help_text="", choices=()):
    return {"id": key, "label": label, "kind": kind, "value": value, "mandatory": required,
            "readonly": readonly, "type_label": "", "help": help_text, "error": "",
            "choices": list(choices)}


def _format(value):
    if value is None:
        return ""
    if type(value) is str:
        return value
    return _json(value)


def _value(field, text):
    _string(text, 65536)
    if not text and not field.required:
        return None
    if field.kind == "text":
        return _string(text, 200 if field.key == "name" else 4096, nonempty=field.required)
    if field.kind == "boolean":
        _require(text in ("true", "false"))
        return text == "true"
    value = _parse(text)
    _require(type(value) is int if field.kind == "integer" else type(value) in (int, float))
    _require(abs(value) <= 1_000_000_000_000 and math.isfinite(value))
    return value


def _strokes(text):
    data = _parse(_string(text, 65536, nonempty=True))
    _require(type(data) is list and 1 <= len(data) <= 32)
    result = []
    for stroke in data:
        _keys(stroke, ("duration_ms", "controls"))
        _require(type(stroke["controls"]) is list and 1 <= len(stroke["controls"]) <= 8)
        controls = []
        for control in stroke["controls"]:
            _keys(control, ("source", "code", "slot"))
            controls.append(Control(control["source"], control["code"], control["slot"]))
        result.append(Stroke(tuple(controls), stroke["duration_ms"]))
    return tuple(result)


def _stroke_text(strokes):
    return _json([{"duration_ms": stroke.duration_ms,
                   "controls": [{"source": c.source, "code": c.code, "slot": c.slot}
                                for c in stroke.controls]} for stroke in strokes])


def _binding_number(text, low, high):
    _require(type(text) is str and re.fullmatch(r"0|[1-9][0-9]{0,4}", text, re.ASCII))
    value = int(text)
    _require(low <= value <= high)
    return value


def _binding_draft(raw, command):
    # Commands only edit portable draft data; they never dispatch input.
    _require(type(command) is str and command.isascii() and len(command) <= 4096)
    parts = command.split("|")
    strokes = list(_strokes(raw)) if raw else []

    def index(text):
        number = _binding_number(text, 0, 32)
        _require(strokes and (number == 0 or number <= len(strokes)))
        return len(strokes) - 1 if number == 0 else number - 1

    def control(source, code, slot):
        slot = None if slot == "-" else _binding_number(slot, 0, 15)
        return Control(source, code, slot)

    op = parts[0]
    if op == "append" and len(parts) == 5:
        _require(len(strokes) < 32)
        strokes.append(Stroke((control(*parts[1:4]),), _binding_number(parts[4], 1, 60000)))
    elif op == "join" and len(parts) == 5:
        i = index(parts[1])
        old = strokes[i]
        strokes[i] = Stroke(old.controls + (control(*parts[2:5]),), old.duration_ms)
    elif op == "duration" and len(parts) == 3:
        i = index(parts[1])
        strokes[i] = Stroke(strokes[i].controls, _binding_number(parts[2], 1, 60000))
    elif op in ("drop-key", "drop-step") and len(parts) == 2:
        i = index(parts[1])
        old = strokes[i]
        if op == "drop-step" or len(old.controls) == 1:
            strokes.pop(i)
        else:
            strokes[i] = Stroke(old.controls[:-1], old.duration_ms)
    else:
        raise KnowledgeServiceError("invalid")
    return _stroke_text(strokes) if strokes else ""


def _stroke_help(raw, language):
    t = lambda key: _t(language, key)
    if not raw:
        return t("no-strokes")
    try:
        strokes = _strokes(raw)
    except (ValueError, TypeError):
        return t("invalid-strokes")
    return _stroke_summary(strokes, language)


def _stroke_summary(strokes, language):
    t = lambda key: _t(language, key)
    labels = {"keyboard": "key-source", "mouse": "mouse-source", "controller": "controller-source"}
    lines = []
    for index, stroke in enumerate(strokes[:8], 1):
        controls = " + ".join(
            f"{t(labels[c.source])}{'[' + str(c.slot + 1) + ']' if c.slot is not None else ''}:{c.code}"
            for c in stroke.controls)
        lines.append(f"{index}. {controls} · {stroke.duration_ms} ms")
    if len(strokes) > 8:
        lines.append(f"{t('more-strokes')}: {len(strokes) - 8}")
    return "\n".join(lines)


def _field_filter(game, query, language):
    # Resolve exactly one current field and parse using its declared type.
    label, sep, raw = query.partition("=")
    _require(sep and label.strip() and raw.strip(), "filter-invalid")
    label = label.strip().casefold()
    matches = [f for f in game.all_fields
               if label in (f.key.casefold(),
                            (_t(language, f.key) if f.key in ("name", "cost", "value", "effect", "trigger")
                             else f.label or f.key).casefold())]
    _require(len(matches) == 1, "filter-invalid")
    field = matches[0]
    if field.kind == "boolean":
        raw = {"true": "true", "false": "false", _t(language, "yes"): "true",
               _t(language, "no"): "false"}.get(raw.strip(), "")
        _require(raw, "filter-invalid")
    try:
        value = _value(field, raw)
    except (ValueError, TypeError, OverflowError):
        raise KnowledgeServiceError("filter-invalid") from None
    _require(value is not None, "filter-invalid")
    return field.key, value



@dataclass(frozen=True)
class _Review:
    token: str
    kind: str
    game_id: str
    revision: int
    base_hash: str
    candidate_json: str
    source_path: str = ""
    source_hash: str = ""
    target_path: str = ""
    subject: str = ""
    lines: tuple = ()
    valid: bool = True
    draft_hash: str = ""
    history_revision: int = 0
    history_hash: str = ""

def _path(value):
    _string(value, 4096, nonempty=True)
    _require(not any(ord(c) < 32 for c in value) and not value.startswith(("//", "\\\\"))
             and (value.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", value))
             and ".." not in re.split(r"[\\/]", value))
    return value


def _game_name(value):
    _string(value, 80, nonempty=True)
    _require(value == value.strip() and not any(ord(c) < 32 or ord(c) == 127 for c in value))
    return value


def _knowledge_path(value):
    _path(value)
    tail = value[2:] if re.match(r"^[A-Za-z]:[\\/]", value) else value
    _require(":" not in tail)
    _require(value.casefold().endswith((".json", ".spknowledge")), "knowledge-path-format")
    return value

def _backup_path(value):
    return _knowledge_path(value)


def _transfer_bytes(repository, path):
    data = repository.read_import(_knowledge_path(path))
    _require(type(data) is bytes and 0 < len(data) <= MAX_BYTES)
    try:
        return data.decode("utf-8", "strict")
    except UnicodeError:
        raise KnowledgeServiceError("invalid") from None


def _copy_for_game(source_id, data, game_id):
    # Validate the source before changing only schema-owned game identifiers.
    _domain(source_id, data)
    _game_id(game_id)
    _require(source_id != game_id)
    copied = _parse(_json(data))
    copied["game_id"] = game_id
    for key in ("manual", "catalogue"):
        archive = copied[key]
        _require(archive["game_id"] == source_id)
        archive["game_id"] = game_id
        for step in archive["steps"]:
            if step["action"] in ("create_game", "set_fields", "restore_archive", "import_records"):
                _require(step["subject"] == source_id)
                step["subject"] = game_id
                if step["action"] == "create_game":
                    _require(step["after"] == source_id and step["before"] is None)
                    step["after"] = game_id
    _require(copied["bindings"]["games"][0]["game_id"] == source_id)
    copied["bindings"]["games"][0]["game_id"] = game_id
    # The new workspace has its own audit sequence; nested domain history remains intact.
    copied["steps"] = []
    result = _domain(game_id, copied)
    result.add_step("restore", 0, "")
    return _domain(game_id, result.data())


def _game_bindings(domain):
    return domain.bindings.games[0]


def _scope_lines(domain):
    # Count the validated knowledge only; do not include other workspace domains.
    manual, catalogue = domain.manual, domain.catalogue
    profiles = _game_bindings(domain).profiles
    counts = (("manual-records", len(manual.search(include_deleted=True))),
              ("manual-fields", len(manual.fields)),
              ("catalogue", len(catalogue.search(include_deleted=True))),
              ("catalogue-fields", len(catalogue.fields)),
              ("profiles", len(profiles)),
              ("binding-count", sum(len(p.bindings) for p in profiles)),
              ("nested-history", len(manual.steps) + len(catalogue.steps)))
    return (("scope-note", ""),) + tuple((key, str(count)) for key, count in counts)


def _set_bindings(domain, game):
    _require(game.game_id == domain.game_id)
    domain.bindings = BindingLibrary((game,))


def _restore_data(current, incoming):
    # Keep the local audit trails; restoration is one outer repository change.
    for name in ("manual", "catalogue"):
        old, new = getattr(current, name), getattr(incoming, name)
        library = KnowledgeLibrary()
        library.restore(library.preview_restore(old.to_dict()), confirmed=True)
        library.restore(library.preview_restore(new.to_dict()), confirmed=True)
        setattr(current, name, library.select(current.game_id))
    current.bindings = incoming.bindings


def _same_data(left, right):
    a, b = left.data(), right.data()
    a.pop("steps")
    b.pop("steps")
    # Nested audit trails are intentionally part of the data being compared.
    return _json(a) == _json(b)


def _merge_import(target, source):
    lines = []
    valid = True
    count = 0
    for section in ("manual", "catalogue"):
        old, incoming = getattr(target, section), getattr(source, section)
        records = incoming.search(include_deleted=True)
        count += len(records)
        if count > MAX_BATCH:
            return ["error"], False
        if old.fields != incoming.fields:
            if not old.fields and not old.search(include_deleted=True):
                old.set_fields(incoming.fields, confirmed=True)
            else:
                lines.append("error")
                valid = False
                continue
        rows = []
        for record in records:
            if record.deleted:
                lines.append("skipped")
            else:
                rows.append({"id": record.id, "values": record.values})
        plan = old.preview_import(rows)
        for item in plan.items:
            lines.append(item.status + ":" + (item.id or ""))
        if not plan.valid:
            valid = False
        else:
            old.apply_import(plan, confirmed=True)
    old, new = _game_bindings(target), _game_bindings(source)
    profiles = list(old.profiles)
    for profile in new.profiles:
        index = next((i for i, p in enumerate(profiles) if p.id == profile.id), None)
        status = "new" if index is None else "duplicate" if profiles[index] == profile else "update"
        lines.append(status + ":" + profile.id)
        if index is None:
            profiles.append(profile)
        else:
            profiles[index] = profile
    if len(profiles) > 32:
        lines.append("error")
        valid = False
    if valid:
        conflicts = 0
        for profile in profiles:
            for conflict in profile.conflicts():
                lines.append("conflict:" + conflict.first_id + " / " + conflict.second_id)
                conflicts += 1
                if conflicts >= MAX_ROWS:
                    break
            if conflicts >= MAX_ROWS:
                break
        active = old.active_profile_id or new.active_profile_id
        _set_bindings(target, replace(old, profiles=tuple(profiles), active_profile_id=active))
    return lines, valid


def _record_values(game, editor):
    old = game.get(editor["id"]) if editor["mode"] == "record" else None
    original = old.values if old is not None else {}
    values = dict(original)
    for field in game.all_fields:
        raw = editor["values"][field.key]
        if raw == _format(original.get(field.key)):
            continue
        if raw == "" and not field.required:
            values.pop(field.key, None)
        else:
            values[field.key] = _value(field, raw)
    return old, values


class NativeKnowledge:
    """One UI session. The repository must be bound to one authorized root."""

    def __init__(self):
        self._repository = None
        self._game = ""
        self._revision = 0
        self._domain = None
        self._section = 0
        self._view = "entries"
        self._profile = ""
        self._selected = ""
        self._step = ""
        self._editor = None
        self._review = None
        self._query = ""
        self._filter = 0
        self._page = 0
        self._transfer_path = ""
        self._language = "en-US"
        self._notice = "ready"
        self._field_block_count = 0
        self._export_receipt = None
        self._uncertain = False
        self._clear_changes()

    def _reset_view(self):
        self._view = "entries"
        self._profile = self._domain and _game_bindings(self._domain).active_profile_id or ""
        self._selected = self._step = ""
        self._editor = self._review = None
        self._query = ""
        self._filter = self._page = 0
        self._transfer_path = ""
        self._clear_changes()

    def _clear_changes(self):
        self._change_items = []
        self._change_cursors = []
        self._change_head = None
        self._change_more = False
        self._change_games = {}

    def _change_fetch(self, repository, before=None, limit=20):
        # Only the repository's verified, bounded projection reaches this view.
        result = repository.document_steps(self._game, before_seq=before, limit=limit)
        _keys(result, ("items", "has_more"))
        items, more = result["items"], result["has_more"]
        _require(type(items) is list and len(items) <= limit and type(more) is bool)
        _require(not more or len(items) == limit)
        previous = before
        clean = []
        for item in items:
            _keys(item, ("seq", "domain", "revision", "action"))
            seq, domain, revision, action = (item[k] for k in ("seq", "domain", "revision", "action"))
            _require(type(seq) is int and 0 < seq <= 2**63 - 1
                     and (previous is None or seq < previous))
            _require(type(revision) is int and 0 < revision <= 2**63 - 1)
            _require(type(domain) is str and domain in ("knowledge", "video"))
            _require(type(action) is str and
                     (action == "changed" or action in
                      (_ACTIONS if domain == "knowledge" else _VIDEO_CHANGE_ACTIONS)))
            clean.append({"seq": seq, "domain": domain, "revision": revision, "action": action})
            previous = seq
        return clean, more

    def _change_start(self, repository, games):
        _require(bool(self._game) and self._game in games, "choose")
        try:
            items, more = self._change_fetch(repository)
        except Exception:
            if self._section == 5:
                self._clear_changes()
                self._page = 0
            raise
        self._section = 5
        self._reset_view()
        self._change_games = dict(games)
        self._change_cursors = [None]
        self._change_items, self._change_more = items, more
        self._change_head = dict(items[0]) if items else None

    def _change_refresh(self, repository, games):
        # Revalidate the current projection and its cursor before retaining a page.
        # Localized row text is rebuilt from fixed action codes in _snapshot.
        try:
            self._guard_navigation()
            _require(not self._uncertain and self._game in games, "stale")
            _require(self._game in self._change_games, "stale")
            cursors = self._change_cursors
            valid = (type(self._page) is int and 0 <= self._page < _MAX_CHANGE_PAGES
                     and type(cursors) is list and len(cursors) == self._page + 1
                     and cursors[0] is None
                     and all(type(c) is int and 0 < c <= 2**63 - 1 for c in cursors[1:])
                     and all(a > b for a, b in zip(cursors[1:], cursors[2:])))
            revision, domain = _read_domain(repository, self._game)
            changed = (games[self._game] != self._change_games[self._game]
                       or revision != self._revision or _hash(_json(domain.data())) != self._base_hash())
            if valid and not changed:
                items, more = self._change_fetch(repository, before=cursors[-1])
                first = items[:1] if self._page == 0 else self._change_fetch(repository, limit=1)[0]
                head = first[0] if first else None
                if self._page:
                    previous, previous_more = self._change_fetch(repository, before=cursors[-2])
                    valid = (previous_more and bool(previous)
                             and previous[-1]["seq"] == cursors[-1])
                # An empty first page is valid when the verified projection is empty.
                empty_first = (self._page == 0 and not items and more is False
                               and self._change_head is None and self._change_items == []
                               and self._change_more is False)
                if (valid and (bool(items) or empty_first) and head == self._change_head
                        and items == self._change_items and more == self._change_more):
                    self._change_games = dict(games)
                    return
            # A changed head, page, cursor or game never reuses the old selection.
            self._domain, self._revision = domain, revision
            self._change_start(repository, games)
            self._notice = "stale"
        except Exception:
            self._clear_changes()
            self._page = 0
            raise

    def _change_page(self, repository, value):
        try:
            _require(re.fullmatch(r"0|[1-9][0-9]{0,4}", value))
            target = int(value)
            _require(self._change_cursors and abs(target - self._page) == 1)
            _require(target < _MAX_CHANGE_PAGES and
                     (target < self._page or (self._change_more and self._change_items)))
            first, _ = self._change_fetch(repository, limit=1)
            head = first[0] if first else None
            if head != self._change_head:
                self._change_start(repository, self._change_games)
                self._notice = "stale"
                return
            cursors = list(self._change_cursors)
            if target < self._page:
                cursors.pop()
            else:
                cursors.append(self._change_items[-1]["seq"])
            items, more = self._change_fetch(repository, before=cursors[-1])
            _require(bool(items), "stale")
            self._change_cursors = cursors
            self._change_items, self._change_more, self._page = items, more, target
        except Exception:
            self._clear_changes()
            self._page = 0
            raise

    def _select_game(self, repository, game_id, games):
        _require(game_id in games)
        revision, domain = _read_domain(repository, game_id)
        self._game, self._revision, self._domain = game_id, revision, domain
        self._uncertain = False
        self._reset_view()

    def _dirty(self):
        return self._editor is not None and self._editor["values"] != self._editor["base"]

    def _guard_navigation(self):
        _require(not self._dirty(), "dirty")
        _require(self._review is None, "dirty")

    def _editor_start(self, mode, subject, values, **extra):
        self._editor = {"mode": mode, "id": subject, "base": dict(values),
                        "values": dict(values), **extra}
        self._selected = subject if mode not in ("game", "restore-game", "new-field", "new-profile", "copy-profile") else ""

    def _sync_edits(self, edits):
        _require(type(edits) is dict and len(edits) <= 100)
        for key, value in edits.items():
            _string(key, 80, nonempty=True)
            _string(value, 65536)
        if self._editor is None:
            _require(not edits)
            return
        values = dict(self._editor["values"])
        for key, value in edits.items():
            _require(key in values)
            if key == "field-kind":
                labels = {_t(lang, k): k for lang in LANGUAGES
                          for k in ("text", "integer", "number", "boolean")}
                value = labels.get(value, value)
            if (key == "required" and self._editor["mode"] in ("field", "new-field")) or (self._editor["mode"] in ("record", "new-record")
                    and any(f.key == key and f.kind == "boolean" for f in
                            (self._domain.manual if self._section == 0 else self._domain.catalogue).all_fields)):
                labels = {_t(lang, k): v for lang in LANGUAGES
                          for k, v in (("yes", "true"), ("no", "false"))}
                value = labels.get(value, value)
            if self._editor["mode"] == "field" and key == "field-key":
                _require(value == self._editor["base"][key])
            values[key] = value
        self._editor["values"] = values

    def _record_editor(self, subject, new=False):
        game = self._domain.manual if self._section == 0 else self._domain.catalogue
        record = None if new else game.get(subject)
        _require(new or record is not None)
        values = {} if record is None else record.values
        self._editor_start("new-record" if new else "record", subject,
                           {field.key: _format(values.get(field.key)) for field in game.all_fields},
                           version=0 if new else record.version)

    def _field_editor(self, key, new=False):
        game = self._domain.manual if self._section == 0 else self._domain.catalogue
        field = None if new else next((f for f in game.fields if f.key == key), None)
        _require(new or field is not None)
        self._editor_start("new-field" if new else "field", key, {
            "field-key": "" if new else field.key,
            "field-label": "" if new else field.label,
            "field-kind": "text" if new else field.kind,
            "required": "false" if new else _format(field.required),
        })

    def _profile_editor(self, mode, subject=""):
        game = _game_bindings(self._domain)
        profile = game.profile(subject) if subject else None
        self._editor_start(mode, subject, {"profile-name": "" if profile is None else profile.name})

    def _binding_editor(self, subject, new=False):
        profile = _game_bindings(self._domain).profile(self._profile)
        binding = None if new else next((b for b in profile.bindings if b.id == subject), None)
        _require(new or binding is not None)
        self._editor_start("new-binding" if new else "binding", subject,
                           {"binding-action": "" if new else binding.action,
                            "strokes": "" if new else _stroke_text(binding.strokes)},
                           profile=profile.id)

    def _prepare_save(self, candidate):
        editor = self._editor
        _require(editor is not None)
        mode, subject, values = editor["mode"], editor["id"], editor["values"]
        if mode == "game":
            return "create-game", _string(values["game-name"], 80, nonempty=True), None
        if mode in ("record", "new-record"):
            game = candidate.manual if self._section == 0 else candidate.catalogue
            old, parsed = _record_values(game, editor)
            if mode == "new-record":
                changed = game.create_record(subject, parsed, confirmed=True)
            else:
                changed = game.edit_record(subject, parsed, expected_version=editor["version"], confirmed=True)
            return "save", subject, changed
        if mode in ("field", "new-field"):
            game = candidate.manual if self._section == 0 else candidate.catalogue
            key = values["field-key"]
            _require(_KEY.fullmatch(key) and values["field-kind"] in ("text", "integer", "number", "boolean")
                     and values["required"] in ("true", "false"))
            field = FieldSpec(key, values["field-kind"], values["required"] == "true",
                              _string(values["field-label"], 80, nonempty=True))
            fields = list(game.fields)
            if mode == "new-field":
                fields.append(field)
            else:
                _require(key == subject)
                fields = [field if f.key == key else f for f in fields]
            changed = game.set_fields(fields, confirmed=True)
            return "create-field" if mode == "new-field" else "edit-field", key, changed
        if mode in ("new-profile", "copy-profile", "edit-profile"):
            game = _game_bindings(candidate)
            name = _binding_text(values["profile-name"], 80)
            if mode == "new-profile":
                game, new_id = game.create_profile(name)
                action = "new-profile"
            elif mode == "copy-profile":
                game, new_id = game.copy_profile(subject, name)
                action = "copy-profile"
            else:
                updated = game.edit_profile(subject, name=name)
                _set_bindings(candidate, updated)
                return "edit-profile", subject, updated != game
            _set_bindings(candidate, game)
            return action, new_id, True
        if mode in ("binding", "new-binding"):
            game = _game_bindings(candidate)
            profile = game.profile(editor["profile"])
            binding = Binding(subject, _binding_text(values["binding-action"], 128),
                              _strokes(values["strokes"]))
            items = list(profile.bindings)
            if mode == "new-binding":
                items.append(binding)
            else:
                _require(any(b.id == subject for b in items))
                items = [binding if b.id == subject else b for b in items]
            updated = game.edit_profile(profile.id, bindings=tuple(items))
            _set_bindings(candidate, updated)
            return "save", subject, updated != game
        raise KnowledgeServiceError("invalid")

    def _field_issue(self):
        """Return a fixed guidance code and count without changing the draft."""
        editor = self._editor
        if (editor is None or self._domain is None or self._section not in (0, 2)
                or editor["mode"] not in ("field", "new-field")):
            return "", 0
        values = editor["values"]
        key, kind = values["field-key"], values["field-kind"]
        if not _KEY.fullmatch(key):
            return "field-key-invalid", 0
        if (kind not in ("text", "integer", "number", "boolean")
                or values["required"] not in ("true", "false")):
            return "field-format-invalid", 0
        try:
            label = _string(values["field-label"], 80, nonempty=True)
        except KnowledgeServiceError:
            return "field-label-invalid", 0
        game = self._domain.manual if self._section == 0 else self._domain.catalogue
        field = FieldSpec(key, kind, values["required"] == "true", label)
        fields = list(game.fields)
        if editor["mode"] == "new-field":
            fields.append(field)
        else:
            if key != editor["id"] or not any(f.key == key for f in fields):
                return "field-key-invalid", 0
            fields = [field if f.key == key else f for f in fields]
        try:
            _domain_fields(fields)
        except KnowledgeError as error:
            # The domain distinguishes built-in keys, duplicate custom keys and limits.
            code = {"invalid_field": "field-key-reserved", "duplicate_field": "field-key-duplicate",
                    "field_limit": "field-limit"}.get(error.code, "field-format-invalid")
            return code, 0

        missing = conflicts = 0
        # set_fields validates every active record, not only the visible page.
        for record in game.search():
            value = record.values.get(key)
            if field.required and (value is None or
                    (kind == "text" and type(value) is str and not value.strip())):
                missing += 1
                continue
            try:
                _domain_value(field, value)
            except KnowledgeError:
                conflicts += 1
        if conflicts:
            return "field-type-conflict", conflicts
        if missing:
            return "field-required-existing", missing
        return "", 0

    def _valid_editor(self):
        if self._editor is None or not self._dirty():
            return False
        try:
            e = self._editor
            mode, values = e["mode"], e["values"]
            if mode in ("game", "restore-game"):
                _game_name(values["game-name"])
                if mode == "restore-game":
                    _backup_path(values["restore-path"])
            elif mode in ("record", "new-record"):
                game = self._domain.manual if self._section == 0 else self._domain.catalogue
                for field in game.all_fields:
                    if field.required:
                        _string(values[field.key], 65536, nonempty=True)
                    _value(field, values[field.key])
            elif mode in ("field", "new-field"):
                _require(_KEY.fullmatch(values["field-key"]) and
                         values["field-kind"] in ("text", "integer", "number", "boolean")
                         and values["required"] in ("true", "false"))
                _string(values["field-label"], 80, nonempty=True)
                if self._field_issue()[0]:
                    return False
            elif mode in ("new-profile", "copy-profile", "edit-profile"):
                _binding_text(values["profile-name"], 80)
            else:
                _binding_text(values["binding-action"], 128)
                _strokes(values["strokes"])
            return True
        except (ValueError, TypeError, KeyError):
            return False

    def _base_hash(self):
        return _hash(_json(self._domain.data())) if self._domain is not None else ""

    def _draft_hash(self):
        return _hash(_json(self._editor["values"])) if self._editor is not None else ""

    def _queue(self, action, candidate=None, *, source_path="", source_hash="",
               target_path="", subject="", lines=(), valid=True,
               history_revision=0, history_hash=""):
        _require(self._review is None, "dirty")
        payload = _json(candidate) if candidate is not None else ""
        self._review = _Review(_new_id(), action, self._game, self._revision, self._base_hash(),
                               payload, source_path, source_hash, target_path, subject,
                               tuple(lines), valid, self._draft_hash(), history_revision, history_hash)

    def _queue_domain(self, action, candidate, subject="", **kwargs):
        candidate.add_step(action, self._section, subject)
        # Validate the exact bytes that will be submitted, including nested audit trails.
        data = candidate.data()
        _domain(self._game, data)
        self._queue(action, data, subject=subject, **kwargs)

    def _save_review(self, repository, games):
        issue, _ = self._field_issue()
        if issue:
            raise KnowledgeServiceError(issue)
        _require(self._valid_editor())
        mode = self._editor["mode"]
        if mode in ("game", "restore-game"):
            name = _game_name(self._editor["values"]["game-name"])
            _require(not any(n.casefold() == name.casefold() for n in games.values()))
            if mode == "game":
                self._queue("create-game", {"name": name}, lines=(("game-name", name),))
                return
            path = _backup_path(self._editor["values"]["restore-path"])
            raw = _transfer_bytes(repository, path)
            data = _parse(raw)
            _require(type(data) is dict and "game_id" in data)
            source_id = _game_id(data["game_id"])
            new_id = _new_id()
            _require(new_id != source_id and new_id not in games, "stale")
            candidate = _copy_for_game(source_id, data, new_id)
            digest = _hash(raw)
            lines = (("restore-copy-note", ""), ("source-id", source_id), ("source-path", path),
                     ("game-name", name), ("new-id", new_id), ("source-digest", digest)) + _scope_lines(candidate)
            self._queue("restore-game", {"name": name, "game_id": new_id, "domain": candidate.data()},
                        source_path=path, source_hash=digest, lines=lines)
            return
        candidate = self._domain.clone()
        action, subject, changed = self._prepare_save(candidate)
        if not changed:
            self._notice = "unchanged"
            return
        self._queue_domain(action, candidate, subject, lines=((action, subject),))

    def _delete_review(self, field=False):
        _require(self._domain is not None and not self._dirty(), "dirty")
        candidate = self._domain.clone()
        subject = self._selected
        if field:
            _require(self._view == "fields" and self._section in (0, 2))
            game = candidate.manual if self._section == 0 else candidate.catalogue
            _require(any(f.key == subject for f in game.fields))
            # Include deleted records and explicit nulls: their stored keys still matter.
            affected = sum(subject in record.values for record in game.search(include_deleted=True))
            if affected:
                self._field_block_count = affected
                raise KnowledgeServiceError("field-in-use")
            game.set_fields([f for f in game.fields if f.key != subject], confirmed=True)
            action = "delete-field"
        elif self._section in (0, 2) and self._view == "entries":
            game = candidate.manual if self._section == 0 else candidate.catalogue
            record = game.get(subject)
            _require(record is not None)
            game.delete_record(subject, expected_version=record.version, confirmed=True)
            action = "delete"
        elif self._section == 1 and self._view == "entries":
            game = _game_bindings(candidate)
            profile = game.profile(self._profile)
            _require(any(b.id == subject for b in profile.bindings))
            updated = game.edit_profile(profile.id, bindings=tuple(b for b in profile.bindings if b.id != subject))
            _set_bindings(candidate, updated)
            action = "delete"
        else:
            raise KnowledgeServiceError("invalid")
        self._queue_domain(action, candidate, subject, lines=((action, subject),))

    def _history_domain(self, repository, revision):
        _require(type(revision) is int and 1 <= revision <= self._revision)
        rows = repository.history(self._game, "knowledge")
        _require(type(rows) is list and len(rows) <= MAX_STEPS)
        found = []
        for row in rows:
            _keys(row, ("revision", "summary", "value"))
            _require(type(row["revision"]) is int and 1 <= row["revision"] <= self._revision)
            if row["revision"] == revision:
                found.append(row)
        _require(len(found) == 1)
        domain = _domain(self._game, found[0]["value"])
        _require(len(domain.steps) == revision)
        return domain

    def _transfer_review(self, repository, action, value):
        _require(self._domain is not None and not self._dirty(), "dirty")
        candidate = self._domain.clone()
        if action in ("review-export", "preview-import", "preview-restore-file"):
            self._transfer_path = _knowledge_path(value)
        if action == "review-export":
            self._queue("export", target_path=_knowledge_path(value),
                        lines=(("export", value),) + _scope_lines(candidate))
            return
        source_path = source_hash = ""
        if action == "review-restore":
            _require(value == self._step and re.fullmatch(r"[1-9][0-9]{0,4}", value))
            incoming = self._history_domain(repository, int(value))
            subject = value
        else:
            source_path = _knowledge_path(value)
            raw = _transfer_bytes(repository, source_path)
            source_hash = _hash(raw)
            parsed = _parse(raw)
            if (action == "preview-import" and type(parsed) is dict
                    and parsed.get("format") == "shadowplayer-catalogue/1"):
                # Only this explicit import route accepts a catalogue batch.
                # The existing source hash and revision are rechecked on confirm.
                _require(source_path.casefold().endswith(".json"), "knowledge-path-format")
                _keys(parsed, ("format", "game_id", "rows"))
                _require(_game_id(parsed["game_id"]) == self._game, "stale")
                rows = parsed["rows"]
                _require(type(rows) is list and 1 <= len(rows) <= MAX_BATCH)
                plan = candidate.catalogue.preview_import(rows)
                lines = [("game-id", self._game)]
                for item in plan.items:
                    # Only validated identifiers and fixed error labels enter the preview.
                    current = (candidate.catalogue.get(item.id, include_deleted=True)
                               if item.id and item.status != "error" else None)
                    before = current.version if current else None
                    after = (1 if item.status == "new" else current.version + 1
                             if item.status == "update" and current else current.version
                             if item.status == "duplicate" and current else None)
                    error = _IMPORT_ERRORS.get(item.code, "import-invalid") if item.status == "error" else ""
                    # Keep only validated data and fixed keys until the current language is rendered.
                    lines.append((item.status, (item.index + 1, item.id if item.status != "error" else "",
                                                before, after, error)))
                changed = any(item.status in ("new", "update") for item in plan.items)
                if not plan.valid or not changed:
                    self._queue("import", source_path=source_path, source_hash=source_hash,
                                lines=lines, valid=False)
                    return
                _require(candidate.catalogue.apply_import(plan, confirmed=True))
                self._queue_domain("import", candidate, lines=lines,
                                   source_path=source_path, source_hash=source_hash)
                return
            incoming = _domain(self._game, parsed)
            subject = ""
        if action == "preview-import":
            lines, valid = _merge_import(candidate, incoming)
            display = []
            for line in lines:
                key, _, detail = line.partition(":")
                display.append((key, detail))
            if not valid or _same_data(candidate, self._domain):
                self._queue("import", source_path=source_path, source_hash=source_hash,
                            lines=display or (("unchanged", ""),), valid=False)
                return
            self._queue_domain("import", candidate, lines=display, source_path=source_path,
                               source_hash=source_hash)
        else:
            _restore_data(candidate, incoming)
            if _same_data(candidate, self._domain):
                self._notice = "unchanged"
                return
            self._queue_domain("restore", candidate, subject="", source_path=source_path,
                               source_hash=source_hash, lines=(("restore", subject or source_path),) + _scope_lines(candidate),
                               history_revision=int(subject) if subject else 0,
                               history_hash=_hash(_json(incoming.data())) if subject else "")

    def _confirm(self, repository, games, token):
        review, self._review = self._review, None
        _require(type(token) is str and _UUID.fullmatch(token) and review is not None
                 and token == review.token and review.valid, "stale")
        _require(not self._uncertain and review.game_id == self._game
                 and review.revision == self._revision and review.base_hash == self._base_hash()
                 and review.draft_hash == self._draft_hash(), "stale")
        if self._game:
            _require(self._game in games, "stale")
            revision, current = _read_domain(repository, self._game)
            _require(revision == self._revision and _hash(_json(current.data())) == review.base_hash, "stale")
        raw_source = None
        if review.source_path:
            raw_source = _transfer_bytes(repository, review.source_path)
            _require(_hash(raw_source) == review.source_hash, "stale")
        if review.history_revision:
            historical = self._history_domain(repository, review.history_revision)
            _require(_hash(_json(historical.data())) == review.history_hash, "stale")
        if review.kind == "restore-game":
            payload = _parse(review.candidate_json)
            _keys(payload, ("name", "game_id", "domain"))
            name = _game_name(payload["name"])
            new_id = _game_id(payload["game_id"])
            _require(new_id not in games and raw_source is not None
                     and not any(n.casefold() == name.casefold() for n in games.values()), "stale")
            source = _parse(raw_source)
            _require(type(source) is dict and "game_id" in source, "stale")
            candidate = _copy_for_game(_game_id(source["game_id"]), source, new_id)
            _require(_json(candidate.data()) == _json(payload["domain"]), "stale")
            try:
                created = repository.create_game_from_knowledge(name, new_id, candidate.data())
                _require(type(created) is str and created == new_id)
                revision, actual = _read_domain(repository, new_id)
                _require(revision == 1 and _json(actual.data()) == _json(candidate.data()))
            except Exception:
                self._uncertain = True
                self._notice = "uncertain"
                return
            self._game, self._revision, self._domain = new_id, revision, actual
            self._reset_view()
        elif review.kind == "create-game":
            name = _game_name(_parse(review.candidate_json)["name"])
            _require(not any(n.casefold() == name.casefold() for n in games.values()))
            game_id = _new_id()
            _require(game_id not in games, "stale")
            candidate = _empty(game_id)
            candidate.add_step("create-game", 0, game_id)
            try:
                created = repository.create_game_with_knowledge(name, game_id, candidate.data())
                _require(type(created) is str and created == game_id)
                revision, actual = _read_domain(repository, game_id)
                _require(revision == 1 and _json(actual.data()) == _json(candidate.data()))
            except Exception:
                # Publication may already have happened. Never repeat it automatically.
                self._uncertain = True
                self._notice = "uncertain"
                return
            self._game, self._revision, self._domain = game_id, revision, actual
            self._reset_view()
        elif review.kind == "export":
            data = _json(self._domain.data()).encode("utf-8")
            receipt = (self._game, _hash(review.target_path))
            try:
                repository.write_export(_knowledge_path(review.target_path), data)
            except Exception:
                self._uncertain = True
                self._notice = "uncertain"
                return
            # OpenAI-Codex_WorkspaceStepsAQ: Publish only after verified export.
            self._export_receipt = receipt
            self._notice = "saved"
            return
        else:
            candidate = _domain(self._game, _parse(review.candidate_json))
            _require(len(candidate.steps) == self._revision + 1, "stale")
            try:
                expected = self._domain.data() if self._revision else None
                revision = repository.write(self._game, "knowledge", self._revision,
                                            candidate.data(), "knowledge:" + review.kind,
                                            expected_value=expected)
                _require(type(revision) is int and revision == self._revision + 1)
            except Exception:
                self._uncertain = True
                self._notice = "uncertain"
                return
            self._revision, self._domain = revision, candidate
        self._editor = None
        self._selected = self._step = ""
        self._view = "entries"
        self._profile = _game_bindings(self._domain).active_profile_id or ""
        self._notice = "saved"

    def _refresh(self, repository, games):
        if not self._game:
            self._uncertain = False
            return
        _require(self._game in games, "stale")
        revision, domain = _read_domain(repository, self._game)
        if self._dirty() and (revision != self._revision or _hash(_json(domain.data())) != self._base_hash()):
            self._uncertain = True
            self._review = None
            raise KnowledgeServiceError("stale")
        if revision != self._revision or _hash(_json(domain.data())) != self._base_hash():
            self._domain, self._revision = domain, revision
            self._reset_view()
        self._uncertain = False

    def _binding_step(self, value, repository, games):
        # A draft belongs to the currently verified game and cannot change in review.
        self._binding_step_gate(games)
        revision, domain = _read_domain(repository, self._game)
        _require(revision == self._revision and _hash(_json(domain.data())) == self._base_hash(), "stale")
        updated = _binding_draft(self._editor["values"]["strokes"], value)
        self._editor["values"]["strokes"] = updated

    def _binding_step_gate(self, games):
        editor = self._editor
        _require(self._game in games and self._domain is not None and not self._uncertain
                 and self._section == 1 and self._view == "entries"
                 and self._review is None and editor is not None
                 and editor["mode"] in ("new-binding", "binding")
                 and set(editor["values"]) == {"binding-action", "strokes"})


    def _dispatch(self, action, value, repository, games):
        if self._section == 5:
            # Audit identifiers are never restoration targets or editable selections.
            _require(action in ("refresh", "page", "section", "game", "new-game", "restore-game"))
            if action == "refresh":
                _require(value == "")
                self._change_refresh(repository, games)
                return
            if action == "page":
                self._change_page(repository, value)
                return
        if action == "refresh":
            self._refresh(repository, games)
            return
        if action == "cancel-review":
            _require(value == "")
            self._review = None
            self._notice = "cancelled"
            return
        if action == "confirm":
            self._confirm(repository, games, value)
            return
        _require(self._review is None, "dirty")
        if action == "binding-step":
            self._binding_step(value, repository, games)
            return
        if action in ("edit", "field-edited"):
            _require(value == "" if action == "edit" else self._editor is not None
                     and value in self._editor["values"])
            return
        if action == "discard":
            _require(value == "")
            self._editor = None
            self._selected = ""
            self._notice = "cancelled"
            return
        _require(not self._uncertain, "stale")
        if action == "game":
            self._guard_navigation()
            was_changes = self._section == 5
            self._select_game(repository, _game_id(value), games)
            if was_changes:
                self._section = 0
            return
        if action in ("new-game", "restore-game"):
            self._guard_navigation()
            _require(value == "")
            # Creation has no dependency on the previously selected game.
            self._game, self._revision, self._domain = "", 0, None
            self._section = 0
            self._reset_view()
            if action == "restore-game":
                self._editor_start("restore-game", "", {"game-name": "", "restore-path": ""})
            else:
                self._editor_start("game", "", {"game-name": ""})
            return
        if action in ("search", "filter", "page"):
            if action == "search":
                self._query = _string(value, 200)
                self._page = 0
            elif action == "filter":
                _require(self._view == "entries" and self._section in (0, 1, 2))
                _require(value in ("0", "1"))
                self._filter, self._page = int(value), 0
            else:
                _require(re.fullmatch(r"0|[1-9][0-9]{0,4}", value))
                self._page = int(value)
            return
        if action == "section":
            self._guard_navigation()
            _require(value in ("0", "1", "2", "3", "4", "5"))
            if value == "5":
                self._change_start(repository, games)
                return
            if self._section == 5:
                self._refresh(repository, games)
            self._section = int(value)
            self._editor = None
            self._reset_view()
            return
        if action == "save":
            _require(value == "" and self._editor is not None)
            self._save_review(repository, games)
            return
        _require(self._domain is not None, "choose")
        if action in ("fields", "profiles"):
            self._guard_navigation()
            _require(value == "" and (self._section in (0, 2) if action == "fields" else self._section == 1))
            self._view = "entries" if self._view == action else action
            self._editor = None
            self._selected = ""
            self._query, self._filter, self._page = "", 0, 0
        elif action == "new":
            self._guard_navigation()
            _require(value == "")
            if self._view == "fields":
                self._field_editor("", new=True)
            elif self._view == "profiles":
                self._profile_editor("new-profile")
            elif self._section in (0, 2):
                self._record_editor(_new_id(), new=True)
            elif self._section == 1:
                _require(self._profile and any(p.id == self._profile for p in _game_bindings(self._domain).profiles),
                         "choose-profile")
                self._binding_editor(_new_id(), new=True)
            else:
                raise KnowledgeServiceError("invalid")
        elif action in ("select", "locate"):
            self._guard_navigation()
            subject = _string(value, 80, nonempty=True)
            if action == "locate":
                # Resolve the destination before changing any filters or editor state.
                query, filter_index = self._query, self._filter
                try:
                    self._query, self._filter = "", 0
                    index = next((i for i, row in enumerate(self._rows())
                                  if row["id"] == subject), None)
                finally:
                    self._query, self._filter = query, filter_index
                _require(index is not None)
            if self._view == "fields":
                _require(_KEY.fullmatch(subject))
                self._field_editor(subject)
            elif self._view == "profiles":
                _game_bindings(self._domain).profile(_binding_id(subject))
                self._profile, self._selected, self._editor = subject, subject, None
            elif self._section in (0, 2):
                self._record_editor(_record_id(subject))
            elif self._section == 1:
                self._binding_editor(_binding_id(subject))
            else:
                raise KnowledgeServiceError("invalid")
            if action == "locate":
                # A conflict may be hidden by search, the sample filter or pagination.
                self._query, self._filter, self._page = "", 0, index // MAX_ROWS
        elif action in ("new-field", "new-profile", "copy-profile", "edit-profile"):
            self._guard_navigation()
            if action == "new-field":
                _require(self._section in (0, 2) and value == "")
                self._view = "fields"
                self._field_editor("", new=True)
            else:
                _require(self._section == 1)
                self._view = "profiles"
                mode = {"new-profile": "new-profile", "copy-profile": "copy-profile",
                        "edit-profile": "edit-profile"}[action]
                self._profile_editor(mode, "" if action == "new-profile" else _binding_id(value))
        elif action == "use-profile":
            self._guard_navigation()
            _require(self._section == 1)
            candidate = self._domain.clone()
            game = _game_bindings(candidate)
            updated = game.select_profile(_binding_id(value))
            if updated == game:
                self._notice = "unchanged"
                return
            _set_bindings(candidate, updated)
            self._queue_domain("use-profile", candidate, value, lines=(("use-profile", value),))
        elif action in ("review-delete", "review-delete-field"):
            self._guard_navigation()
            _require(value == self._selected)
            self._delete_review(field=action == "review-delete-field" or self._view == "fields")
        elif action == "select-step":
            _require(self._section == 4 and re.fullmatch(r"[1-9][0-9]{0,4}", value)
                     and int(value) <= self._revision)
            self._step = value
        elif action in ("preview-import", "review-export", "review-restore", "preview-restore-file"):
            self._guard_navigation()
            self._transfer_review(repository, action, value)
        else:
            raise KnowledgeServiceError("invalid")

    def _ui_fields(self):
        if self._editor is None:
            return []
        editor = self._editor
        mode, values = editor["mode"], editor["values"]
        t = lambda key: _t(self._language, key)
        if mode in ("record", "new-record"):
            game = self._domain.manual if self._section == 0 else self._domain.catalogue
            result = []
            for field in game.all_fields:
                label = t(field.key) if field.key in ("name", "cost", "value", "effect", "trigger") else (field.label or field.key)
                kind = ("choice" if field.kind == "boolean" else
                        "number" if field.kind in ("integer", "number") else
                        "multiline" if field.key in ("effect", "trigger") else "text")
                choices = ()
                shown = values[field.key]
                if kind == "choice":
                    choices = (() if field.required else ("",)) + (t("yes"), t("no"))
                    shown = {"true": t("yes"), "false": t("no")}.get(shown, shown)
                result.append(_field_row(field.key, label, kind, shown,
                                         field.required, choices=choices))
            return result
        labels = {"game-name": "game-name", "restore-path": "restore-path",
                  "field-key": "field-key", "field-label": "field-label",
                  "field-kind": "field-kind", "required": "required", "profile-name": "profile-name",
                  "binding-action": "binding-action", "strokes": "strokes"}
        result = []
        for key, raw in values.items():
            kind, choices, shown = "text", (), raw
            if key == "field-kind":
                kind = "choice"
                choices = tuple(t(k) for k in ("text", "integer", "number", "boolean"))
                shown = t(raw)
            elif key == "required":
                kind, choices = "choice", (t("yes"), t("no"))
                shown = t("yes" if raw == "true" else "no")
            elif key == "strokes":
                kind = "multiline"
            result.append(_field_row(key, t(labels[key]), kind, shown, key != "required",
                                     readonly=mode == "field" and key == "field-key",
                                     help_text=_stroke_help(raw, self._language) if key == "strokes" else "",
                                     choices=choices))
        return result

    def _rows(self, *, binding_conflicts=None):
        if self._domain is None:
            return []
        t = lambda key: _t(self._language, key)
        rows = []
        if self._view == "fields" and self._section in (0, 2):
            game = self._domain.manual if self._section == 0 else self._domain.catalogue
            rows = [_row(id=f.key, title=f.label or f.key, detail=t(f.kind), origin=t("manual"))
                    for f in game.fields]
        elif self._view == "profiles" and self._section == 1:
            game = _game_bindings(self._domain)
            rows = [_row(id=p.id, title=p.name, origin=t("manual"),
                         detail=t("active-profile") if p.id == game.active_profile_id else "")
                    for p in game.profiles]
        elif self._section in (0, 2):
            game = self._domain.manual if self._section == 0 else self._domain.catalogue
            wanted = None
            if self._filter == 1:
                try:
                    wanted = _field_filter(game, self._query, self._language)
                except KnowledgeServiceError:
                    if self._notice == "ready":
                        self._notice = "filter-invalid"
                    return []
            for record in game.search():
                values = record.values
                query = self._query.casefold()
                if wanted is not None:
                    key, value = wanted
                    actual = values.get(key)
                    if type(value) is str and type(actual) is str:
                        matches = actual.casefold() == value.casefold()
                    else:
                        matches = type(actual) is type(value) and actual == value
                        if type(value) is float and type(actual) is int:
                            matches = actual == value
                    if not matches:
                        continue
                elif query and query not in record.id.casefold() and not any(
                        query in _format(value).casefold() for value in values.values()):
                    continue
                detail = " · ".join(f"{t(k)}: {_format(values[k])}"
                                    for k in ("cost", "value", "effect", "trigger")
                                    if values.get(k) is not None and _format(values[k]) != "")
                rows.append(_row(id=record.id, title=values["name"], origin=t("manual"),
                                 version=str(record.version), cost=_format(values.get("cost")),
                                 effect=_format(values.get("effect")), trigger=_format(values.get("trigger")),
                                 detail=detail))
        elif self._section == 1:
            game = _game_bindings(self._domain)
            if self._profile:
                profile = game.profile(self._profile)
                conflicts = {}
                for conflict in (profile.conflicts() if binding_conflicts is None else binding_conflicts):
                    conflicts.setdefault(conflict.first_id, conflict.second_id)
                    conflicts.setdefault(conflict.second_id, conflict.first_id)
                for binding in profile.bindings:
                    other = conflicts.get(binding.id, "")
                    summary = _stroke_summary(binding.strokes, self._language)
                    rows.append(_row(id=binding.id, title=binding.action, origin=t("manual"),
                                     detail=summary, profile=profile.name,
                                     combination=summary,
                                     conflict_id=other, conflict_text=t("conflict") if other else ""))
        elif self._section == 4:
            return []
        if self._view == "entries" and self._section == 1 and self._filter == 1:
            rows = [row for row in rows if row["conflict_id"]]
        if self._query and not (self._view == "entries" and self._section in (0, 2)):
            query = self._query.casefold()
            rows = [row for row in rows if any(query in text.casefold() for text in row.values())]
        return rows

    def _snapshot(self, games, *, hide=False, copy_schema=False):
        t = lambda key: _t(self._language, key)
        domain = None if hide else self._domain
        profile = None
        conflicts = None
        profile_name, opponents = "", []
        if domain is not None and self._game in games and self._section == 1 and self._view == "entries":
            profile = next((p for p in _game_bindings(domain).profiles if p.id == self._profile), None)
            if profile is not None:
                conflicts = profile.conflicts()
                if not self._uncertain:
                    profile_name = _string(profile.name, 80)
                    editor = self._editor
                    if editor and editor["mode"] == "binding" and editor["id"] == self._selected:
                        steps = {}
                        for conflict in conflicts:
                            if conflict.first_id == self._selected:
                                steps[conflict.second_id] = conflict.step + 1
                            elif conflict.second_id == self._selected:
                                steps[conflict.first_id] = conflict.step + 1
                        opponents = [{"id": b.id, "title": _string(b.action, 128), "step": steps[b.id]}
                                     for b in profile.bindings if b.id in steps]
        rows = [] if hide or self._section in (3, 4, 5) else self._rows(binding_conflicts=conflicts)
        total = len(domain.steps) if domain is not None and self._section == 4 else len(rows)
        copy_steps = []
        if self._section == 5:
            page = 0 if hide else self._page
            more = not hide and self._change_more and page + 1 < _MAX_CHANGE_PAGES
            steps = []
            for s in ([] if hide else self._change_items):
                title = f'#{s["seq"]} · {t("change-" + s["domain"])}'
                detail = f'{_CHANGE_LABELS[s["action"]][LANGUAGES.index(self._language)]} · {t("change-revision")} {s["revision"]}'
                steps.append(_row(id=str(s["seq"]), title=title, detail=detail))
                if copy_schema:
                    titles = _checked_copy([
                        f'#{s["seq"]} · {_TEXT["change-" + s["domain"]][i]}' for i in range(len(LANGUAGES))])
                    details = _checked_copy([
                        f'{_CHANGE_LABELS[s["action"]][i]} · {_TEXT["change-revision"][i]} {s["revision"]}'
                        for i in range(len(LANGUAGES))])
                    copy_steps.append({"id": str(s["seq"]), "title": titles, "detail": details})
        else:
            page = 0 if hide else min(self._page, max(0, (total - 1) // MAX_ROWS))
            more = (page + 1) * MAX_ROWS < total
            source_steps = [] if domain is None else list(reversed(domain.steps))[
                page * MAX_ROWS:(page + 1) * MAX_ROWS]
            steps = []
            for s in source_steps:
                steps.append(_row(id=str(s["number"]), title=t(s["action"]), detail=s["subject"],
                                  version=str(s["number"])))
                if copy_schema:
                    copy_steps.append({"id": str(s["number"]), "title": _copy_variants(s["action"]),
                                       "detail": None})
        visible = [] if hide else rows[page * MAX_ROWS:(page + 1) * MAX_ROWS]
        if not hide:
            self._page = page
        review = None if hide else self._review
        lines = []
        if review is not None:
            for key, detail in review.lines:
                if type(detail) is tuple:
                    number, record_id, before, after, error = detail
                    parts = [f"#{number}"]
                    if record_id:
                        parts.append(record_id)
                    parts.extend((f"{t('current-version')}: {before if before is not None else '—'}",
                                  f"{t('planned-version')}: {after if after is not None else '—'}"))
                    if error:
                        parts.append(t(error))
                    detail = " · ".join(parts)
                lines.append(t(key) + (" · " + detail if detail else ""))
        editor = None if hide else self._editor
        mode = editor["mode"] if editor else ""
        can_delete = bool(domain and self._selected and not self._dirty() and not self._uncertain
                          and (mode in ("record", "binding", "field")
                               or self._view == "fields"))
        notice = "dirty" if hide else self._notice
        # Preserve higher-priority notices and derive guidance only from the visible draft.
        issue, count = (self._field_issue() if not hide and not self._uncertain
                        and review is None and self._dirty() else ("", 0))
        if notice == "ready" and issue:
            notice = issue
        notice_count = None
        if notice == issue and issue in ("field-required-existing", "field-type-conflict") and count:
            notice_count = count
        if not hide and notice == "field-in-use":
            notice_count = self._field_block_count
        notice_text = t(notice) + (f" ({notice_count})" if notice_count is not None else "")
        result = {
            "games": [{"id": key, "title": name} for key, name in sorted(games.items())],
            "game_id": "" if hide else self._game, "section": 0 if hide else self._section,
            "view": 0 if hide else {"entries": 0, "fields": 1, "profiles": 2}[self._view],
            "rows": visible, "selected_id": "" if hide else self._selected,
            "binding_profile_name": profile_name, "binding_conflicts": opponents,
            "fields": [] if hide else self._ui_fields(),
            "query": "" if hide else self._query, "filter": 0 if hide else self._filter,
            "page": page, "more": more,
            "editing": editor is not None, "dirty": False if hide else self._dirty(),
            "can_save": not hide and not self._uncertain and review is None and self._valid_editor(),
            "can_delete": can_delete and review is None, "busy": False,
            "transfer_path": "" if hide else self._transfer_path, "steps": steps,
            "selected_step": "" if hide else self._step,
            "reviewing": review is not None, "review_id": review.token if review else "",
            "review_title": t(review.kind) if review else "", "review_lines": lines,
            "can_confirm": bool(review and review.valid and not self._uncertain),
            "notice": notice_text,
        }
        if copy_schema:
            _require(len(copy_steps) == len(steps) <= MAX_ROWS)
            result["ui_copy"] = {"language": self._language,
                                 "notice": _copy_variants(notice, notice_count), "steps": copy_steps}
        return result

    def _display_schema(self, snapshot):
        """Project fixed presentation keys without storage access."""
        if (snapshot["reviewing"] or not self._game or snapshot["game_id"] != self._game
                or self._domain is None):
            return None
        mode = self._editor["mode"] if self._editor is not None else ""
        fields = {}
        keys = set()
        builtin = {"name", "cost", "value", "effect", "trigger"}
        labels = {"game-name", "restore-path", "field-key", "field-label", "field-kind",
                  "required", "profile-name", "binding-action", "strokes"}
        specs = {}
        if mode in ("record", "new-record"):
            game = self._domain.manual if self._section == 0 else self._domain.catalogue
            specs = {field.key: field for field in game.all_fields}
        for row in snapshot["fields"]:
            key = row["id"]
            label, type_key, help_key, choices = "", "", "", []
            if mode in ("record", "new-record"):
                field = specs.get(key)
                if field is None:
                    return None
                label = key if key in builtin else ""
                if field.kind in ("text", "integer", "number", "boolean"):
                    type_key = field.kind
                if field.kind == "boolean":
                    choices = ([] if field.required else [""]) + ["yes", "no"]
            elif key in labels:
                label = key
                if key == "field-kind":
                    choices = ["text", "integer", "number", "boolean"]
                elif key == "required":
                    choices = ["yes", "no"]
                elif key == "strokes":
                    help_key = "strokes-help"
            else:
                return None
            if len(choices) != len(row["choices"]):
                return None
            # Choice captions and wire values are separate. The editor stores
            # canonical booleans and field kinds, never translated captions.
            raw = self._editor["values"].get(key, "") if choices else ""
            wire = ["true" if c == "yes" else "false" if c == "no" else c for c in choices]
            selected = raw if raw in wire else ""
            fields[key] = {"label": label, "type_label": type_key, "help": help_key,
                           "choices": choices, "selected": selected}
            keys.update(k for k in (label, type_key, help_key, *choices) if k)
        # OpenAI-Codex_BindingCopyAS: Only the selected saved binding supplies captions.
        selected_binding = None
        if (self._section == 1 and self._view == "entries" and not self._uncertain
                and snapshot["section"] == 1 and snapshot["view"] == 0
                and self._selected and snapshot["selected_id"] == self._selected):
            profile = next((p for p in _game_bindings(self._domain).profiles if p.id == self._profile), None)
            if profile is not None:
                selected_binding = next((b for b in profile.bindings if b.id == self._selected), None)
        rows = {}
        for row in snapshot["rows"]:
            detail_key, value = "", ""
            if self._section in (0, 2) and self._view == "entries":
                game = self._domain.manual if self._section == 0 else self._domain.catalogue
                record = game.get(row["id"])
                if record is None:
                    return None
                detail_key = "record"
                value = _format(record.values.get("value"))
                keys.update(("cost", "value", "effect", "trigger"))
            elif self._section in (0, 2) and self._view == "fields":
                game = self._domain.manual if self._section == 0 else self._domain.catalogue
                field = next((f for f in game.fields if f.key == row["id"]), None)
                if field is None:
                    return None
                detail_key = field.kind
            elif self._section == 1 and self._view == "profiles":
                if row["id"] == _game_bindings(self._domain).active_profile_id:
                    detail_key = "active-profile"
            elif self._section != 1 or self._view != "entries":
                return None
            projected = {"origin": "manual", "detail_key": detail_key, "value": value}
            if selected_binding is not None and row["id"] == selected_binding.id:
                current = _stroke_summary(selected_binding.strokes, self._language)
                if (row["detail"] == row["combination"] == current
                        and row["title"] == selected_binding.action and row["profile"] == profile.name):
                    texts = [_stroke_summary(selected_binding.strokes, lang) for lang in LANGUAGES]
                    if all(text and "\0" not in text and len(text.encode("utf-8")) <= 4096 for text in texts):
                        projected["binding_texts"] = texts
            rows[row["id"]] = projected
            keys.add("manual")
            if detail_key and detail_key != "record":
                keys.add(detail_key)
        if not (fields or rows) or len(fields) > 100 or len(rows) > 100 or len(keys) > 32:
            return None
        # User labels and values never select a translation key.
        return {"fields": fields, "rows": rows, "texts": {key: list(_TEXT[key]) for key in sorted(keys)}}

    def take_export_receipt(self):
        """Consume the internal receipt for one verified export."""
        receipt, self._export_receipt = self._export_receipt, None
        return receipt

    def handle(self, op, params, *, repository):
        """Optionally attach bounded display metadata to the existing response."""
        self._export_receipt = None
        copy_schema = type(params) is dict and "copy_schema" in params
        if copy_schema:
            _require("display_schema" in params and type(params["copy_schema"]) is int
                     and params["copy_schema"] == 1)
        if type(params) is dict and "display_schema" in params:
            _require(type(params["display_schema"]) is int and params["display_schema"] == 1)
            base = {key: value for key, value in params.items() if key not in ("display_schema", "copy_schema")}
            snapshot = self._handle(op, base, repository=repository, copy_schema=copy_schema)
            display = self._display_schema(snapshot)
            if display is not None:
                # The opt-in client also receives a localized fallback for older renderers.
                for row in snapshot["fields"]:
                    key = display["fields"][row["id"]]["type_label"]
                    if key:
                        row["type_label"] = _t(self._language, key)
            snapshot["display"] = display
            return snapshot
        return self._handle(op, params, repository=repository)

    def _handle(self, op, params, *, repository, copy_schema=False):
        """Handle one local request. Route field-edited through edit or refresh with edits."""
        _require(op == "workspace_knowledge")
        _keys(params, ("action", "value", "edits", "query", "filter", "language"))
        action = params["action"]
        _require(type(action) is str and action in _REQUESTS)
        value = _string(params["value"], 4096)
        query = _string(params["query"], 200)
        filter_index = params["filter"]
        _require(type(filter_index) is int and 0 <= filter_index <= 1)
        language = params["language"]
        _require(type(language) is str and language in LANGUAGES)
        edits = params["edits"]
        _require(type(edits) is dict and len(edits) <= 100)
        if action == "field-edited":
            _require(value in edits and len(edits) == 1)
        self._language = language
        if self._repository is not repository:
            if self._dirty() or self._review is not None:
                self._review = None  # A different root invalidates every pending ticket.
                return self._snapshot({}, hide=True, copy_schema=copy_schema)
            self.__init__()
            self._language = language
            self._repository = repository
        try:
            # Paging uses the already validated game list; document_steps rechecks
            # the selected game and root without materializing all game documents.
            games = (dict(self._change_games) if self._section == 5 and action == "page"
                     and not edits else _games(repository))
        except Exception:
            self._review = None  # An unavailable root cannot retain a usable ticket.
            if self._section == 5:
                self._clear_changes()
                self._page = 0
            self._notice = "failed"
            result = self._snapshot({}, hide=True, copy_schema=copy_schema)
            _set_snapshot_notice(result, self._notice, self._language)
            return result
        if self._game and self._game not in games and action not in ("game", "discard"):
            if self._section == 5:
                self._clear_changes()
                self._page = 0
            self._review = None
            self._notice = "stale"
            result = self._snapshot(games, hide=True, copy_schema=copy_schema)
            _set_snapshot_notice(result, self._notice, self._language)
            return result
        self._notice = "ready"
        try:
            if action == "binding-step":
                self._binding_step_gate(games)
            prior = self._draft_hash()
            self._sync_edits(edits)
            if self._review is not None and prior != self._draft_hash():
                self._review = None
                raise KnowledgeServiceError("stale")
            if self._review is None and self._section != 5:
                effective_filter = filter_index if self._view == "entries" and self._section in (0, 1, 2) else 0
                if query != self._query or effective_filter != self._filter:
                    self._page = 0
                self._query, self._filter = query, effective_filter
            if action in ("preview-import", "review-export", "preview-restore-file"):
                _knowledge_path(value)
            self._dispatch(action, value, repository, games)
            if action == "discard" and self._game and self._game not in games:
                self._game, self._domain, self._revision = "", None, 0
                self._reset_view()
            if action == "discard" and self._uncertain:
                self._refresh(repository, games)
            if action == "confirm" and self._game and self._game not in games:
                games = _games(repository)
        except KnowledgeServiceError as error:
            self._notice = str(error) if str(error) in _TEXT else "invalid"
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            self._notice = "invalid"
        except Exception:
            self._notice = "failed"
        if self._section == 5 and not self._change_cursors:
            result = self._snapshot({}, hide=True, copy_schema=copy_schema)
            _set_snapshot_notice(result, self._notice, self._language)
            return result
        return self._snapshot(games, copy_schema=copy_schema)


# OpenAI-Codex_KnowledgeService53
# OpenAI-Codex_SourceCode03
# OpenAI-Codex_StepsServiceV
# OpenAI-Codex_KnowledgeFixW

# OpenAI-Codex_RestoreKnowledgeY
# OpenAI-Codex_RequiredFieldAH
# OpenAI-Codex_KnowledgeLocaleAI
# OpenAI-Codex_BindingCopyAS
