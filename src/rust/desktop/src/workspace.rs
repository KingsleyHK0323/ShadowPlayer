//! Local workspace coordination for the desktop.
//!
//! OpenAI-Codex_native111_workspace

use crate::{messages::tr, worker::Worker, Desk, DeskWindow};
use serde::Deserialize;
use serde_json::{json, Value};
use slint::ComponentHandle;
use std::path::Path;
use std::rc::Rc;

const MAX_DOCUMENT: usize = 4 * 1024 * 1024;
const MAX_PATH: usize = 4096;
const MAX_ROWS: usize = 2048;

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct Snapshot {
    roots: Vec<String>,
    root_index: i32,
    files: Vec<String>,
    file_index: i32,
    file_name: String,
    document: String,
    steps: Vec<String>,
    records: Vec<String>,
    record_index: i32,
    record_page: i32,
    more_records: bool,
    can_save: bool,
    dirty: bool,
    workspace_path: String,
    changed: bool,
    #[serde(default)]
    warning: Option<String>,
    #[serde(default)]
    restore_target: Option<String>,
}

struct Pending {
    op: String,
    value: String,
    draft: String,
    recover_file: Option<String>,
}

/// Kept only in memory. The rows bind the source to the exact adopted model.
#[derive(Clone)]
struct ZipOrigin {
    path: String,
    sha256: String,
    rows: Value,
}

/// Owns a separate lazy bridge. The editor draft remains local until save succeeds.
#[derive(Default)]
pub struct Workspace {
    worker: Worker,
    zip_worker: Worker,
    pending: Option<Pending>,
    prompt: Option<(String, String)>,
    snapshot: Option<Snapshot>,
    draft: String,
    session_valid: bool,
    trained: Option<Value>,
    trained_sources: Option<Value>,
    loaded: Option<Value>,
    loaded_origin: Option<ZipOrigin>,
    handoff_origin: Option<ZipOrigin>,
    trained_origin: Option<ZipOrigin>,
}

fn string_model(values: &[String]) -> slint::ModelRc<slint::SharedString> {
    let values: Vec<slint::SharedString> = values.iter().map(|s| s.as_str().into()).collect();
    Rc::new(slint::VecModel::from(values)).into()
}

fn step_action(lang: i32, action: &str) -> Option<slint::SharedString> {
    let (us, gb, hk, tw, cn) = match action {
        "database_row_insert" => ("Added database row", "Added database row", "已新增資料庫記錄", "已新增資料庫記錄", "已添加数据库记录"),
        "database_row_update" => ("Updated database row", "Updated database row", "已更新資料庫記錄", "已更新資料庫記錄", "已更新数据库记录"),
        "database_row_delete" => ("Removed database row", "Removed database row", "已移除資料庫記錄", "已移除資料庫記錄", "已移除数据库记录"),
        "database_import_json" => ("Imported JSON or JSONL records", "Imported JSON or JSONL records", "已匯入 JSON 或 JSONL 記錄", "已匯入 JSON 或 JSONL 記錄", "已导入 JSON 或 JSONL 记录"),
        "database_export_jsonl" => ("Exported JSONL copy", "Exported JSONL copy", "已匯出 JSONL 副本", "已匯出 JSONL 副本", "已导出 JSONL 副本"),
        "save_text" => ("Saved learning-data file", "Saved learning-data file", "已儲存學習資料檔案", "已儲存學習資料檔案", "已保存学习数据文件"),
        "format_draft" => ("Formatted draft", "Formatted draft", "已格式化草稿", "已格式化草稿", "已格式化草稿"),
        "undo_draft" => ("Undid draft edit", "Undid draft edit", "已復原草稿編輯", "已復原草稿編輯", "已撤销草稿编辑"),
        "redo_draft" => ("Redid draft edit", "Redid draft edit", "已重做草稿編輯", "已重做草稿編輯", "已重做草稿编辑"),
        "rename_item" => ("Renamed workspace item", "Renamed workspace item", "已重新命名工作區項目", "已重新命名工作區項目", "已重命名工作区项目"),
        "move_items" => ("Moved workspace items", "Moved workspace items", "已移動工作區項目", "已移動工作區項目", "已移动工作区项目"),
        "import_items" => ("Imported copies", "Imported copies", "已匯入副本", "已匯入副本", "已导入副本"),
        "export_items" => ("Exported copies", "Exported copies", "已匯出副本", "已匯出副本", "已导出副本"),
        "move_to_recovery" => ("Moved items to recovery", "Moved items to recovery", "已移至復原區", "已移至復原區", "已移至恢复区"),
        "restore_recovery_item" => ("Restored recovery item", "Restored recovery item", "已還原復原區項目", "已還原復原區項目", "已恢复恢复区项目"),
        "undo_recovery_batch" => ("Restored recovery batch", "Restored recovery batch", "已還原整批項目", "已還原整批項目", "已恢复整批项目"),
        "create_file" => ("Created learning-data file", "Created learning-data file", "已建立學習資料檔案", "已建立學習資料檔案", "已创建学习数据文件"),
        "create_folder" => ("Created folder", "Created folder", "已建立資料夾", "已建立資料夾", "已创建文件夹"),
        "create_game_folder" => ("Created game folder", "Created game folder", "已建立遊戲資料夾", "已建立遊戲資料夾", "已创建游戏文件夹"),
        "edit_draft" => ("Edited draft", "Edited draft", "已編輯草稿", "已編輯草稿", "已编辑草稿"),
        "create_database" => ("Created SQLite database", "Created SQLite database", "已建立 SQLite 資料庫", "已建立 SQLite 資料庫", "已创建 SQLite 数据库"),
        "connect_game_folder" => ("Connected game folder", "Connected game folder", "已連接遊戲資料夾", "已連接遊戲資料夾", "已连接游戏文件夹"),
        _ => return None,
    };
    Some(tr(lang, us, gb, hk, tw, cn))
}

fn step_text(lang: i32, raw: &str) -> String {
    let unknown = || tr(lang, "Unrecognized step", "Unrecognised step",
        "無法辨識的步驟", "無法辨識的步驟", "无法识别的步骤").to_string();
    let Some((number, rest)) = raw.split_once(": ") else { return unknown() };
    if number.is_empty() || number.starts_with('0') || !number.bytes().all(|b| b.is_ascii_digit())
        || number.parse::<u64>().is_err()
    {
        return unknown();
    }
    let Some((action, rest)) = rest.split_once(" | ") else { return unknown() };
    // The target may itself contain the separator. Only the final field is the scope.
    let Some((target, scope)) = rest.rsplit_once(" | ") else { return unknown() };
    if target.is_empty() || target.chars().count() > 160 || target.chars().any(char::is_control) {
        return unknown();
    }
    let Some(action) = step_action(lang, action) else { return unknown() };
    let scope = match scope {
        "draft" => tr(lang, "Draft", "Draft", "草稿", "草稿", "草稿"),
        "saved" => tr(lang, "Saved", "Saved", "已儲存", "已儲存", "已保存"),
        _ => return unknown(),
    };
    format!("{number} · {action} · {target} · {scope}")
}

fn valid_index(index: i32, len: usize) -> bool {
    index == -1 || (index >= 0 && (index as usize) < len)
}

fn valid_snapshot(s: &Snapshot) -> bool {
    s.roots.len() <= 256
        && s.files.len() <= 20_000
        && s.steps.len() <= 20_000
        && s.records.len() <= 20_000
        && valid_index(s.root_index, s.roots.len())
        && valid_index(s.file_index, s.files.len())
        && valid_index(s.record_index, s.records.len())
        && s.record_page >= 0
        && s.document.len() <= MAX_DOCUMENT
        && s.workspace_path.len() <= MAX_PATH
        && s.file_name.len() <= MAX_PATH
        && (s.root_index >= 0 || (s.file_index == -1 && s.files.is_empty()))
        && (s.root_index < 0 || s.roots[s.root_index as usize] == s.workspace_path)
        && (s.file_index < 0 || s.files[s.file_index as usize] == s.file_name)
}

fn recovery_file_index(previous: &Snapshot, reopened: &Snapshot, file: &str) -> Option<usize> {
    if previous.workspace_path != reopened.workspace_path || previous.file_name != file {
        return None;
    }
    reopened.files.iter().position(|name| name == file)
}

fn same_document(previous: &Snapshot, reopened: &Snapshot, file: &str) -> bool {
    previous.workspace_path == reopened.workspace_path && previous.file_name == file
        && reopened.file_name == file && reopened.file_index >= 0
}

fn valid_rows(rows: &Value) -> bool {
    let Some(rows) = rows.as_array() else { return false };
    if !(12..=MAX_ROWS).contains(&rows.len()) {
        return false;
    }
    let mut previous = f64::NEG_INFINITY;
    let mut first_time = None;
    let mut first_action = None;
    let mut diverse = false;
    for row in rows {
        let Some(row) = row.as_array() else { return false };
        if row.len() != 4 {
            return false;
        }
        let Some(t) = row[0].as_f64() else { return false };
        let Some(x) = row[1].as_f64() else { return false };
        let Some(y) = row[2].as_f64() else { return false };
        let Some(a) = row[3].as_f64() else { return false };
        if !t.is_finite() || !x.is_finite() || !y.is_finite() || !a.is_finite()
            || t < previous || y < 0.0 || !(-1.0..=1.0).contains(&a)
        {
            return false;
        }
        let origin = *first_time.get_or_insert(t);
        let initial_action = *first_action.get_or_insert(a);
        if !(t - origin).is_finite() { return false; }
        diverse |= a != initial_action;
        previous = t;
    }
    diverse
}

fn valid_demonstration(rows: &Value, sources: &Value) -> bool {
    if !valid_rows(rows) {
        return false;
    }
    let (Some(rows), Some(sources)) = (rows.as_array(), sources.as_array()) else { return false };
    if rows.len() != sources.len() || rows[0][0].as_f64() != Some(0.0) {
        return false;
    }
    rows.iter().zip(sources).all(|(row, source)| {
        row[0].as_f64().is_some_and(|time| time >= 0.0) && match source.as_str() {
            Some("manual_keyboard" | "manual_pointer") => row[3].is_i64(),
            Some("manual_game_controller") => row[3].is_f64(),
            Some("unknown") => row[3].is_i64() || row[3].is_f64(),
            _ => false,
        }
    })
}

// A reply must still refer to the same selected database before its draft can be reset.
fn record_result(op: &str, previous: Option<&Snapshot>, next: &Snapshot) -> Option<bool> {
    if !matches!(op, "record-create" | "record-save" | "record-delete") {
        return None;
    }
    let old = previous?;
    if old.root_index < 0 || old.file_index < 0 || next.root_index < 0 || next.file_index < 0
        || old.workspace_path.is_empty() || old.file_name.is_empty()
        || old.workspace_path != next.workspace_path || old.file_name != next.file_name
        || next.warning.as_deref().is_some_and(|warning| warning != "step_unavailable")
        || (next.changed && op != "record-delete" && next.record_index < 0)
        || (next.changed && op == "record-delete" && next.record_index != -1)
    {
        return None;
    }
    Some(next.changed)
}

fn reset_record_draft(ui: &DeskWindow) {
    let desk = ui.global::<Desk>();
    desk.set_record_dirty(false);
    desk.set_record_reset(desk.get_record_reset().wrapping_add(1));
}

fn record_draft_blocked(ui: &DeskWindow) {
    let lang = ui.global::<Desk>().get_lang();
    set_status(ui, true, tr(lang,
        "Save or discard the current record draft before changing the workspace selection.",
        "Save or discard the current record draft before changing the workspace selection.",
        "切換工作區選取項目前，請先儲存或捨棄目前的記錄草稿。",
        "切換工作區選取項目前，請先儲存或捨棄目前的記錄草稿。",
        "切换工作区所选项目前，请先保存或放弃当前记录草稿。"));
}

fn valid_digest(value: &str) -> bool {
    value.len() == 64 && value.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

struct LoadedZip {
    rows: Value,
    version: u64,
    sha256: String,
    bytes: u64,
    extra: bool,
}

fn decode_zip(result: &Value) -> Option<LoadedZip> {
    if result.as_object()?.len() != 5 {
        return None;
    }
    let rows = result.get("rows")?;
    if !rows.as_array()?.is_empty() && !valid_rows(rows) {
        return None;
    }
    let version = result.get("version")?.as_u64()?;
    let sha256 = result.get("sha256")?.as_str()?;
    let bytes = result.get("bytes")?.as_u64()?;
    let extra = result.get("extra")?.as_bool()?;
    if !(1..=8).contains(&version) || !valid_digest(sha256) || bytes == 0 {
        return None;
    }
    Some(LoadedZip { rows: rows.clone(), version, sha256: sha256.to_owned(), bytes, extra })
}

fn absolute_path(value: &str, zip: bool) -> bool {
    if value.is_empty() || value.len() > MAX_PATH || value.contains('\0')
        || value.starts_with("//") || value.starts_with("\\\\")
    {
        return false;
    }
    let path = Path::new(value);
    path.is_absolute()
        && !path.components().any(|c| matches!(c, std::path::Component::ParentDir))
        && (!zip || path.extension().and_then(|s| s.to_str())
            .is_some_and(|s| s.eq_ignore_ascii_case("zip")))
}

fn relative_json(value: &str) -> bool {
    if value.is_empty() || value.len() > MAX_PATH || value.contains('\0') || value.contains(':') {
        return false;
    }
    let parts: Vec<&str> = value.split(['/', '\\']).collect();
    parts.iter().all(|part| !part.is_empty() && *part != "." && *part != "..")
        && parts.last().is_some_and(|name| {
            name.rsplit_once('.').is_some_and(|(_, ext)| ext.eq_ignore_ascii_case("json")
                || ext.eq_ignore_ascii_case("jsonl"))
        })
}

fn operation(op: &str) -> bool {
    matches!(op, "root-open" | "root-create" | "root-switch" | "files" | "file-open"
        | "new-json" | "save" | "trash" | "restore" | "db" | "db-page" | "record"
        | "record-create" | "record-save" | "record-delete" | "record-discard" | "load" | "export")
}

fn valid_value(op: &str, value: &str) -> bool {
    match op {
        "root-open" | "root-create" => absolute_path(value, false),
        "load" | "export" => absolute_path(value, true),
        "new-json" => relative_json(value),
        "root-switch" | "file-open" | "record" =>
            !value.is_empty() && value.len() <= 9 && (value == "0" || !value.starts_with('0'))
                && value.bytes().all(|b| b.is_ascii_digit()),
        "db-page" => matches!(value, "-1" | "1"),
        "save" | "record-create" | "record-save" =>
            value.len() <= MAX_DOCUMENT && (op == "save" || !value.is_empty()),
        _ => value.is_empty(),
    }
}

fn record_discard_ready(busy: bool, record_dirty: bool, value: &str) -> bool {
    !busy && record_dirty && value.is_empty()
}

fn record_action_with_draft(op: &str) -> bool {
    matches!(op, "record-create" | "record-save")
}

fn prompt_matches(prompt: Option<&(String, String)>, op: &str, value: &str) -> bool {
    prompt.is_some_and(|(pending_op, pending_value)| pending_op == op && pending_value == value)
}

fn needs_confirmation(op: &str, dirty: bool) -> bool {
    matches!(op, "root-create" | "new-json" | "save" | "trash" | "restore" | "load" | "export"
        | "record-create" | "record-save" | "record-delete") || dirty
}

fn set_status(ui: &DeskWindow, error: bool, message: slint::SharedString) {
    let desk = ui.global::<Desk>();
    desk.set_error(error);
    desk.set_status(message);
}

fn failed(ui: &DeskWindow) {
    let lang = ui.global::<Desk>().get_lang();
    set_status(ui, true, tr(lang,
        "Workspace operation failed. Reopen the folder to verify its current state before retrying.",
        "Workspace operation failed. Your draft is retained. Reopen the same folder to verify its state before saving.",
        "工作區操作失敗。草稿已保留。儲存前請重新開啟同一資料夾以核對狀態。",
        "工作區操作失敗。草稿已保留。儲存前請重新開啟同一資料夾以核對狀態。",
        "工作区操作失败。草稿已保留。保存前请重新打开同一文件夹以核对状态。"));
}

fn refused(ui: &DeskWindow) {
    let lang = ui.global::<Desk>().get_lang();
    set_status(ui, true, tr(lang,
        "This action is unavailable. Check the selection and workspace state.",
        "This action is unavailable. Check the selection and workspace state.",
        "此操作無法使用。請核對選取項目與工作區狀態。",
        "此操作無法使用。請核對選取項目與工作區狀態。",
        "此操作不可用。请核对所选项目与工作区状态。"));
}

fn prompt_for(ui: &DeskWindow, op: &str, value: &str, dirty: bool) {
    let desk = ui.global::<Desk>();
    let lang = desk.get_lang();
    let title = match op {
        "root-create" | "new-json" | "record-create" => tr(lang, "Confirm creation", "Confirm creation", "確認建立", "確認建立", "确认创建"),
        "save" | "record-save" => tr(lang, "Confirm overwrite", "Confirm overwrite", "確認覆寫", "確認覆寫", "确认覆盖"),
        "trash" | "record-delete" => tr(lang, "Confirm removal", "Confirm removal", "確認移除", "確認移除", "确认移除"),
        "restore" => tr(lang, "Confirm restoration", "Confirm restoration", "確認還原", "確認還原", "确认还原"),
        "load" => tr(lang, "Load the validated base model?", "Load the validated base model?", "要載入已驗證的基礎模型嗎？", "要載入已驗證的基礎模型嗎？", "要载入已验证的基础模型吗？"),
        "export" => tr(lang, "Confirm local ZIP export", "Confirm local ZIP export", "確認匯出本機 ZIP", "確認匯出本機 ZIP", "确认导出本地 ZIP"),
        "record-discard" => tr(lang, "Discard record draft?", "Discard record draft?", "要捨棄記錄草稿嗎？", "要捨棄記錄草稿嗎？", "要放弃记录草稿吗？"),
        _ => tr(lang, "Discard unsaved changes?", "Discard unsaved changes?", "要捨棄未儲存的變更嗎？", "要捨棄未儲存的變更嗎？", "要放弃未保存的更改吗？"),
    };
    let detail = match op {
        "root-create" | "new-json" | "record-create" => tr(lang,
            "Create a new item in the selected location. Existing items will be preserved.",
            "Create a new item in the selected location. Existing items will be preserved.",
            "在所選位置建立新項目，現有項目會保留。", "在所選位置建立新項目，現有項目會保留。",
            "在所选位置创建新项目，现有项目会保留。"),
        "save" => tr(lang, "The selected document will be written. A recovery copy is retained by the workspace service.", "The selected document will be written. A recovery copy is retained by the workspace service.", "將寫入所選文件。工作區服務會保留復原副本。", "將寫入所選文件。工作區服務會保留復原副本。", "将写入所选文档。工作区服务会保留恢复副本。"),
        "record-save" => tr(lang, "The selected database record will be updated.", "The selected database record will be updated.", "將更新所選資料庫記錄。", "將更新所選資料庫記錄。", "将更新所选数据库记录。"),
        "record-discard" => tr(lang,
            "Only the record draft will be discarded. The document draft is kept.",
            "Only the record draft will be discarded. The document draft is kept.",
            "只會捨棄記錄草稿，文件草稿會保留。", "只會捨棄記錄草稿，文件草稿會保留。",
            "只会放弃记录草稿，文档草稿会保留。"),
        "trash" => tr(lang, "Move the selected file to workspace trash.", "Move the selected file to workspace bin.", "將所選檔案移至工作區回收筒。", "將所選檔案移至工作區垃圾桶。", "将所选文件移至工作区回收站。"),
        "record-delete" => tr(lang, "Remove the selected database record; a recovery copy is retained.", "Remove the selected database record; a recovery copy is retained.", "將移除所選資料庫記錄，並保留復原副本。", "將移除所選資料庫記錄，並保留復原副本。", "将移除所选数据库记录，并保留恢复副本。"),
        "restore" => tr(lang, "Restore the most recent eligible item from workspace trash.", "Restore the most recent eligible item from the workspace bin.", "從工作區回收筒還原最近可還原的項目。", "從工作區垃圾桶還原最近可還原的項目。", "从工作区回收站恢复最近可恢复的项目。"),
        "load" => tr(lang, "Validate the local ZIP and adopt only its base imitation model if present. Other data remains in the original file. Visual, temporal and AI data are never adopted automatically.", "Validate the local ZIP and adopt only its base imitation model if present. Other data remains in the original file. Visual, temporal and AI data are never adopted automatically.", "驗證本機 ZIP；若有基礎模仿模型，僅採用該模型。其他資料保留於原件，視覺、時序及 AI 資料不會自動採用。", "驗證本機 ZIP；若有基礎模仿模型，僅採用該模型。其他資料保留於原件，視覺、時序及 AI 資料不會自動採用。", "验证本地 ZIP；若有基础模仿模型，仅采用该模型。其他数据保留于原件，视觉、时序及 AI 数据不会自动采用。"),
        "export" => tr(lang, "Write the current trained examples to a new local ZIP. Existing files will not be overwritten.", "Write the current trained examples to a new local ZIP. Existing files will not be overwritten.", "將目前訓練樣本寫入新的本機 ZIP，不會覆寫現有檔案。", "將目前訓練樣本寫入新的本機 ZIP，不會覆寫現有檔案。", "将当前训练样本写入新的本地 ZIP，不会覆盖现有文件。"),
        _ => tr(lang, "The current editor draft will be discarded if this action succeeds.", "The current editor draft will be discarded if this action succeeds.", "操作成功後將捨棄目前的編輯草稿。", "操作成功後將捨棄目前的編輯草稿。", "操作成功后将放弃当前的编辑草稿。"),
    };
    let detail = if dirty && matches!(op, "save" | "trash" | "restore" | "load" | "export"
        | "record-save" | "record-delete") {
        format!("{} {}", detail, tr(lang,
            "The editor also contains unsaved changes.",
            "The editor also contains unsaved changes.",
            "編輯器亦有未儲存的變更。", "編輯器亦有未儲存的變更。", "编辑器也有未保存的更改。"))
    } else { detail.to_string() };
    let detail = if matches!(op, "load" | "export") {
        format!("{detail}\n{value}")
    } else { detail };
    desk.set_prompt(title);
    desk.set_prompt_detail(detail.into());
    desk.set_confirm_label(tr(lang, "Confirm", "Confirm", "確認", "確認", "确认"));
    desk.set_confirming(true);
}

impl Workspace {
    fn selected(&self, op: &str, value: &str) -> bool {
        let Some(s) = self.snapshot.as_ref() else {
            return matches!(op, "root-open" | "root-create" | "load" | "export");
        };
        let index = value.parse::<usize>().ok();
        let database = s.file_index >= 0 && Path::new(&s.file_name).extension()
            .and_then(|e| e.to_str()).is_some_and(|e|
                ["db", "sqlite", "sqlite3"].iter().any(|suffix| e.eq_ignore_ascii_case(suffix)));
        match op {
            "root-switch" => index.is_some_and(|i| i < s.roots.len()),
            "file-open" => index.is_some_and(|i| i < s.files.len()),
            "record" => database && index.is_some_and(|i| i < s.records.len()),
            "files" | "new-json" => s.root_index >= 0,
            "save" => self.editable(),
            "trash" => s.file_index >= 0,
            "restore" => s.restore_target.is_some(),
            "db" | "record-create" => database,
            "db-page" => database && if value == "-1" { s.record_page > 0 } else { s.more_records },
            "record-save" | "record-delete" => database && s.record_index >= 0,
            _ => true,
        }
    }

    fn editable(&self) -> bool {
        self.snapshot.as_ref().is_some_and(|s| {
            s.file_index >= 0 && Path::new(&s.file_name).extension().and_then(|e| e.to_str())
                .is_some_and(|e| e.eq_ignore_ascii_case("json") || e.eq_ignore_ascii_case("jsonl"))
        })
    }

    fn dirty(&self) -> bool {
        self.snapshot.as_ref().is_some_and(|s| self.draft != s.document)
    }

    /// Refresh only the visible Steps after the display language changes.
    pub fn refresh_language(&self, ui: &DeskWindow) {
        if let Some(snapshot) = self.snapshot.as_ref() {
            let desk = ui.global::<Desk>();
            let lang = desk.get_lang();
            let labels: Vec<String> = snapshot.steps.iter().map(|raw| step_text(lang, raw)).collect();
            desk.set_steps(string_model(&labels));
        }
    }

    fn publish(&self, ui: &DeskWindow) {
        let Some(s) = self.snapshot.as_ref() else { return };
        let desk = ui.global::<Desk>();
        desk.set_roots(string_model(&s.roots));
        desk.set_root_index(s.root_index);
        desk.set_files(string_model(&s.files));
        desk.set_file_index(s.file_index);
        desk.set_file_name(s.file_name.as_str().into());
        desk.set_document(self.draft.as_str().into());
        self.refresh_language(ui);
        desk.set_records(string_model(&s.records));
        desk.set_record_index(s.record_index);
        desk.set_record_page(s.record_page);
        desk.set_more_records(s.more_records);
        desk.set_workspace_path(s.workspace_path.as_str().into());
        desk.set_dirty(self.dirty());
        desk.set_can_save(self.session_valid && self.editable() && self.dirty() && self.draft.len() <= MAX_DOCUMENT);
    }

    fn invalidate(&mut self, ui: &DeskWindow) {
        self.session_valid = false;
        self.prompt = None;
        let desk = ui.global::<Desk>();
        desk.set_can_save(false);
        desk.set_confirming(false);
    }

    /// Handle a workspace action. The caller repeats the exact action after confirmation.
    pub fn handle(&mut self, ui: &DeskWindow, op: &str, value: &str, confirmed: bool) -> bool {
        if !operation(op) && !matches!(op, "edit" | "discard") {
            return false;
        }
        if op == "edit" {
            if self.prompt.take().is_some() {
                ui.global::<Desk>().set_confirming(false);
            }
            if self.editable() {
                let previously_oversized = self.draft.len() > MAX_DOCUMENT;
                self.draft = value.to_owned();
                let desk = ui.global::<Desk>();
                desk.set_document(self.draft.as_str().into());
                desk.set_dirty(self.dirty());
                desk.set_can_save(self.session_valid && self.dirty() && self.draft.len() <= MAX_DOCUMENT);
                if self.draft.len() > MAX_DOCUMENT {
                    let lang = desk.get_lang();
                    set_status(ui, true, tr(lang,
                        "The draft exceeds the 4 MiB document limit. Your draft is retained.",
                        "The draft exceeds the 4 MiB document limit. Your draft is retained.",
                        "草稿超出 4 MiB 文件上限。草稿已保留。", "草稿超出 4 MiB 文件上限。草稿已保留。",
                        "草稿超出 4 MiB 文档上限。草稿已保留。"));
                } else if previously_oversized {
                    let lang = desk.get_lang();
                    set_status(ui, false, tr(lang,
                        "The draft is within the document limit.", "The draft is within the document limit.",
                        "草稿已符合文件大小上限。", "草稿已符合文件大小上限。", "草稿已符合文档大小上限。"));
                }
            } else {
                refused(ui);
            }
            return true;
        }
        if op == "record-discard" {
            let record_dirty = ui.global::<Desk>().get_record_dirty();
            if !record_discard_ready(self.busy(), record_dirty, value) {
                self.prompt = None;
                refused(ui);
            } else if confirmed {
                if !prompt_matches(self.prompt.take().as_ref(), op, value) {
                    refused(ui);
                    return true;
                }
                ui.global::<Desk>().set_confirming(false);
                reset_record_draft(ui);
            } else {
                self.prompt = Some((op.to_owned(), value.to_owned()));
                prompt_for(ui, op, value, false);
            }
            return true;
        }
        if op == "discard" {
            let record_dirty = ui.global::<Desk>().get_record_dirty();
            if !value.is_empty() || self.busy() {
                refused(ui);
            } else if !confirmed && (self.dirty() || record_dirty) {
                self.prompt = Some((op.to_owned(), value.to_owned()));
                prompt_for(ui, op, value, true);
            } else if confirmed {
                self.prompt = None;
                ui.global::<Desk>().set_confirming(false);
                if let Some(s) = self.snapshot.as_ref() {
                    self.draft = s.document.clone();
                }
                self.publish(ui);
                if record_dirty {
                    reset_record_draft(ui);
                }
            }
            return true;
        }
        // A record buffer belongs to the current database and selection. Do not
        // publish a different workspace snapshot over an unconfirmed draft.
        if ui.global::<Desk>().get_record_dirty() && !record_action_with_draft(op) {
            record_draft_blocked(ui);
            return true;
        }
        if self.busy() || !valid_value(op, value) || !self.selected(op, value)
            || (op == "save" && value != self.draft)
            || (op == "export" && (self.trained.is_none() || self.trained_origin.as_ref()
                .is_some_and(|origin| self.trained.as_ref() != Some(&origin.rows)
                    || !absolute_path(&origin.path, true) || !valid_digest(&origin.sha256))))
            || (!self.session_valid && !matches!(op, "root-open" | "root-create" | "load" | "export"))
        {
            self.prompt = None;
            refused(ui);
            return true;
        }
        let must_confirm = needs_confirmation(op, self.dirty() && !matches!(op, "load" | "export"));
        if confirmed {
            if !prompt_matches(self.prompt.take().as_ref(), op, value) {
                refused(ui);
                return true;
            }
            ui.global::<Desk>().set_confirming(false);
        } else if must_confirm {
            self.prompt = Some((op.to_owned(), value.to_owned()));
            prompt_for(ui, op, value, self.dirty());
            let target = if op == "restore" {
                self.snapshot.as_ref().and_then(|s| s.restore_target.as_deref())
            } else if matches!(op, "root-create" | "new-json") {
                Some(value)
            } else { None };
            if op == "root-open" && !self.session_valid && self.editable()
                && self.snapshot.as_ref().is_some_and(|s| s.workspace_path == value)
            {
                let desk = ui.global::<Desk>();
                desk.set_prompt(tr(desk.get_lang(),
                    "Reopen the workspace?", "Reopen the workspace?", "要重新開啟工作區嗎？",
                    "要重新開啟工作區嗎？", "要重新打开工作区吗？"));
                desk.set_prompt_detail(tr(desk.get_lang(),
                    "Reopen the same folder and document for verification. Your local draft will be retained; no write will be retried.",
                    "Reopen the same folder and document for verification. Your local draft will be retained; no write will be retried.",
                    "重新開啟同一資料夾與文件以核對狀態。將保留本機草稿，不會重試寫入。",
                    "重新開啟同一資料夾與文件以核對狀態。將保留本機草稿，不會重試寫入。",
                    "重新打开同一文件夹和文档以核对状态。将保留本地草稿，不会重试写入。"));
            }
            if op == "export" {
                if let Some(origin) = self.trained_origin.as_ref() {
                    let desk = ui.global::<Desk>();
                    let detail = tr(desk.get_lang(),
                        "The original ZIP will be read again and verified before copying it to the new file. Its additional data will be preserved.",
                        "The original ZIP will be read again and verified before copying it to the new file. Its additional data will be preserved.",
                        "複製至新檔前會重新讀取並驗證原始 ZIP，並保留其額外資料。",
                        "複製至新檔前會重新讀取並驗證原始 ZIP，並保留其額外資料。",
                        "复制到新文件前会重新读取并验证原始 ZIP，并保留其额外数据。");
                    desk.set_prompt_detail(format!("{detail}\n{}\n{value}", origin.path).into());
                }
            }
            if let Some(target) = target {
                let desk = ui.global::<Desk>();
                desk.set_prompt_detail(format!("{}\n{target}", desk.get_prompt_detail()).into());
            }
            return true;
        } else {
            self.prompt = None;
        }

        let (remote_op, params) = match op {
            "load" => ("load_zip".to_owned(), json!({ "path": value })),
            "export" => ("export_zip".to_owned(), self.export_params(value)),
            _ => (format!("workspace_{}", op.replace('-', "_")),
                json!({ "value": value, "confirmed": confirmed })),
        };
        let worker = if matches!(op, "load" | "export") { &mut self.zip_worker } else { &mut self.worker };
        match worker.submit(&remote_op, params) {
            Ok(_) => {
                if op == "load" {
                    self.loaded = None;
                    self.loaded_origin = None;
                    self.handoff_origin = None;
                }
                let recover_file = if op == "root-open" && !self.session_valid && self.editable()
                    && self.snapshot.as_ref().is_some_and(|s| s.workspace_path == value)
                {
                    self.snapshot.as_ref().map(|s| s.file_name.clone())
                } else { None };
                self.pending = Some(Pending {
                    op: op.to_owned(), value: value.to_owned(), draft: self.draft.clone(), recover_file,
                });
            }
            Err("request_too_large") => {
                let lang = ui.global::<Desk>().get_lang();
                set_status(ui, true, tr(lang,
                    "The draft exceeds the transfer limit. Your draft is retained.",
                    "The draft exceeds the transfer limit. Your draft is retained.",
                    "草稿超出傳輸上限。草稿已保留。", "草稿超出傳輸上限。草稿已保留。",
                    "草稿超出传输上限。草稿已保留。"));
            }
            Err(_) => refused(ui),
        }
        true
    }

    /// Poll without performing pipe IO on the UI thread.
    pub fn tick(&mut self, ui: &DeskWindow) {
        let zip = self.pending.as_ref().is_some_and(|p| matches!(p.op.as_str(), "load" | "export"));
        let reply = if zip { self.zip_worker.poll() } else { self.worker.poll() };
        let Some(reply) = reply else { return };
        let Some(pending) = self.pending.take() else {
            self.worker.cancel();
            self.zip_worker.cancel();
            self.invalidate(ui);
            failed(ui);
            return;
        };
        let result = match reply.result {
            Ok(value) => value,
            Err(_) => {
                if zip {
                    self.zip_failed(ui);
                } else {
                    // A missing reply cannot prove whether a write completed.
                    self.worker.cancel();
                    self.invalidate(ui);
                    failed(ui);
                }
                return;
            }
        };
        if pending.op == "load" {
            if let Some(loaded) = decode_zip(&result) {
                self.loaded = None;
                self.loaded_origin = None;
                if !loaded.rows.as_array().is_some_and(|rows| rows.is_empty()) {
                    self.loaded = Some(loaded.rows.clone());
                    self.loaded_origin = Some(ZipOrigin {
                        rows: loaded.rows, sha256: loaded.sha256.clone(), path: pending.value,
                    });
                }
                let lang = ui.global::<Desk>().get_lang();
                let label = if self.loaded.is_some() {
                    tr(lang, "ZIP validated. Base model ready to adopt.", "ZIP validated. Base model ready to adopt.",
                        "ZIP 已驗證。基礎模型可供採用。", "ZIP 已驗證。基礎模型可供採用。", "ZIP 已验证。基础模型可供采用。")
                } else {
                    tr(lang, "ZIP inspected. No base model was adopted.", "ZIP inspected. No base model was adopted.",
                        "ZIP 已檢視。沒有採用基礎模型。", "ZIP 已檢視。沒有採用基礎模型。", "ZIP 已检查。未采用基础模型。")
                };
                let extra = if loaded.extra {
                    tr(lang, "Additional data remains in the original ZIP.", "Additional data remains in the original ZIP.",
                        "額外資料保留於原始 ZIP。", "額外資料保留於原始 ZIP。", "额外数据保留在原始 ZIP。")
                } else { slint::SharedString::default() };
                set_status(ui, false, format!("{label} {extra} · v{} · {} B · SHA-256 {}",
                    loaded.version, loaded.bytes, loaded.sha256).into());
            } else {
                self.zip_worker.cancel();
                self.zip_failed(ui);
            }
            return;
        }
        if pending.op == "export" {
            let valid = result.as_object().is_some_and(|m| m.len() == 2)
                && result.get("bytes").and_then(Value::as_u64).is_some_and(|n| n > 0)
                && result.get("sha256").and_then(Value::as_str).is_some_and(valid_digest);
            if valid {
                let lang = ui.global::<Desk>().get_lang();
                set_status(ui, false, tr(lang, "Local ZIP exported.", "Local ZIP exported.",
                    "本機 ZIP 已匯出。", "本機 ZIP 已匯出。", "本地 ZIP 已导出。"));
            } else {
                self.zip_worker.cancel();
                self.zip_failed(ui);
            }
            return;
        }
        let snapshot = serde_json::from_value::<Snapshot>(result).ok().filter(valid_snapshot);
        let Some(snapshot) = snapshot else {
            self.worker.cancel();
            self.invalidate(ui);
            failed(ui);
            return;
        };
        // A late editor change must survive a successful remote operation.
        if self.draft != pending.draft {
            self.worker.cancel();
            self.invalidate(ui);
            failed(ui);
            return;
        }
        if pending.op == "save" && snapshot.warning.as_deref() == Some("invalid_document") {
            // The service guarantees this warning precedes any write.
            let same_file = self.snapshot.as_ref().is_some_and(|old|
                old.workspace_path == snapshot.workspace_path && old.file_name == snapshot.file_name);
            if snapshot.changed || !same_file || self.draft != pending.draft {
                self.worker.cancel();
                self.invalidate(ui);
                failed(ui);
            } else {
                let lang = ui.global::<Desk>().get_lang();
                set_status(ui, true, tr(lang,
                    "Invalid JSON or JSONL. No write was attempted. Correct the retained draft and save again.",
                    "Invalid JSON or JSONL. No write was attempted. Correct the retained draft and save again.",
                    "JSON 或 JSONL 格式無效。未嘗試寫入。請修正已保留的草稿後再儲存。",
                    "JSON 或 JSONL 格式無效。未嘗試寫入。請修正已保留的草稿後再儲存。",
                    "JSON 或 JSONL 格式无效。未尝试写入。请修正保留的草稿后再保存。"));
            }
            return;
        }
        if let Some(file) = pending.recover_file.as_ref() {
            // Reopening is read-only. Keep the old snapshot and draft until both reads succeed.
            let index = self.snapshot.as_ref()
                .and_then(|old| recovery_file_index(old, &snapshot, file));
            if pending.op != "root-open" || index.is_none() {
                self.worker.cancel();
                self.invalidate(ui);
                failed(ui);
                return;
            }
            let index = index.unwrap().to_string();
            match self.worker.submit("workspace_file_open", json!({"value": index, "confirmed": false})) {
                Ok(_) => self.pending = Some(Pending {
                    op: "recover-file".into(), value: file.clone(), draft: pending.draft,
                    recover_file: None,
                }),
                Err(_) => {
                    self.worker.cancel();
                    self.invalidate(ui);
                    failed(ui);
                }
            }
            return;
        }
        if pending.op == "recover-file" {
            let same_file = self.snapshot.as_ref()
                .is_some_and(|old| same_document(old, &snapshot, &pending.value));
            if !same_file {
                self.worker.cancel();
                self.invalidate(ui);
                failed(ui);
                return;
            }
            self.snapshot = Some(snapshot);
            self.draft = pending.draft;
            self.session_valid = true;
            self.publish(ui);
            let lang = ui.global::<Desk>().get_lang();
            set_status(ui, false, tr(lang,
                "Document reopened. Your draft is retained. Review it against the current file before saving.",
                "Document reopened. Your draft is retained. Review it against the current file before saving.",
                "文件已重新開啟，草稿已保留。儲存前請與目前檔案核對。",
                "文件已重新開啟，草稿已保留。儲存前請與目前檔案核對。",
                "文档已重新打开，草稿已保留。保存前请与当前文件核对。"));
            return;
        }
        let record_change = if matches!(pending.op.as_str(), "record-create" | "record-save" | "record-delete") {
            match record_result(&pending.op, self.snapshot.as_ref(), &snapshot) {
                Some(true) => true,
                Some(false) => {
                    let lang = ui.global::<Desk>().get_lang();
                    set_status(ui, true, tr(lang,
                        "No record change was reported. Your draft is retained.",
                        "No record change was reported. Your draft is retained.",
                        "未回報記錄變更。草稿已保留。", "未回報記錄變更。草稿已保留。",
                        "未报告记录更改。草稿已保留。"));
                    return;
                }
                None => {
                    self.worker.cancel();
                    self.invalidate(ui);
                    failed(ui);
                    return;
                }
            }
        } else { false };
        let changed = snapshot.changed;
        self.draft = snapshot.document.clone();
        self.snapshot = Some(snapshot);
        self.session_valid = true;
        self.publish(ui);
        if record_change {
            reset_record_draft(ui);
        }
        let lang = ui.global::<Desk>().get_lang();
        let message = if changed {
            tr(lang, "Workspace updated.", "Workspace updated.", "工作區已更新。", "工作區已更新。", "工作区已更新。")
        } else {
            tr(lang, "Workspace ready.", "Workspace ready.", "工作區已就緒。", "工作區已就緒。", "工作区已就绪。")
        };
        if let Some(warning) = self.snapshot.as_ref().and_then(|s| s.warning.as_deref()) {
            let message = match warning {
                "file_list_truncated" => tr(lang, "The file list was truncated.", "The file list was truncated.", "檔案清單已截短。", "檔案清單已截短。", "文件列表已截断。"),
                "scan_failed" | "open_failed" => tr(lang, "The workspace could not be fully read.", "The workspace could not be fully read.", "無法完整讀取工作區。", "無法完整讀取工作區。", "无法完整读取工作区。"),
                "recovery_unavailable" => tr(lang, "Recovery information is unavailable.", "Recovery information is unavailable.", "復原資訊無法使用。", "復原資訊無法使用。", "恢复信息不可用。"),
                "step_unavailable" => tr(lang, "The operation completed, but its step could not be recorded.", "The operation completed, but its step could not be recorded.", "操作已完成，但無法記錄步驟。", "操作已完成，但無法記錄步驟。", "操作已完成，但无法记录步骤。"),
                "confirmation_required" => tr(lang, "Confirmation was required. No change was made.", "Confirmation was required. No change was made.", "需要確認，未作變更。", "需要確認，未作變更。", "需要确认，未作更改。"),
                _ => tr(lang, "Workspace warning. Check the current state.", "Workspace warning. Check the current state.", "工作區警告。請核對目前狀態。", "工作區警告。請核對目前狀態。", "工作区警告。请核对当前状态。"),
            };
            set_status(ui, true, message);
        } else {
            set_status(ui, false, message);
        }
    }

    /// Cancel only in-flight work. An interrupted workspace cannot reuse its old indices.
    pub fn stop(&mut self, ui: &DeskWindow) {
        let pending = self.pending.take();
        self.prompt = None;
        self.loaded = None;
        self.loaded_origin = None;
        self.handoff_origin = None;
        ui.global::<Desk>().set_confirming(false);
        if let Some(pending) = pending {
            let zip = matches!(pending.op.as_str(), "load" | "export");
            if zip {
                self.zip_worker.cancel();
            } else {
                self.worker.cancel();
                self.invalidate(ui);
            }
            let lang = ui.global::<Desk>().get_lang();
            let message = if zip {
                tr(lang, "ZIP operation stopped. Check the destination before retrying an export.",
                    "ZIP operation stopped. Check the destination before retrying an export.",
                    "ZIP 操作已停止。重試匯出前請核對目的地。", "ZIP 操作已停止。重試匯出前請核對目的地。", "ZIP 操作已停止。重试导出前请核对目标位置。")
            } else {
                tr(lang, "Workspace operation stopped. Your draft is retained. Copy it if needed, then reopen the folder to verify the operation.",
                    "Workspace operation stopped. Your draft is retained. Copy it if needed, then reopen the folder to verify the operation.",
                    "工作區操作已停止。草稿已保留。如有需要請先複製草稿，再重新開啟資料夾核對操作。",
                    "工作區操作已停止。草稿已保留。如有需要請先複製草稿，再重新開啟資料夾核對操作。",
                    "工作区操作已停止。草稿已保留。如有需要请先复制草稿，再重新打开文件夹核对操作。")
            };
            set_status(ui, true, message);
        }
    }

    pub fn busy(&self) -> bool {
        self.pending.is_some() || self.worker.busy() || self.zip_worker.busy()
    }

    /// Supply a validated model without claiming known demonstration sources.
    pub fn sync_model(&mut self, rows: Value) {
        self.trained_sources = None;
        self.trained_origin = self.handoff_origin.take()
            .filter(|origin| origin.rows == rows && valid_rows(&rows));
        self.trained = if valid_rows(&rows) { Some(rows) } else { None };
    }

    /// Bind sources only after the shell has successfully trained and installed these rows.
    pub fn sync_demonstration(&mut self, rows: Value, sources: Value) -> bool {
        if !valid_demonstration(&rows, &sources) {
            return false;
        }
        self.handoff_origin = None;
        self.trained_origin = None;
        self.trained = Some(rows);
        self.trained_sources = Some(sources);
        true
    }

    fn export_params(&self, path: &str) -> Value {
        let mut params = json!({ "path": path, "rows": self.trained });
        if let Some(origin) = self.trained_origin.as_ref() {
            params["original_sha256"] = json!(origin.sha256);
            params["original_path"] = json!(origin.path);
        } else if let Some(sources) = self.trained_sources.as_ref() {
            params["sample_sources"] = sources.clone();
        }
        params
    }

    /// Take a validated ZIP candidate once. Adoption belongs to the shell.
    pub fn take_model(&mut self) -> Option<Value> {
        let rows = self.loaded.take()?;
        let origin = self.loaded_origin.take()?;
        if origin.rows != rows {
            return None;
        }
        self.handoff_origin = Some(origin);
        Some(rows)
    }

    /// Reject the pending adoption without changing the previously trained model.
    pub fn reject_model(&mut self) {
        self.handoff_origin = None;
    }

    fn zip_failed(&mut self, ui: &DeskWindow) {
        self.loaded = None;
        self.loaded_origin = None;
        self.handoff_origin = None;
        let lang = ui.global::<Desk>().get_lang();
        set_status(ui, true, tr(lang,
            "ZIP operation failed. The current model is unchanged. Verify the original ZIP and destination before retrying.",
            "ZIP operation failed. The current model is unchanged. Verify the original ZIP and destination before retrying.",
            "ZIP 操作失敗。目前模型未變更。重試前請核對原始 ZIP 與目的地。",
            "ZIP 操作失敗。目前模型未變更。重試前請核對原始 ZIP 與目的地。",
            "ZIP 操作失败。当前模型未更改。重试前请核对原始 ZIP 和目标位置。"));
    }
}

/// Pure checks used by the desktop self-check without opening a window or worker.
pub fn self_check() -> bool {
    let example = json!({
        "roots": ["/game"], "root_index": 0, "files": ["data.json"],
        "file_index": 0, "file_name": "data.json", "document": "{}",
        "steps": [], "records": [], "record_index": -1, "record_page": 0,
        "more_records": false, "can_save": false, "dirty": false,
        "workspace_path": "/game", "changed": false
    });
    let Ok(snapshot) = serde_json::from_value::<Snapshot>(example) else { return false };
    let mut workspace = Workspace::default();
    workspace.draft = snapshot.document.clone();
    workspace.snapshot = Some(snapshot.clone());
    let clean = !workspace.dirty() && workspace.editable() && valid_snapshot(&snapshot);
    workspace.draft = "{\"a\":1}".into();
    clean && workspace.dirty() && relative_json("data.jsonl")
        && !relative_json("../secret.json") && !relative_json("/data.json")
        && !valid_digest("bad") && decode_zip(&json!({"rows": []})).is_none()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rows() -> Value {
        Value::Array((0..12).map(|i| json!([i as f64, 2.0, 3.0, (i % 3) - 1])).collect())
    }

    #[test]
    fn demonstration_sources_are_typed_and_committed_only_after_validation() {
        let mut samples = rows();
        samples[1][3] = json!(0.5);
        let mut sources = Value::Array(vec![json!("manual_keyboard"); 12]);
        sources[1] = json!("manual_game_controller");
        sources[2] = json!("manual_pointer");
        sources[3] = json!("unknown");
        assert!(valid_demonstration(&samples, &sources));
        let mut workspace = Workspace::default();
        assert!(workspace.sync_demonstration(samples.clone(), sources.clone()));
        assert_eq!(workspace.export_params("new.zip")["sample_sources"], sources);
        assert!(workspace.export_params("new.zip").get("original_sha256").is_none());

        for (row, source) in [
            (0, "manual_game_controller"), (1, "manual_keyboard"), (1, "manual_pointer"),
            (0, "reviewed_ai_annotation"), (0, ""),
        ] {
            let mut bad = sources.clone();
            bad[row] = json!(source);
            assert!(!workspace.sync_demonstration(samples.clone(), bad));
            assert_eq!(workspace.trained.as_ref(), Some(&samples));
            assert_eq!(workspace.trained_sources.as_ref(), Some(&sources));
        }
        let mut bad_time = samples.clone();
        bad_time[0][0] = json!(1.0);
        assert!(!workspace.sync_demonstration(bad_time, sources.clone()));
        assert!(!workspace.sync_demonstration(samples.clone(), json!([])));
        assert_eq!(workspace.trained_sources.as_ref(), Some(&sources));
        workspace.sync_model(samples.clone());
        assert!(workspace.trained_sources.is_none());
        assert!(workspace.export_params("new.zip").get("sample_sources").is_none());

        workspace.handoff_origin = Some(ZipOrigin {
            path: "/model.zip".into(), sha256: "a".repeat(64), rows: samples.clone(),
        });
        workspace.sync_model(samples);
        let params = workspace.export_params("copy.zip");
        assert_eq!(params["original_sha256"], json!("a".repeat(64)));
        assert!(params.get("sample_sources").is_none());
    }

    #[test]
    fn record_discard_requires_a_current_empty_request_and_a_record_draft() {
        assert!(operation("record-discard"));
        assert!(record_discard_ready(false, true, ""));
        assert!(!record_discard_ready(true, true, ""));
        assert!(!record_discard_ready(false, false, ""));
        assert!(!record_discard_ready(false, true, "unexpected"));
        let pending = Some(("record-discard".to_owned(), String::new()));
        assert!(prompt_matches(pending.as_ref(), "record-discard", ""));
        assert!(!prompt_matches(None, "record-discard", ""));
        assert!(!prompt_matches(pending.as_ref(), "discard", ""));
        assert!(!prompt_matches(pending.as_ref(), "record-discard", "unexpected"));
        assert!(record_action_with_draft("record-create"));
        assert!(record_action_with_draft("record-save"));
        for op in ["record-delete", "record", "load", "export", "root-switch", "save"] {
            assert!(!record_action_with_draft(op));
        }
    }

    #[test]
    fn record_reset_requires_a_confirmed_change_in_the_same_database() {
        let data = json!({
            "roots": ["/game"], "root_index": 0, "files": ["data.sqlite3"],
            "file_index": 0, "file_name": "data.sqlite3", "document": "{}",
            "steps": [], "records": ["1"], "record_index": 0, "record_page": 0,
            "more_records": false, "can_save": false, "dirty": false,
            "workspace_path": "/game", "changed": false
        });
        let old: Snapshot = serde_json::from_value(data).unwrap();
        let mut next = old.clone();
        assert_eq!(record_result("record-save", Some(&old), &next), Some(false));
        next.changed = true;
        assert_eq!(record_result("record-save", Some(&old), &next), Some(true));
        assert_eq!(record_result("record-create", Some(&old), &next), Some(true));
        assert_eq!(record_result("record-delete", Some(&old), &next), None);
        next.record_index = -1;
        assert_eq!(record_result("record-delete", Some(&old), &next), Some(true));
        next.workspace_path = "/other".into();
        assert_eq!(record_result("record-delete", Some(&old), &next), None);
        next.workspace_path = old.workspace_path.clone();
        next.file_name = "other.sqlite3".into();
        assert_eq!(record_result("record-delete", Some(&old), &next), None);
        next.file_name = old.file_name.clone();
        next.warning = Some("confirmation_required".into());
        assert_eq!(record_result("record-delete", Some(&old), &next), None);
        assert_eq!(record_result("record", Some(&old), &next), None);
    }

    #[test]
    fn pure_self_check_and_zip_contract() {
        assert!(self_check());
        let digest = "a".repeat(64);
        let valid = json!({"rows": rows(), "version": 6, "sha256": digest, "bytes": 10, "extra": true});
        assert!(decode_zip(&valid).is_some());
        let mut bad = valid.clone();
        bad["sha256"] = json!("A".repeat(64));
        assert!(decode_zip(&bad).is_none());
        bad = valid;
        bad["rows"] = json!([]);
        assert!(decode_zip(&bad).is_some());
    }

    #[test]
    fn model_validation_rejects_invalid_or_stale_data() {
        let mut workspace = Workspace::default();
        assert!(valid_rows(&rows()));
        workspace.sync_model(rows());
        assert!(workspace.trained.is_some());
        workspace.sync_model(json!([[0, 1, 2, true]]));
        assert!(workspace.trained.is_none());
        let mut bad = rows();
        bad[5][0] = json!(-1);
        assert!(!valid_rows(&bad));
        bad = rows();
        bad[0][2] = json!(-1);
        assert!(!valid_rows(&bad));
        bad = rows();
        bad[0][3] = json!(2);
        assert!(!valid_rows(&bad));
        assert!(workspace.take_model().is_none());
    }

    #[test]
    fn zip_origin_is_bound_only_to_the_successful_handoff() {
        let mut workspace = Workspace::default();
        let a = rows();
        let origin = ZipOrigin {
            path: "C:\\models\\a.zip".into(), sha256: "a".repeat(64), rows: a.clone(),
        };
        workspace.loaded = Some(a.clone());
        workspace.loaded_origin = Some(origin.clone());
        assert_eq!(workspace.take_model(), Some(a.clone()));
        workspace.sync_model(a.clone());
        assert_eq!(workspace.trained_origin.as_ref().map(|o| o.path.as_str()), Some(origin.path.as_str()));

        // An unsuccessful later load or a rejected handoff cannot replace A.
        workspace.loaded = Some(a.clone());
        workspace.loaded_origin = Some(ZipOrigin {
            path: "C:\\models\\b.zip".into(), sha256: "b".repeat(64), rows: a.clone(),
        });
        assert_eq!(workspace.take_model(), Some(a.clone()));
        workspace.reject_model();
        assert_eq!(workspace.trained_origin.as_ref().map(|o| o.path.as_str()), Some(origin.path.as_str()));

        // A newly trained model has no ZIP origin even when its rows match.
        workspace.sync_model(a.clone());
        assert!(workspace.trained_origin.is_none());
        assert!(workspace.take_model().is_none());

        workspace.loaded = Some(a.clone());
        workspace.loaded_origin = Some(ZipOrigin { rows: json!([]), ..origin });
        assert!(workspace.take_model().is_none());
        assert!(workspace.handoff_origin.is_none());
    }

    #[test]
    fn mismatched_handoff_never_attaches_a_source() {
        let mut workspace = Workspace::default();
        workspace.handoff_origin = Some(ZipOrigin {
            path: "C:\\models\\a.zip".into(), sha256: "a".repeat(64), rows: rows(),
        });
        let mut other = rows();
        other[0][1] = json!(9);
        workspace.sync_model(other);
        assert!(workspace.trained.is_some());
        assert!(workspace.trained_origin.is_none());
        assert!(workspace.handoff_origin.is_none());
    }

    #[test]
    fn recovery_requires_the_same_workspace_and_document() {
        let example = json!({
            "roots": ["C:\\game"], "root_index": 0, "files": ["data.json"],
            "file_index": 0, "file_name": "data.json", "document": "{}",
            "steps": [], "records": [], "record_index": -1, "record_page": 0,
            "more_records": false, "can_save": false, "dirty": false,
            "workspace_path": "C:\\game", "changed": false
        });
        let old: Snapshot = serde_json::from_value(example).unwrap();
        let mut reopened = old.clone();
        assert_eq!(recovery_file_index(&old, &reopened, "data.json"), Some(0));
        assert!(same_document(&old, &reopened, "data.json"));
        reopened.document = "{\"external\":true}".into();
        assert!(same_document(&old, &reopened, "data.json"));
        reopened.file_name = "other.json".into();
        assert!(!same_document(&old, &reopened, "data.json"));
        assert!(recovery_file_index(&old, &reopened, "other.json").is_none());
        reopened.workspace_path = "C:\\other".into();
        assert!(recovery_file_index(&old, &reopened, "data.json").is_none());
        assert!(!same_document(&old, &reopened, "data.json"));
    }

    #[test]
    fn steps_project_each_language_without_changing_the_history() {
        let raw = "42: edit_draft | game | 名稱: 🧪.json | draft";
        let expected = [
            "42 · Edited draft · game | 名稱: 🧪.json · Draft",
            "42 · Edited draft · game | 名稱: 🧪.json · Draft",
            "42 · 已編輯草稿 · game | 名稱: 🧪.json · 草稿",
            "42 · 已編輯草稿 · game | 名稱: 🧪.json · 草稿",
            "42 · 已编辑草稿 · game | 名稱: 🧪.json · 草稿",
        ];
        for (lang, label) in expected.iter().enumerate() {
            assert_eq!(step_text(lang as i32, raw), *label);
        }
        assert_eq!(raw, "42: edit_draft | game | 名稱: 🧪.json | draft");
        assert_eq!(step_text(3, "7: save_text | data.json | saved"),
                   "7 · 已儲存學習資料檔案 · data.json · 已儲存");
        assert_eq!(step_text(4, "7: save_text | data.json | saved"),
                   "7 · 已保存学习数据文件 · data.json · 已保存");
    }

    #[test]
    fn steps_recognize_actions_and_reject_malformed_entries() {
        for action in [
            "database_row_insert", "database_row_update", "database_row_delete",
            "database_import_json", "database_export_jsonl", "save_text", "format_draft",
            "undo_draft", "redo_draft", "rename_item", "move_items", "import_items",
            "export_items", "move_to_recovery", "restore_recovery_item", "undo_recovery_batch",
            "create_file", "create_folder", "create_game_folder", "edit_draft",
            "create_database", "connect_game_folder",
        ] {
            for lang in 0..5 {
                assert!(step_action(lang, action).is_some());
            }
        }
        for raw in [
            "", "0: edit_draft | x | draft", "01: edit_draft | x | draft",
            "1: unknown | x | draft", "1: edit_draft | x | unknown",
            "1: edit_draft |  | draft", "1: edit_draft | x\n | draft",
            "1: edit_draft | x", "x: edit_draft | x | draft",
            "18446744073709551616: edit_draft | x | draft",
        ] {
            assert_eq!(step_text(0, raw), "Unrecognized step");
            assert_eq!(step_text(1, raw), "Unrecognised step");
            assert_eq!(step_text(2, raw), "無法辨識的步驟");
            assert_eq!(step_text(3, raw), "無法辨識的步驟");
            assert_eq!(step_text(4, raw), "无法识别的步骤");
        }
    }

    #[test]
    fn action_contract_and_confirmation_are_explicit() {
        assert!(operation("root-open"));
        assert!(!operation("workspace_delete"));
        assert!(valid_value("db-page", "-1"));
        assert!(!valid_value("db-page", "2"));
        assert!(valid_value("file-open", "0"));
        assert!(!valid_value("file-open", "-1"));
        assert!(relative_json("samples/a.jsonl"));
        for value in ["../a.json", "a/../b.json", "/a.json", "a.exe", "a\\..\\b.json"] {
            assert!(!relative_json(value));
        }
        assert!(needs_confirmation("save", false));
        assert!(needs_confirmation("load", false));
        assert!(needs_confirmation("root-switch", true));
        assert!(!needs_confirmation("file-open", false));
        assert!(!absolute_path("//server/share/a.zip", true));
    }
}

// OpenAI-Codex_native111_workspace_sync
// OpenAI-Codex_StepsLocale
// OpenAI-Codex_DemonstrationRecords
