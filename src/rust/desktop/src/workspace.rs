//! Local workspace coordination for the desktop.
//!
//! OpenAI-Codex_native111_workspace
//! OpenAI-Codex_SourceCode01
//! OpenAI-Codex_WorkspaceFormsN
//! OpenAI-Codex_WorkspaceStatus
//! OpenAI-Codex_WorkspaceControlsO
//! OpenAI-Codex_BatchShell52
//! OpenAI-Codex_EditorSaveGuard
//! OpenAI-Codex_EditorWire36
//! OpenAI-Codex_ZipGateAI
//! OpenAI-Codex_DraftLedgerAK
//! OpenAI-Codex_WorkspaceNamesAP
//! OpenAI-Codex_RecordConfirmAP
//! OpenAI-Codex_EditorConfirmAO
//! OpenAI-Codex_StepWireAQ
//! OpenAI-Codex_WorkspacePathAR
//! OpenAI-Codex_main_regression

use crate::{messages::tr, worker::Worker, workspace_pages::{PageToken, WorkspacePages}, Desk, DeskWindow};
use serde::Deserialize;
use serde_json::{json, Value};
use slint::ComponentHandle;
use std::collections::BTreeMap;
use std::path::Path;
use std::rc::Rc;

// OpenAI-Codex_StudioRust56
#[path = "studio.rs"]
mod studio;

// OpenAI-Codex_WorkspaceBridge
#[path = "workspace_transfer.rs"]
mod transfer;

// OpenAI-Codex_StepDisplay
#[path = "workspace_steps.rs"]
mod step_changes;

const MAX_DOCUMENT: usize = 4 * 1024 * 1024;
const MAX_PATH: usize = 4096;
const MAX_ROWS: usize = 2048;

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct Snapshot {
    roots: Vec<String>,
    root_index: i32,
    files: Vec<String>,
    #[serde(default)]
    folders: Vec<String>,
    file_index: i32,
    file_name: String,
    document: String,
    steps: Vec<String>,
    #[serde(default)]
    step_changes: Option<Value>,
    #[serde(default)]
    step_history_incomplete: bool,
    records: Vec<String>,
    record_index: i32,
    record_page: i32,
    more_records: bool,
    can_save: bool,
    dirty: bool,
    workspace_path: String,
    root_token: String,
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
    draft_revision: u64,
    recover_file: Option<String>,
}

/// Kept only in memory. The rows bind the source to the exact adopted model.
#[derive(Clone)]
struct ZipOrigin {
    path: String,
    sha256: String,
    rows: Value,
}

// OpenAI-Codex_WorkspaceControlsO: Bind a confirmation to the current editor.
#[derive(Clone, PartialEq, Eq)]
struct OrganizationProof {
    root: String,
    token: String,
    file: String,
    index: i32,
    revision: u64,
    document: String,
}

// OpenAI-Codex_RecordConfirmAP: Bind a record prompt to the selected database and draft.
#[derive(Clone, PartialEq, Eq)]
struct RecordPromptProof {
    root: String,
    token: String,
    file: String,
    file_index: i32,
    record_index: i32,
    record_id: Option<u64>,
    revision: u64,
    document: String,
    draft: String,
    draft_active: bool,
    ui_dirty: bool,
}

fn selected_record_id(s: &Snapshot) -> Option<u64> {
    let index = usize::try_from(s.record_index).ok()?;
    let (id, _) = s.records.get(index)?.split_once(": ")?;
    if id.is_empty() || id.starts_with('0') || !id.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    id.parse::<u64>().ok().filter(|id| *id <= i64::MAX as u64)
}

// OpenAI-Codex_RecordConfirmAP: Send only the verified relative database and record identity.
fn checked_record_params(s: &Snapshot, op: &str, value: &str) -> Option<Value> {
    if !matches!(op, "record-create" | "record-save" | "record-delete")
        || !valid_snapshot(s) || !database_file(s) || s.root_index < 0
        || !organization_path(&s.file_name, false, false)
        || (op == "record-delete" && !value.is_empty())
    {
        return None;
    }
    let id = selected_record_id(s);
    if (s.record_index >= 0 && id.is_none()) || (op != "record-create" && id.is_none()) {
        return None;
    }
    Some(json!({"value": value, "confirmed": true, "root_token": s.root_token.as_str(),
        "database": s.file_name.as_str(), "record_id": id}))
}
fn record_prompt_location(lang: i32, s: &Snapshot, id: Option<u64>, new: bool) -> Option<String> {
    if new {
        return Some(format!("{}\n{}\n{}", s.workspace_path, s.file_name, tr(lang,
            "New record", "New record", "新增記錄", "新增記錄", "新增记录")));
    }
    let id = id?;
    Some(format!("{}\n{}\n{} {id}", s.workspace_path, s.file_name, tr(lang,
        "Record ID", "Record ID", "記錄 ID", "記錄 ID", "记录 ID")))
}
// This proof stays in memory and never enters a UI model or an IPC request.
#[derive(Clone, PartialEq, Eq)]
struct ReviewProof {
    root: String,
    token: String,
    file: String,
    disk: String,
    draft: String,
}

/// Owns a separate lazy bridge. The editor draft remains local until save succeeds.
#[derive(Default)]
pub struct Workspace {
    worker: Worker,
    studio: studio::Studio,
    transfer: transfer::Transfers,
    pending: Option<Pending>,
    prompt: Option<(String, String)>,
    snapshot: Option<Snapshot>,
    draft: String,
    // Last full document published to Desk. Paged edits live in `pages` until publication.
    pages: Option<WorkspacePages>,
    // OpenAI-Codex_DraftLedgerAK: Numeric, session-local summaries only.
    draft_ledger: step_changes::DraftLedger,
    page_token: Option<PageToken>,
    page_id: u64,
    page_serial: u64,
    // An explicitly new record can have the same text as the previous record.
    record_draft_active: bool,
    draft_revision: u64,
    session_valid: bool,
    known_roots: BTreeMap<String, String>,
    recovery_active: bool,
    review_proof: Option<ReviewProof>,
    organization_proof: Option<OrganizationProof>,
    record_prompt_proof: Option<RecordPromptProof>,
    trained: Option<Value>,
    trained_sources: Option<Value>,
    // OpenAI-Codex_ZipGateAI: A review is valid only for this exact local request.
    zip_path: Option<String>,
    zip_review: Option<ZipReview>,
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
        && s.folders.len() <= 20_000
        && s.folders.iter().all(|folder| organization_path(folder, false, false))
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
        && (if s.root_index < 0 { s.workspace_path.is_empty() && s.root_token.is_empty() }
            else { !s.workspace_path.is_empty() && valid_digest(&s.root_token)
                && s.roots[s.root_index as usize] == s.workspace_path })
        && (s.file_index < 0 || s.files[s.file_index as usize] == s.file_name)
}

// OpenAI-Codex_StepWireAQ: A withdrawn snapshot cannot advertise history for a live root.
fn history_incomplete(snapshot: Option<&Snapshot>, valid: bool) -> bool {
    valid && snapshot.is_some_and(|s| s.root_index >= 0 && s.step_history_incomplete)
}

fn same_root(previous: &Snapshot, next: &Snapshot) -> bool {
    previous.root_index >= 0 && next.root_index >= 0
        && !previous.workspace_path.is_empty() && previous.workspace_path == next.workspace_path
        && valid_digest(&previous.root_token) && previous.root_token == next.root_token
}

fn recovery_file_index(previous: &Snapshot, reopened: &Snapshot, file: &str) -> Option<usize> {
    if !same_root(previous, reopened) || previous.file_name != file {
        return None;
    }
    reopened.files.iter().position(|name| name == file)
}

fn same_document(previous: &Snapshot, reopened: &Snapshot, file: &str) -> bool {
    same_root(previous, reopened) && previous.file_name == file
        && reopened.file_name == file && reopened.file_index >= 0
}

// OpenAI-Codex_MixedSaveAC: A normalized no-op retains the exact original.
// Effective mixed saves preserve the submitted text, including line endings.
fn mixed_newlines(text: &str) -> bool {
    let crlf = text.contains("\r\n");
    let rest = text.replace("\r\n", "");
    (crlf && (rest.contains('\r') || rest.contains('\n')))
        || (rest.contains('\r') && rest.contains('\n'))
}

fn save_reply_matches(previous: Option<&Snapshot>, next: &Snapshot, draft: &str) -> bool {
    let Some(old) = previous else { return false };
    if !same_document(old, next, &old.file_name) { return false; }
    if same_editor_text(&old.file_name, &old.document, draft) {
        return !next.changed && next.document == old.document;
    }
    if !next.changed { return false; }
    if mixed_newlines(&old.document) || mixed_newlines(draft) {
        return next.document == draft;
    }
    same_editor_text(&next.file_name, &next.document, draft)
}
// Pre-write warnings must not replace the active session or its retained draft.
fn prewrite_save_rejected(previous: Option<&Snapshot>, next: &Snapshot, submitted: &str, current: &str) -> bool {
    previous.is_some_and(|old| same_document(old, next, &old.file_name))
        && !next.changed && submitted == current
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
        || !same_root(old, next) || old.file_name != next.file_name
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
    set_status(ui, true, |lang| tr(lang,
        "Save or discard the current record draft before changing the workspace selection.",
        "Save or discard the current record draft before changing the workspace selection.",
        "切換工作區選取項目前，請先儲存或捨棄目前的記錄草稿。",
        "切換工作區選取項目前，請先儲存或捨棄目前的記錄草稿。",
        "切换工作区所选项目前，请先保存或放弃当前记录草稿。"));
}

fn valid_digest(value: &str) -> bool {
    value.len() == 64 && value.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

// OpenAI-Codex_ZipGateAI: The preview contains metadata only and never installs a model.
#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct ZipPreview {
    version: u64,
    sha256: String,
    bytes: u64,
    extra: bool,
    base_rows: u64,
    temporal: bool,
    temporal_rows: u64,
    visual_projects: u64,
    visual_examples: u64,
    review: bool,
    quality: bool,
}

struct ZipReview {
    path: String,
    preview: ZipPreview,
}

fn decode_preview(value: &Value) -> Option<ZipPreview> {
    let p: ZipPreview = serde_json::from_value(value.clone()).ok()?;
    if !(1..=8).contains(&p.version) || !valid_digest(&p.sha256) || p.bytes == 0
        || p.base_rows > MAX_ROWS as u64 || p.temporal_rows > MAX_ROWS as u64
    {
        return None;
    }
    Some(p)
}

fn matches_preview(p: &ZipPreview, loaded: &LoadedZip) -> bool {
    p.base_rows > 0 && loaded.rows.as_array().is_some_and(|r| r.len() as u64 == p.base_rows)
        && p.version == loaded.version && p.sha256 == loaded.sha256
        && p.bytes == loaded.bytes && p.extra == loaded.extra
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

// OpenAI-Codex_WorkspacePathAR: Unwrap only one exact pair at the four path entry points.
// Keep the borrowed spelling for prompts, cancellation, and the actual request.
fn workspace_path_op(op: &str) -> bool {
    matches!(op, "root-open" | "root-create" | "load" | "export")
}

fn workspace_input_path<'a>(op: &str, value: &'a str) -> Option<&'a str> {
    if !workspace_path_op(op) || value.len() > MAX_PATH || value.chars().any(char::is_control) {
        return None;
    }
    let path = if value.starts_with('"') || value.ends_with('"') {
        value.strip_prefix('"')?.strip_suffix('"')?
    } else {
        value
    };
    if path.contains('"') || path.starts_with("/\\") || path.split(['/', '\\']).any(|part| part == "..")
        || !absolute_path(path, matches!(op, "load" | "export"))
    {
        return None;
    }
    #[cfg(windows)]
    {
        // Only drive-rooted paths are accepted. Device names and alternate streams are not files.
        let mut components = Path::new(path).components();
        if !matches!(components.next(), Some(std::path::Component::Prefix(prefix))
            if matches!(prefix.kind(), std::path::Prefix::Disk(_)))
            || path.get(2..)?.chars().any(|c| matches!(c, ':' | '<' | '>' | '|' | '?' | '*'))
        {
            return None;
        }
        for component in components {
            if let std::path::Component::Normal(name) = component {
                let stem = name.to_str()?.split('.').next()?.trim_end_matches(' ').to_ascii_uppercase();
                let numbered = stem.strip_prefix("COM").or_else(|| stem.strip_prefix("LPT"));
                if matches!(stem.as_str(), "CON" | "PRN" | "AUX" | "NUL" | "CONIN$" | "CONOUT$")
                    || numbered.is_some_and(|n| matches!(n, "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8" | "9" | "¹" | "²" | "³"))
                {
                    return None;
                }
            }
        }
    }
    Some(path)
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

fn relative_database(value: &str) -> bool {
    if value.is_empty() || value.len() > MAX_PATH || value.contains(['\0', ':', '\\'])
        || value.chars().any(char::is_control)
    {
        return false;
    }
    let parts: Vec<&str> = value.split('/').collect();
    parts.iter().all(|part| !part.is_empty() && *part != "." && *part != "..")
        && parts.last().and_then(|name| name.rsplit_once('.'))
            .is_some_and(|(stem, ext)| !stem.is_empty() && ext.eq_ignore_ascii_case("sqlite3"))
}

fn database_file(s: &Snapshot) -> bool {
    s.file_index >= 0 && Path::new(&s.file_name).extension().and_then(|e| e.to_str())
        .is_some_and(|e| ["db", "sqlite", "sqlite3"].iter().any(|suffix| e.eq_ignore_ascii_case(suffix)))
}

// OpenAI-Codex_WorkspaceFormsN: Classify only a selected, validated snapshot.
fn document_kind(s: &Snapshot) -> i32 {
    if database_file(s) { return 2; }
    if s.file_index >= 0 && Path::new(&s.file_name).extension().and_then(|e| e.to_str())
        .is_some_and(|e| e.eq_ignore_ascii_case("json") || e.eq_ignore_ascii_case("jsonl"))
    { 1 } else { 0 }
}

// OpenAI-Codex_EditorConfirmAO: Display only the validated, selected text document.
fn text_prompt_location<'a>(s: &'a Snapshot, op: &str) -> Option<(&'a str, &'a str)> {
    if !matches!(op, "save" | "reload-file" | "discard")
        || !valid_snapshot(s) || s.root_index < 0 || s.file_index < 0
        || s.workspace_path.is_empty() || s.file_name.is_empty() || document_kind(s) != 1
    {
        return None;
    }
    Some((&s.workspace_path, &s.file_name))
}

fn append_text_prompt_location(ui: &DeskWindow, op: &str, snapshot: Option<&Snapshot>) {
    if let Some((root, file)) = snapshot.and_then(|s| text_prompt_location(s, op)) {
        let desk = ui.global::<Desk>();
        let detail = desk.get_prompt_detail();
        desk.set_prompt_detail(format!("{detail}\n{root}\n{file}").into());
    }
}


fn created_form_matches(previous: Option<&Snapshot>, next: &Snapshot, op: &str, value: &str) -> bool {
    let kind = match op { "new-json" => 1, "new-db" => 2, _ => return false };
    // A truncated list may still contain the explicitly opened new file.
    // Require its actual indexed entry before acknowledging the form.
    let selected = usize::try_from(next.file_index).ok()
        .and_then(|index| next.files.get(index)).is_some_and(|name| name == &next.file_name);
    next.changed && matches!(next.warning.as_deref(), None | Some("step_unavailable" | "file_list_truncated"))
        && selected && document_kind(next) == kind && next.file_name == value
        && previous.is_some_and(|old| same_root(old, next))
}

fn draft_target_allowed(snapshot: Option<&Snapshot>, record_dirty: bool) -> bool {
    match snapshot.map_or(0, document_kind) {
        1 => !record_dirty,
        2 => true,
        _ => false,
    }
}

// OpenAI-Codex_WorkspaceBridge: compare editor newlines without changing stored text.
fn same_editor_text(file: &str, left: &str, right: &str) -> bool {
    if left == right { return true; }
    let json = Path::new(file).extension().and_then(|s| s.to_str())
        .is_some_and(|ext| ext.eq_ignore_ascii_case("json") || ext.eq_ignore_ascii_case("jsonl"));
    if !json { return false; }
    fn normalized(text: &str) -> std::borrow::Cow<'_, str> {
        if text.contains('\r') {
            std::borrow::Cow::Owned(text.replace("\r\n", "\n").replace('\r', "\n"))
        } else { std::borrow::Cow::Borrowed(text) }
    }
    normalized(left) == normalized(right)
}

// Preserve untouched original line endings when a text widget returns LF only.
// A single contiguous edit is mapped back to the original UTF-8 boundaries.
fn page_editor_text(original: &str, edited: &str) -> String {
    if original == edited || !original.contains('\r') || edited.contains('\r') {
        return edited.to_owned();
    }
    let normalized = original.replace("\r\n", "\n").replace('\r', "\n");
    if normalized == edited { return original.to_owned(); }
    let prefix: usize = normalized.chars().zip(edited.chars())
        .take_while(|(a, b)| a == b).map(|(c, _)| c.len_utf8()).sum();
    let suffix: usize = normalized[prefix..].chars().rev().zip(edited[prefix..].chars().rev())
        .take_while(|(a, b)| a == b).map(|(c, _)| c.len_utf8()).sum();
    fn original_offset(text: &str, offset: usize) -> usize {
        let mut chars = text.char_indices().peekable();
        let mut normalized_bytes = 0;
        while let Some((index, c)) = chars.next() {
            if normalized_bytes == offset { return index; }
            if c == '\r' {
                if chars.peek().is_some_and(|(_, next)| *next == '\n') { chars.next(); }
                normalized_bytes += 1;
            } else {
                normalized_bytes += c.len_utf8();
            }
        }
        text.len()
    }
    let start = original_offset(original, prefix);
    let end = original_offset(original, normalized.len() - suffix);
    let newline = if original.contains("\r\n") { "\r\n" } else { "\r" };
    let inserted = edited[prefix..edited.len() - suffix].replace('\n', newline);
    let mut result = String::with_capacity(start + inserted.len() + original.len() - end);
    result.push_str(&original[..start]);
    result.push_str(&inserted);
    result.push_str(&original[end..]);
    result
}

// OpenAI-Codex_WorkspaceControlsO: Match the portable organization API.
fn organization_op(op: &str) -> bool {
    matches!(op, "new-folder" | "rename-file" | "move-file")
}

fn organization_path(value: &str, single: bool, root_allowed: bool) -> bool {
    if root_allowed && value == "." { return true; }
    if value.is_empty() || value.len() > MAX_PATH { return false; }
    let parts: Vec<_> = value.split('/').collect();
    if parts.len() > 64 || (single && parts.len() != 1) { return false; }
    parts.iter().all(|part| {
        if part.is_empty() || *part == "." || *part == ".." || part.len() > 255
            || part.chars().any(|c| c.is_control() || "<>:\"\\|?*".contains(c))
            || part.ends_with([' ', '.'])
        { return false; }
        let stem = part.split('.').next().unwrap_or("").to_ascii_lowercase();
        !matches!(stem.as_str(), "con" | "prn" | "aux" | "nul")
            && !["com", "lpt"].iter().any(|prefix| stem.strip_prefix(*prefix)
                .is_some_and(|n| matches!(n, "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8" | "9" | "¹" | "²" | "³")))
    })
}

// OpenAI-Codex_WorkspaceNamesAP: Match the backend's platform name comparison.
fn workspace_name_eq(left: &str, right: &str) -> bool {
    if cfg!(windows) { left.to_lowercase() == right.to_lowercase() } else { left == right }
}
fn organization_target(s: &Snapshot, op: &str, value: &str) -> Option<String> {
    if s.root_index < 0 { return None; }
    if op == "new-folder" {
        if !organization_path(value, false, false) { return None; }
        let parent = value.rsplit_once('/').map_or(".", |(p, _)| p);
        return ((parent == "." || s.folders.iter().any(|f| f == parent))
            && !s.folders.iter().chain(s.files.iter()).any(|f| workspace_name_eq(f, value)))
            .then(|| value.to_owned());
    }
    if document_kind(s) != 1 || !organization_path(&s.file_name, false, false) { return None; }
    let (parent, name) = s.file_name.rsplit_once('/').unwrap_or((".", s.file_name.as_str()));
    match op {
        "rename-file" if organization_path(value, true, false)
            && Path::new(value).extension() == Path::new(name).extension()
            && !workspace_name_eq(value, name) =>
        {
            Some(if parent == "." { value.to_owned() } else { format!("{parent}/{value}") })
        }
        "move-file" if organization_path(value, false, true) && !workspace_name_eq(value, parent)
            && (value == "." || s.folders.iter().any(|f| f == value)) =>
        {
            Some(if value == "." { name.to_owned() } else { format!("{value}/{name}") })
        }
        _ => None,
    }
}

// Only submitted operations that can change storage need to drain on exit.
fn storage_write(op: &str) -> bool {
    matches!(op, "transfer-apply" | "save" | "export" | "root-create" | "new-json" | "new-db"
        | "trash" | "restore" | "record-create" | "record-save" | "record-delete"
        | "new-folder" | "rename-file" | "move-file")
}

fn operation(op: &str) -> bool {
    matches!(op, "root-open" | "root-create" | "root-switch" | "files" | "file-open"
        | "new-json" | "new-db" | "review-recovery" | "save" | "trash" | "restore" | "db" | "db-page" | "record"
        | "record-create" | "record-save" | "record-delete" | "record-discard" | "load" | "export" | "reload-file"
        | "new-folder" | "rename-file" | "move-file")
}

fn valid_value(op: &str, value: &str) -> bool {
    match op {
        "root-open" | "root-create" => absolute_path(value, false),
        "load" | "export" => absolute_path(value, true),
        "new-json" => relative_json(value),
        "new-db" => relative_database(value),
        "new-folder" => organization_path(value, false, false),
        "rename-file" => organization_path(value, true, false),
        "move-file" => organization_path(value, false, true),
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
    matches!(op, "root-create" | "new-json" | "new-db" | "review-recovery" | "save" | "trash" | "restore" | "load" | "export"
        | "record-create" | "record-save" | "record-delete" | "reload-file"
        | "new-folder" | "rename-file" | "move-file") || dirty
}

// OpenAI-Codex_WorkspaceStatus
fn zip_status(lang: i32, has_base: bool, has_extra: bool, version: u64, bytes: u64, sha256: &str) -> slint::SharedString {
    let label = if has_base {
        tr(lang, "ZIP validated. Base model adopted.", "ZIP validated. Base model adopted.",
            "ZIP 已驗證。基礎模型已採用。", "ZIP 已驗證。基礎模型已採用。", "ZIP 已验证。基础模型已采用。")
    } else {
        tr(lang, "ZIP inspected. No base model was adopted.", "ZIP inspected. No base model was adopted.",
            "ZIP 已檢視。沒有採用基礎模型。", "ZIP 已檢視。沒有採用基礎模型。", "ZIP 已检查。未采用基础模型。")
    };
    let extra = if has_extra {
        tr(lang, "Additional data remains in the original ZIP.", "Additional data remains in the original ZIP.",
            "額外資料保留於原始 ZIP。", "額外資料保留於原始 ZIP。", "额外数据保留在原始 ZIP。")
    } else { slint::SharedString::default() };
    format!("{label} {extra} · v{version} · {bytes} B · SHA-256 {sha256}").into()
}

// OpenAI-Codex_ZipGateAI: Display only verified metadata, with a separate adoption decision.
fn zip_review_prompt(ui: &DeskWindow, review: &ZipReview) {
    let desk = ui.global::<Desk>();
    let lang = desk.get_lang();
    let p = &review.preview;
    let yes_no = |v: bool| if v {
        tr(lang, "Yes", "Yes", "有", "有", "有")
    } else {
        tr(lang, "No", "No", "無", "無", "无")
    };
    let title = if p.base_rows > 0 {
        tr(lang, "Adopt the base model?", "Adopt the base model?", "要採用基礎模型嗎？", "要採用基礎模型嗎？", "要采用基础模型吗？")
    } else {
        tr(lang, "ZIP review", "ZIP review", "ZIP 審查摘要", "ZIP 審查摘要", "ZIP 审查摘要")
    };
    let scope = if p.base_rows > 0 {
        tr(lang, "Only the base imitation model will be adopted. Other data, capture and AI will not be enabled.",
            "Only the base imitation model will be adopted. Other data, capture and AI will not be enabled.",
            "僅採用基礎模仿模型，不會啟用其他資料、擷取或 AI。",
            "僅採用基礎模仿模型，不會啟用其他資料、擷取或 AI。",
            "仅采用基础模仿模型，不会启用其他数据、采集或 AI。")
    } else {
        tr(lang, "No base model is available to adopt. The current model remains unchanged.",
            "No base model is available to adopt. The current model remains unchanged.",
            "沒有可採用的基礎模型。目前模型保持不變。",
            "沒有可採用的基礎模型。目前模型保持不變。",
            "没有可采用的基础模型。当前模型保持不变。")
    };
    let labels = tr(lang,
        "Version|Bytes|Base rows|Temporal model|Temporal rows|Visual projects|Visual examples|Review|Quality|Additional data",
        "Version|Bytes|Base rows|Temporal model|Temporal rows|Visual projects|Visual examples|Review|Quality|Additional data",
        "版本|位元組|基礎列|時序模型|時序列|視覺專案|視覺示範|審查|品質|額外資料",
        "版本|位元組|基礎列|時序模型|時序列|視覺專案|視覺示範|審查|質素|額外資料",
        "版本|字节|基础行|时序模型|时序行|视觉项目|视觉示例|审查|质量|额外数据");
    let labels: Vec<_> = labels.split('|').collect();
    if labels.len() != 10 { return; }
    let detail = format!(
        "{}\n{}\n{}: {} · {}: {}\nSHA-256 {}\n{}: {}\n{}: {} · {}: {}\n{}: {} · {}: {}\n{}: {} · {}: {} · {}: {}",
        review.path, scope, labels[0], p.version, labels[1], p.bytes, p.sha256,
        labels[2], p.base_rows, labels[3], yes_no(p.temporal), labels[4], p.temporal_rows,
        labels[5], p.visual_projects, labels[6], p.visual_examples,
        labels[7], yes_no(p.review), labels[8], yes_no(p.quality), labels[9], yes_no(p.extra));
    desk.set_prompt(title);
    desk.set_prompt_detail(detail.into());
    desk.set_confirm_label(if p.base_rows > 0 {
        tr(lang, "Adopt", "Adopt", "採用", "採用", "采用")
    } else {
        tr(lang, "Close", "Close", "關閉", "關閉", "关闭")
    });
    desk.set_confirming(true);
}

fn zip_gate_failed(ui: &DeskWindow) {
    set_status(ui, true, |lang| tr(lang,
        "ZIP review or adoption failed. The current model is unchanged. Review the file again before adopting.",
        "ZIP review or adoption failed. The current model is unchanged. Review the file again before adopting.",
        "ZIP 審查或採用失敗。目前模型未變更。採用前請重新審查檔案。",
        "ZIP 審查或採用失敗。目前模型未更改。採用前請重新審查檔案。",
        "ZIP 审查或采用失败。当前模型未更改。采用前请重新审查文件。"));
}

fn workspace_status(lang: i32, changed: bool, warning: Option<&str>) -> slint::SharedString {
    if let Some(warning) = warning {
        return match warning {
            "file_list_truncated" => tr(lang, "The file list was truncated.", "The file list was truncated.", "檔案清單已截短。", "檔案清單已截短。", "文件列表已截断。"),
            "scan_failed" | "open_failed" => tr(lang, "The workspace could not be fully read.", "The workspace could not be fully read.", "無法完整讀取工作區。", "無法完整讀取工作區。", "无法完整读取工作区。"),
            "recovery_unavailable" => tr(lang, "Recovery information is unavailable.", "Recovery information is unavailable.", "復原資訊無法使用。", "復原資訊無法使用。", "恢复信息不可用。"),
            "step_unavailable" => tr(lang, "The operation completed, but its step could not be recorded.", "The operation completed, but its step could not be recorded.", "操作已完成，但無法記錄步驟。", "操作已完成，但無法記錄步驟。", "操作已完成，但无法记录步骤。"),
            "confirmation_required" => tr(lang, "Confirmation was required. No change was made.", "Confirmation was required. No change was made.", "需要確認，未作變更。", "需要確認，未作更改。", "需要确认，未作更改。"),
            _ => tr(lang, "Workspace warning. Check the current state.", "Workspace warning. Check the current state.", "工作區警告。請核對目前狀態。", "工作區警告。請核對目前狀態。", "工作区警告。请核对当前状态。"),
        };
    }
    if changed {
        tr(lang, "Workspace updated.", "Workspace updated.", "工作區已更新。", "工作區已更新。", "工作区已更新。")
    } else {
        tr(lang, "Workspace ready.", "Workspace ready.", "工作區已就緒。", "工作區已就緒。", "工作区已就绪。")
    }
}

fn set_status(ui: &DeskWindow, error: bool, render: impl Fn(i32) -> slint::SharedString) {
    let desk = ui.global::<Desk>();
    desk.set_error(error);
    crate::messages::publish_status(ui, render);
}

// OpenAI-Codex_StepWireAQ: Describe a retained draft only when one exists.
fn workspace_failed(lang: i32, retained: bool) -> slint::SharedString {
    if retained {
        tr(lang, "Workspace operation failed. Your draft is retained. Reopen the same folder to verify its state before saving.",
            "Workspace operation failed. Your draft is retained. Reopen the same folder to verify its state before saving.",
            "工作區操作失敗。草稿已保留。儲存前請重新開啟同一資料夾以核對狀態。",
            "工作區操作失敗。草稿已保留。儲存前請重新開啟同一資料夾以核對狀態。",
            "工作区操作失败。草稿已保留。保存前请重新打开同一文件夹以核对状态。")
    } else {
        tr(lang, "Workspace operation failed. Reopen the folder to verify its current state before retrying.",
            "Workspace operation failed. Reopen the folder to verify its current state before retrying.",
            "工作區操作失敗。重試前請重新開啟資料夾以核對目前狀態。",
            "工作區操作失敗。重試前請重新開啟資料夾以核對目前狀態。",
            "工作区操作失败。重试前请重新打开文件夹以核对当前状态。")
    }
}

fn workspace_stopped(lang: i32, retained: bool) -> slint::SharedString {
    if retained {
        tr(lang, "Workspace operation stopped. Your draft is retained. Copy it if needed, then reopen the folder to verify the operation.",
            "Workspace operation stopped. Your draft is retained. Copy it if needed, then reopen the folder to verify the operation.",
            "工作區操作已停止。草稿已保留。如有需要請先複製草稿，再重新開啟資料夾核對操作。",
            "工作區操作已停止。草稿已保留。如有需要請先複製草稿，再重新開啟資料夾核對操作。",
            "工作区操作已停止。草稿已保留。如有需要请先复制草稿，再重新打开文件夹核对操作。")
    } else {
        tr(lang, "Workspace operation stopped. Reopen the folder to verify the operation.",
            "Workspace operation stopped. Reopen the folder to verify the operation.",
            "工作區操作已停止。請重新開啟資料夾以核對操作。",
            "工作區操作已停止。請重新開啟資料夾以核對操作。",
            "工作区操作已停止。请重新打开文件夹以核对操作。")
    }
}

fn refused(ui: &DeskWindow) {
    set_status(ui, true, |lang| tr(lang,
        "This action is unavailable. Check the selection and workspace state.",
        "This action is unavailable. Check the selection and workspace state.",
        "此操作無法使用。請核對選取項目與工作區狀態。",
        "此操作無法使用。請核對選取項目與工作區狀態。",
        "此操作不可用。请核对所选项目与工作区状态。"));
}

fn workspace_path_refused(ui: &DeskWindow, zip: bool) {
    set_status(ui, true, |lang| if zip {
        tr(lang, "Enter a local absolute ZIP path. One pair of surrounding double quotes is allowed. Remove control characters and parent-directory segments.",
            "Enter a local absolute ZIP path. One pair of surrounding double quotes is allowed. Remove control characters and parent-directory segments.",
            "請輸入本機 ZIP 絕對路徑，可使用一對首尾雙引號。不可含控制字元或上層目錄片段。",
            "請輸入本機 ZIP 絕對路徑，可使用一對首尾雙引號。不可含控制字元或上層目錄片段。",
            "请输入本地 ZIP 绝对路径，可使用一对首尾双引号。不可含控制字符或上级目录片段。")
    } else {
        tr(lang, "Enter a local absolute folder path. One pair of surrounding double quotes is allowed. Remove control characters and parent-directory segments.",
            "Enter a local absolute folder path. One pair of surrounding double quotes is allowed. Remove control characters and parent-directory segments.",
            "請輸入本機資料夾絕對路徑，可使用一對首尾雙引號。不可含控制字元或上層目錄片段。",
            "請輸入本機資料夾絕對路徑，可使用一對首尾雙引號。不可含控制字元或上層目錄片段。",
            "请输入本地文件夹绝对路径，可使用一对首尾双引号。不可含控制字符或上级目录片段。")
    });
}

fn prompt_for(ui: &DeskWindow, op: &str, value: &str, dirty: bool) {
    let desk = ui.global::<Desk>();
    let lang = desk.get_lang();
    let title = match op {
        "root-open" => tr(lang, "Open workspace folder?", "Open workspace folder?", "要開啟工作區資料夾嗎？", "要開啟工作區資料夾嗎？", "要打开工作区文件夹吗？"),
        "new-folder" => tr(lang, "Confirm folder creation", "Confirm folder creation", "確認建立資料夾", "確認建立資料夾", "确认创建文件夹"),
        "rename-file" => tr(lang, "Confirm rename", "Confirm rename", "確認重新命名", "確認重新命名", "确认重命名"),
        "move-file" => tr(lang, "Confirm move", "Confirm move", "確認移動", "確認移動", "确认移动"),
        "root-create" | "new-json" | "new-db" | "record-create" => tr(lang, "Confirm creation", "Confirm creation", "確認建立", "確認建立", "确认创建"),
        "save" | "record-save" => tr(lang, "Confirm overwrite", "Confirm overwrite", "確認覆寫", "確認覆寫", "确认覆盖"),
        "trash" | "record-delete" => tr(lang, "Confirm removal", "Confirm removal", "確認移除", "確認移除", "确认移除"),
        "restore" => tr(lang, "Confirm restoration", "Confirm restoration", "確認還原", "確認還原", "确认还原"),
        "load" => tr(lang, "Read the local ZIP for review?", "Read the local ZIP for review?", "要讀取本機 ZIP 以供審查嗎？", "要讀取本機 ZIP 以供審查嗎？", "要读取本地 ZIP 以供审查吗？"),
        "export" => tr(lang, "Confirm local ZIP export", "Confirm local ZIP export", "確認匯出本機 ZIP", "確認匯出本機 ZIP", "确认导出本地 ZIP"),
        "reload-file" => tr(lang, "Reload the selected file?", "Reload the selected file?", "要重新載入所選檔案嗎？", "要重新載入所選檔案嗎？", "要重新加载所选文件吗？"),
        "record-discard" => tr(lang, "Discard record draft?", "Discard record draft?", "要捨棄記錄草稿嗎？", "要捨棄記錄草稿嗎？", "要放弃记录草稿吗？"),
        _ => tr(lang, "Discard unsaved changes?", "Discard unsaved changes?", "要捨棄未儲存的變更嗎？", "要捨棄未儲存的變更嗎？", "要放弃未保存的更改吗？"),
    };
    let detail = match op {
        "root-open" => tr(lang, "Open the specified local workspace folder.", "Open the specified local workspace folder.",
            "開啟指定的本機工作區資料夾。", "開啟指定的本機工作區資料夾。", "打开指定的本地工作区文件夹。"),
        "new-folder" => tr(lang, "Create a folder in this workspace.", "Create a folder in this workspace.", "在此工作區建立資料夾。", "在此工作區建立資料夾。", "在此工作区创建文件夹。"),
        "rename-file" => tr(lang, "Rename the selected file in this workspace.", "Rename the selected file in this workspace.", "重新命名此工作區所選檔案。", "重新命名此工作區所選檔案。", "重命名此工作区所选文件。"),
        "move-file" => tr(lang, "Move the selected file within this workspace.", "Move the selected file within this workspace.", "在此工作區內移動所選檔案。", "在此工作區內移動所選檔案。", "在此工作区内移动所选文件。"),
        "root-create" | "new-json" | "new-db" | "record-create" => tr(lang,
            "Create a new item in the selected location. Existing items will be preserved.",
            "Create a new item in the selected location. Existing items will be preserved.",
            "在所選位置建立新項目，現有項目會保留。", "在所選位置建立新項目，現有項目會保留。",
            "在所选位置创建新项目，现有项目会保留。"),
        "save" => tr(lang, "The selected document will be written. A recovery copy is retained by the workspace service.", "The selected document will be written. A recovery copy is retained by the workspace service.", "將寫入所選文件。工作區服務會保留復原副本。", "將寫入所選文件。工作區服務會保留復原副本。", "将写入所选文档。工作区服务会保留恢复副本。"),
        "record-save" => tr(lang, "The selected database record will be updated.", "The selected database record will be updated.", "將更新所選資料庫記錄。", "將更新所選資料庫記錄。", "将更新所选数据库记录。"),
        "reload-file" => tr(lang, "Read the selected file again. No changes will be written.", "Read the selected file again. No changes will be written.",
            "重新讀取所選檔案，不會寫入變更。", "重新讀取所選檔案，不會寫入變更。", "重新读取所选文件，不会写入更改。"),
        "record-discard" => tr(lang,
            "The current record draft will be replaced with the last read record.",
            "The current record draft will be replaced with the last read record.",
            "目前記錄草稿將還原為上次讀取的記錄。", "目前記錄草稿將還原為上次讀取的記錄。",
            "当前记录草稿将恢复为上次读取的记录。"),
        "trash" => tr(lang, "Move the selected file to workspace trash.", "Move the selected file to workspace bin.", "將所選檔案移至工作區回收筒。", "將所選檔案移至工作區垃圾桶。", "将所选文件移至工作区回收站。"),
        "record-delete" => tr(lang, "Remove the selected database record; a recovery copy is retained.", "Remove the selected database record; a recovery copy is retained.", "將移除所選資料庫記錄，並保留復原副本。", "將移除所選資料庫記錄，並保留復原副本。", "将移除所选数据库记录，并保留恢复副本。"),
        "restore" => tr(lang, "Restore the most recent eligible item from workspace trash.", "Restore the most recent eligible item from the workspace bin.", "從工作區回收筒還原最近可還原的項目。", "從工作區垃圾桶還原最近可還原的項目。", "从工作区回收站恢复最近可恢复的项目。"),
        "load" => tr(lang, "Read and validate the local ZIP to show its contents for review. No model will be adopted at this stage.", "Read and validate the local ZIP to show its contents for review. No model will be adopted at this stage.", "讀取並驗證本機 ZIP 以顯示審查摘要。此階段不會採用模型。", "讀取並驗證本機 ZIP 以顯示審查摘要。此階段不會採用模型。", "读取并验证本地 ZIP 以显示审查摘要。此阶段不会采用模型。"),
        "export" => tr(lang, "Write the current trained examples to a new local ZIP. Existing files will not be overwritten.", "Write the current trained examples to a new local ZIP. Existing files will not be overwritten.", "將目前訓練樣本寫入新的本機 ZIP，不會覆寫現有檔案。", "將目前訓練樣本寫入新的本機 ZIP，不會覆寫現有檔案。", "将当前训练样本写入新的本地 ZIP，不会覆盖现有文件。"),
        _ => tr(lang, "The current editor draft will be discarded if this action succeeds.", "The current editor draft will be discarded if this action succeeds.", "操作成功後將捨棄目前的編輯草稿。", "操作成功後將捨棄目前的編輯草稿。", "操作成功后将放弃当前的编辑草稿。"),
    };
    let detail = if dirty && matches!(op, "root-open" | "save" | "trash" | "restore" | "load" | "export"
        | "record-save" | "record-delete") {
        format!("{} {}", detail, tr(lang,
            "The editor also contains unsaved changes.",
            "The editor also contains unsaved changes.",
            "編輯器亦有未儲存的變更。", "編輯器亦有未儲存的變更。", "编辑器也有未保存的更改。"))
    } else { detail.to_string() };
    let detail = if dirty && op == "new-db" {
        format!("{detail} {}", tr(lang,
            "The current editor draft will be discarded if the database is created.",
            "The current editor draft will be discarded if the database is created.",
            "建立資料庫後，目前的編輯草稿將被捨棄。",
            "建立資料庫後，目前的編輯草稿將被捨棄。",
            "创建数据库后，当前编辑草稿将被放弃。"))
    } else { detail };
    let detail = if matches!(op, "root-open" | "load" | "export") {
        format!("{detail}\n{value}")
    } else { detail };
    desk.set_prompt(title);
    desk.set_prompt_detail(detail.into());
    desk.set_confirm_label(tr(lang, "Confirm", "Confirm", "確認", "確認", "确认"));
    desk.set_confirming(true);
}

impl Workspace {
    fn current_draft(&self) -> &str {
        self.pages.as_ref().map_or(self.draft.as_str(), |pages| pages.draft())
    }

    // IDs are never reused, including after a file change or a discard.
    fn renew_page(&mut self) -> bool {
        self.page_id = 0;
        self.page_token = None;
        let Some(pages) = self.pages.as_ref() else { return false };
        let Some(serial) = self.page_serial.checked_add(1) else { return false };
        self.page_serial = serial;
        self.page_id = serial;
        self.page_token = Some(pages.page().token);
        true
    }

    fn reset_pages(&mut self) {
        self.draft_ledger.clear();
        self.pages = self.text_editable().then(|| WorkspacePages::new(self.draft.clone()));
        self.page_id = 0;
        self.page_token = None;
        if self.pages.is_some() { self.renew_page(); }
    }

    // Record only accepted page edits. A full revert ends the local ledger.
    fn finish_draft_step(&mut self, delta: Option<step_changes::DraftDelta>) -> bool {
        let dirty = self.dirty();
        if !self.session_valid || !dirty {
            self.draft_ledger.clear();
        } else if let Some(delta) = delta {
            self.draft_ledger.record(delta);
        }
        dirty
    }

    fn publish_draft_steps(&self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        desk.set_pending_text_steps(string_model(&self.draft_ledger.labels(desk.get_lang())));
    }

    fn accepts_full_save(&self, value: &str) -> bool {
        value == self.draft || value == self.current_draft()
    }

    fn page_id_matches(&self, id: &str) -> bool {
        self.page_id != 0 && self.page_token.is_some() && id == self.page_id.to_string()
    }

    fn publish_page(&self, ui: &DeskWindow, replace_text: bool) {
        let desk = ui.global::<Desk>();
        if let Some(pages) = self.pages.as_ref().filter(|_| self.page_id != 0) {
            let page = pages.page();
            let range = page.token.range();
            let bounded = |n: usize| n.min(i32::MAX as usize) as i32;
            if replace_text { desk.set_editor_page_text(page.text.into()); }
            desk.set_editor_page_start(bounded(range.start));
            desk.set_editor_page_end(bounded(range.end));
            desk.set_editor_total_bytes(bounded(pages.draft().len()));
            desk.set_editor_has_previous(page.has_previous);
            desk.set_editor_has_next(page.has_next);
            desk.set_editor_page_id(self.page_id.to_string().as_str().into());
        } else {
            if replace_text { desk.set_editor_page_text("".into()); }
            desk.set_editor_page_start(0);
            desk.set_editor_page_end(0);
            desk.set_editor_total_bytes(0);
            desk.set_editor_has_previous(false);
            desk.set_editor_has_next(false);
            desk.set_editor_page_id("".into());
        }
    }

    fn reject_page(&self, ui: &DeskWindow) {
        self.publish_page(ui, true);
        refused(ui);
    }

    fn page_action(&mut self, ui: &DeskWindow, op: &str, value: &str) {
        let (id, edit) = if op == "edit-page" {
            let Some((id, text)) = value.split_once(':') else { self.reject_page(ui); return };
            (id, Some(text))
        } else { (value, None) };
        if !self.text_editable() || !self.page_id_matches(id) || self.page_serial == u64::MAX
            || (edit.is_some() && !draft_target_allowed(self.snapshot.as_ref(), ui.global::<Desk>().get_record_dirty()))
            || (edit.is_none() && self.busy())
            || (edit.is_some() && self.session_valid && !self.draft_ledger.can_record())
        {
            self.reject_page(ui);
            return;
        }
        let Some(token) = self.page_token.clone() else { self.reject_page(ui); return };
        let Some(pages) = self.pages.as_mut() else { self.reject_page(ui); return };
        let (has_previous, has_next) = {
            let page = pages.page();
            (page.has_previous, page.has_next)
        };
        let previously_oversized = pages.draft().len() > MAX_DOCUMENT;
        let mut delta = None;
        let result = match (op, edit) {
            ("edit-page", Some(text)) => {
                let Some(revision) = self.draft_revision.checked_add(1) else { self.reject_page(ui); return };
                let page = pages.page();
                let original = page.text;
                let text = page_editor_text(original, text);
                let changed = text != original;
                if changed { delta = step_changes::DraftDelta::between(page.token.range(), original, &text); }
                let result = pages.replace_page(&token, &text);
                if result.is_ok() && changed { self.draft_revision = revision; }
                result
            }
            ("editor-previous", None) if has_previous => pages.previous_page(&token),
            ("editor-next", None) if has_next => pages.next_page(&token),
            _ => { self.reject_page(ui); return; }
        };
        if result.is_err() || !self.renew_page() { self.reject_page(ui); return; }
        if edit.is_some() {
            self.clear_transfer(ui);
            self.prompt = None;
            self.review_proof = None;
            self.organization_proof = None;
            let desk = ui.global::<Desk>();
            desk.set_confirming(false);
            let dirty = self.finish_draft_step(delta);
            self.publish_draft_steps(ui);
            desk.set_dirty(dirty || self.recovery_active || self.studio.has_draft());
            desk.set_can_save(self.can_save());
            if self.current_draft().len() > MAX_DOCUMENT {
                set_status(ui, true, |lang| tr(lang,
                    "The draft exceeds the 4 MiB document limit. Your draft is retained.",
                    "The draft exceeds the 4 MiB document limit. Your draft is retained.",
                    "草稿超出 4 MiB 文件上限。草稿已保留。", "草稿超出 4 MiB 文件上限。草稿已保留。",
                    "草稿超出 4 MiB 文档上限。草稿已保留。"));
            } else if previously_oversized {
                set_status(ui, false, |lang| tr(lang,
                    "The draft is within the document limit.", "The draft is within the document limit.",
                    "草稿已符合文件大小上限。", "草稿已符合文件大小上限。", "草稿已符合文档大小上限。"));
            }
        } else {
            // Publish the full draft at explicit navigation boundaries, not per keystroke.
            self.draft = self.current_draft().to_owned();
            ui.global::<Desk>().set_document(self.draft.as_str().into());
        }
        self.publish_page(ui, edit.is_none());
    }

    fn selected(&self, op: &str, value: &str) -> bool {
        let Some(s) = self.snapshot.as_ref() else {
            return matches!(op, "root-open" | "root-create" | "load" | "export");
        };
        let index = value.parse::<usize>().ok();
        let database = database_file(s);
        match op {
            "root-switch" => index.is_some_and(|i| i < s.roots.len()),
            "file-open" => index.is_some_and(|i| i < s.files.len()),
            "record" => database && index.is_some_and(|i| i < s.records.len()),
            "reload-file" => self.editable() && s.file_index >= 0,
            "files" | "new-json" | "new-db" => s.root_index >= 0,
            "new-folder" | "rename-file" | "move-file" =>
                self.session_valid && !self.dirty() && !self.record_draft_active
                    && !self.recovery_active && organization_target(s, op, value).is_some(),
            "save" => self.text_editable() && self.can_save(),
            "trash" => s.file_index >= 0,
            "restore" => s.restore_target.is_some(),
            "db" => database,
            "record-create" => database && self.record_draft_active && !self.recovery_active
                && value == self.draft && !value.is_empty(),
            "db-page" => database && if value == "-1" { s.record_page > 0 } else { s.more_records },
            "record-save" => database && s.record_index >= 0 && self.can_save() && value == self.draft,
            "record-delete" => database && s.record_index >= 0 && !self.recovery_active,
            _ => true,
        }
    }

    fn organization_proof(&self, op: &str, value: &str) -> Option<OrganizationProof> {
        if !self.selected(op, value) { return None; }
        let s = self.snapshot.as_ref()?;
        Some(OrganizationProof {
            root: s.workspace_path.clone(), token: s.root_token.clone(),
            file: s.file_name.clone(), index: s.file_index,
            revision: self.draft_revision, document: s.document.clone(),
        })
    }

    fn record_prompt_proof(&self, op: &str, value: &str, ui_dirty: bool) -> Option<RecordPromptProof> {
        if !matches!(op, "record-create" | "record-save" | "record-delete") || !self.session_valid {
            return None;
        }
        let s = self.snapshot.as_ref()?;
        if !valid_snapshot(s) || !database_file(s) || s.root_index < 0 || s.file_index < 0
            || !absolute_path(&s.workspace_path, false) || s.workspace_path.chars().any(char::is_control)
            || !organization_path(&s.file_name, false, false)
        {
            return None;
        }
        let id = selected_record_id(s);
        if (s.record_index >= 0 && id.is_none()) || (op != "record-create" && id.is_none())
            || (op == "record-delete" && (!value.is_empty() || self.record_draft_active || ui_dirty || self.dirty()))
            || (op != "record-delete" && (!self.record_draft_active || value != self.current_draft()))
        {
            return None;
        }
        Some(RecordPromptProof {
            root: s.workspace_path.clone(), token: s.root_token.clone(), file: s.file_name.clone(),
            file_index: s.file_index, record_index: s.record_index, record_id: id,
            revision: self.draft_revision, document: s.document.clone(), draft: self.current_draft().to_owned(),
            draft_active: self.record_draft_active, ui_dirty,
        })
    }
    fn text_editable(&self) -> bool {
        self.snapshot.as_ref().is_some_and(|s| document_kind(s) == 1)
    }

    fn editable(&self) -> bool {
        self.text_editable() || self.snapshot.as_ref().is_some_and(database_file)
    }

    fn record_editing(&self) -> bool {
        self.snapshot.as_ref().is_some_and(database_file)
    }

    // A path can be reused after a directory is replaced. Remember only the
    // identities actually observed in this session, never in a UI model.
    fn root_accepted(&self, next: &Snapshot) -> bool {
        next.root_index < 0 || self.known_roots.get(&next.workspace_path)
            .map_or(self.known_roots.len() < 256, |token| token == &next.root_token)
    }

    fn remember_root(&mut self, next: &Snapshot) {
        if next.root_index >= 0 {
            self.known_roots.insert(next.workspace_path.clone(), next.root_token.clone());
        }
    }

    // The UI owns the new-record distinction. Do not infer it from text equality.
    fn update_draft(&mut self, value: &str, explicit_record_dirty: bool) -> bool {
        let Some(revision) = self.draft_revision.checked_add(1) else { return false };
        self.draft_revision = revision;
        self.draft = value.to_owned();
        if self.record_editing() {
            self.record_draft_active = self.record_draft_active || explicit_record_dirty || self.dirty();
        }
        true
    }

    fn pending_draft_matches(&self, pending: &Pending, ui_record_dirty: bool) -> bool {
        self.current_draft() == pending.draft && self.draft_revision == pending.draft_revision
            && !(self.record_editing() && ui_record_dirty && !self.record_draft_active)
    }

    fn can_save(&self) -> bool {
        self.session_valid && !self.recovery_active && self.dirty()
            && if self.record_editing() {
                self.snapshot.as_ref().is_some_and(|s| s.record_index >= 0)
                    && self.draft.len() <= 1024 * 1024
            } else {
                self.text_editable() && self.current_draft().len() <= MAX_DOCUMENT
            }
    }

    fn proof(&self) -> Option<ReviewProof> {
        let s = self.snapshot.as_ref()?;
        (self.session_valid && self.recovery_active && s.file_index >= 0).then(|| ReviewProof {
            root: s.workspace_path.clone(), token: s.root_token.clone(),
            file: s.file_name.clone(), disk: s.document.clone(), draft: self.current_draft().to_owned(),
        })
    }

    fn dirty(&self) -> bool {
        self.snapshot.as_ref().is_some_and(|s| if self.pages.is_some() {
            self.current_draft() != s.document
        } else { !same_editor_text(&s.file_name, self.current_draft(), &s.document) })
    }

    /// Refresh localized workspace and studio presentation after a language change.
    pub fn refresh_language(&mut self, ui: &DeskWindow) {
        if self.zip_prompt().is_some() && ui.global::<Desk>().get_confirming() {
            if let Some(review) = self.zip_review.as_ref() { zip_review_prompt(ui, review); }
        }
        self.publish_language(ui);
        self.studio.language_changed(ui);
    }

    fn publish_language(&self, ui: &DeskWindow) {
        ui.global::<Desk>().set_step_history_incomplete(history_incomplete(self.snapshot.as_ref(), self.session_valid));
        self.publish_draft_steps(ui);
        if let Some(plan) = self.transfer.plan.as_ref() {
            let desk = ui.global::<Desk>();
            desk.set_transfer_review(plan.review(desk.get_lang()).into());
        }
        if let Some(snapshot) = self.snapshot.as_ref() {
            let desk = ui.global::<Desk>();
            let lang = desk.get_lang();
            let labels = step_changes::labels(lang, &snapshot.steps, snapshot.step_changes.as_ref());
            desk.set_steps(string_model(&labels));
        }
    }

    fn publish(&mut self, ui: &DeskWindow) {
        self.draft = self.current_draft().to_owned();
        self.publish_page(ui, true);
        let Some(s) = self.snapshot.as_ref() else { return };
        let desk = ui.global::<Desk>();
        desk.set_roots(string_model(&s.roots));
        desk.set_root_index(s.root_index);
        desk.set_files(string_model(&s.files));
        desk.set_folders(string_model(&s.folders));
        desk.set_file_index(s.file_index);
        desk.set_file_name(s.file_name.as_str().into());
        desk.set_file_kind(document_kind(s));
        desk.set_document(self.draft.as_str().into());
        self.publish_language(ui);
        desk.set_records(string_model(&s.records));
        desk.set_record_index(s.record_index);
        desk.set_record_page(s.record_page);
        desk.set_more_records(s.more_records);
        desk.set_workspace_path(s.workspace_path.as_str().into());
        desk.set_dirty(self.dirty() || self.recovery_active || self.studio.has_draft());
        desk.set_record_dirty(self.record_editing() && (self.record_draft_active || desk.get_record_dirty()));
        desk.set_recovery_active(self.recovery_active);
        desk.set_recovery_document(if self.recovery_active { s.document.as_str().into() } else { "".into() });
        desk.set_can_save(self.can_save());
    }

    fn failed(&self, ui: &DeskWindow) {
        if self.record_editing() && (self.record_draft_active || self.dirty()) {
            set_status(ui, true, |lang| tr(lang,
                "The database draft is retained. Copy it elsewhere before discarding it, then reopen the database manually.",
                "The database draft is retained. Copy it elsewhere before discarding it, then reopen the database manually.",
                "資料庫草稿已保留。請先複製到其他位置，再捨棄草稿並手動重新開啟資料庫。",
                "資料庫草稿已保留。請先複製到其他位置，再捨棄草稿並手動重新開啟資料庫。",
                "数据库草稿已保留。请先复制到其他位置，再放弃草稿并手动重新打开数据库。"));
        } else {
            let retained = self.dirty();
            set_status(ui, true, |lang| workspace_failed(lang, retained));
        }
    }

    // OpenAI-Codex_WorkspaceNamesAP: A submitted save may have written before its reply failed.
    fn save_outcome_unverified(ui: &DeskWindow) {
        set_status(ui, true, |lang| tr(lang,
            "The save outcome could not be verified. Your draft is retained. Check the file before reopening the workspace.",
            "The save outcome could not be verified. Your draft is retained. Check the file before reopening the workspace.",
            "無法核實儲存結果。草稿已保留，重新開啟工作區前請先核對檔案。",
            "無法核實儲存結果。草稿已保留，重新開啟工作區前請先核對檔案。",
            "无法核实保存结果。草稿已保留，重新打开工作区前请先核对文件。"));
    }
    fn invalidate(&mut self, ui: &DeskWindow) {
        self.record_prompt_proof = None;
        self.session_valid = false;
        ui.global::<Desk>().set_step_history_incomplete(false);
        self.draft_ledger.clear();
        self.publish_draft_steps(ui);
        self.organization_proof = None;
        self.prompt = None;
        self.review_proof = None;
        self.recovery_active = false;
        let desk = ui.global::<Desk>();
        if self.record_editing() && desk.get_record_dirty() {
            self.record_draft_active = true;
        }
        desk.set_can_save(false);
        desk.set_dirty(self.dirty() || self.studio.has_draft());
        desk.set_record_dirty(self.record_editing() && self.record_draft_active);
        desk.set_recovery_active(false);
        desk.set_recovery_document("".into());
        desk.set_confirming(false);
    }

    fn clear_transfer(&mut self, ui: &DeskWindow) {
        self.transfer.invalidate();
        let desk = ui.global::<Desk>();
        if !desk.get_transfer_review().is_empty() { desk.set_transfer_review("".into()); }
        if self.prompt.as_ref().is_some_and(|(op, _)| op == "transfer-apply") {
            self.prompt = None;
            desk.set_confirming(false);
        }
    }

    /// OpenAI-Codex_SourceCode03
    /// Append a window drop only to the currently authorized video draft.
    pub fn append_video_drop(&mut self, ui: &DeskWindow, path: &Path) -> bool {
        let desk = ui.global::<Desk>();
        if desk.get_page() != 5 || desk.get_confirming() || self.pending.is_some()
            || self.prompt.is_some() || self.worker.busy() || self.dirty()
            || self.record_draft_active || self.recovery_active || desk.get_record_dirty() {
            return false;
        }
        let scope = self.snapshot.as_ref().filter(|s| self.session_valid && s.root_index >= 0
            && s.root_index == desk.get_root_index()
            && s.workspace_path == desk.get_workspace_path().as_str())
            .map(|s| (s.workspace_path.as_str(), s.root_token.as_str()));
        self.studio.append_video_drop(ui, scope, path)
    }

    /// The shell may attach only this exact second confirmation.
    pub fn zip_prompt(&self) -> Option<&str> {
        let review = self.zip_review.as_ref()?;
        (self.zip_path.as_deref() == Some(review.path.as_str())
            && prompt_matches(self.prompt.as_ref(), "load", &review.path))
            .then_some(review.path.as_str())
    }

    /// Cancel an unsubmitted ZIP prompt without touching other confirmations.
    pub fn cancel_zip_prompt(&mut self, path: &str) {
        // The shell may retain the quoted input while the workspace owns the unquoted path.
        let path = if self.zip_path.as_deref() == Some(path)
            || prompt_matches(self.prompt.as_ref(), "load", path)
        {
            path
        } else {
            workspace_input_path("load", path).unwrap_or(path)
        };
        if prompt_matches(self.prompt.as_ref(), "load", path) {
            self.prompt = None;
        }
        if self.zip_path.as_deref() == Some(path) {
            self.zip_path = None;
            self.zip_review = None;
        }
    }

    fn clear_zip_review(&mut self, ui: &DeskWindow) {
        if let Some((op, path)) = self.prompt.as_ref() {
            if op == "load" {
                let path = path.clone();
                self.cancel_zip_prompt(&path);
                ui.global::<Desk>().set_confirming(false);
            }
        }
        self.zip_path = None;
        self.zip_review = None;
    }

    /// Shell calls this before leaving a page. An already submitted copy still
    /// belongs to the worker and must be polled through its final reply.
    pub fn page_changed(&mut self, ui: &DeskWindow) {
        if self.record_prompt_proof.take().is_some() {
            self.prompt = None;
            ui.global::<Desk>().set_confirming(false);
        }
        self.clear_zip_review(ui);
        self.studio.stop(ui, &mut self.worker);
        self.sync_studio_state(ui);
        if self.prompt.as_ref().is_some_and(|(op, _)| organization_op(op)) {
            self.prompt = None;
            self.organization_proof = None;
            ui.global::<Desk>().set_confirming(false);
        }
        self.clear_transfer(ui);
    }

    /// OpenAI-Codex_SourceCode03
    /// Invalidate Studio reviews without stopping other workspace activity.
    pub fn focus_lost(&mut self, ui: &DeskWindow) {
        if self.record_prompt_proof.take().is_some() {
            self.prompt = None;
            ui.global::<Desk>().set_confirming(false);
        }
        self.clear_zip_review(ui);
        self.studio.focus_lost(ui, &mut self.worker);
        self.sync_studio_state(ui);
    }

    /// Cancel only a local, unsubmitted transfer confirmation.
    pub fn cancel_transfer_prompt(&mut self, ui: &DeskWindow) {
        if !self.write_pending()
            && self.prompt.as_ref().is_some_and(|(op, _)| op == "transfer-apply")
        {
            self.clear_transfer(ui);
        }
    }

    /// True only after a storage-changing request has been submitted.
    pub fn write_pending(&self) -> bool {
        self.studio.write_pending() || self.pending.as_ref().is_some_and(|p| storage_write(&p.op))
    }

    /// Shell must defer final shutdown while a submitted copy is in flight.
    pub fn transfer_committing(&self) -> bool {
        self.pending.as_ref().is_some_and(|p| p.op == "transfer-apply")
    }

    fn transfer_ready(&self, ui: &DeskWindow) -> bool {
        let desk = ui.global::<Desk>();
        desk.get_page() == 5 && self.session_valid && !self.recovery_active
            && !self.dirty() && !self.record_draft_active && !desk.get_record_dirty()
            && self.snapshot.as_ref().is_some_and(|s| s.root_index >= 0)
    }

    fn submit_transfer(&mut self, ui: &DeskWindow, op: &str, value: &str,
        remote: &str, params: Value) -> bool
    {
        match self.worker.submit(remote, params) {
            Ok(_) => {
                self.pending = Some(Pending {
                    op: op.into(), value: value.into(), draft: self.current_draft().to_owned(),
                    draft_revision: self.draft_revision, recover_file: None,
                });
                true
            }
            Err(_) => { refused(ui); false }
        }
    }

    fn transfer_action(&mut self, ui: &DeskWindow, op: &str, value: &str, confirmed: bool) {
        let desk = ui.global::<Desk>();
        match op {
            "transfer-item" => self.clear_transfer(ui),
            "import-plan" | "export-plan" => {
                self.clear_transfer(ui);
                if confirmed || self.busy() || !self.transfer_ready(ui) {
                    refused(ui); return;
                }
                let kind = if op == "import-plan" { transfer::Kind::Import } else { transfer::Kind::Export };
                let item = desk.get_transfer_item().to_string();
                let request = self.snapshot.as_ref().and_then(|s| transfer::Request::new(
                    kind, value, s, self.draft_revision, self.transfer.epoch, &item));
                let Some(request) = request else { refused(ui); return };
                let params = request.params();
                let remote = if kind == transfer::Kind::Import { "workspace_import_plan" } else { "workspace_export_plan" };
                if self.submit_transfer(ui, op, value, remote, params) {
                    self.transfer.request = Some(request);
                }
            }
            "transfer-apply" => {
                let item = desk.get_transfer_item().to_string();
                let current = self.transfer.plan.as_ref().is_some_and(|p|
                    self.snapshot.as_ref().is_some_and(|s| p.proof.current(s, self.draft_revision, self.transfer.epoch, &item)));
                if !value.is_empty() || self.busy() || !self.transfer_ready(ui) || !current {
                    self.clear_transfer(ui); refused(ui); return;
                }
                if !confirmed {
                    let plan = self.transfer.plan.as_ref().unwrap();
                    self.prompt = Some((op.into(), value.into()));
                    let lang = desk.get_lang();
                    desk.set_prompt(tr(lang, "Confirm local copy", "Confirm local copy", "確認本機複製", "確認本機複製", "确认本地复制"));
                    desk.set_prompt_detail(plan.review(lang).into());
                    desk.set_confirm_label(tr(lang, "Confirm", "Confirm", "確認", "確認", "确认"));
                    desk.set_confirming(true);
                    return;
                }
                if !prompt_matches(self.prompt.as_ref(), op, value) {
                    self.clear_transfer(ui); refused(ui); return;
                }
                self.prompt = None;
                desk.set_confirming(false);
                let Some(plan) = self.transfer.plan.take() else { refused(ui); return };
                let ticket = plan.ticket.clone();
                let kind = plan.kind;
                let proof = plan.proof;
                self.clear_transfer(ui);
                if self.submit_transfer(ui, op, &ticket, "workspace_transfer_apply",
                    json!({"value": ticket.clone(), "confirmed": true}))
                {
                    self.transfer.active = Some((proof, Some(kind)));
                }
            }
            "transfer-cancel" => {
                if confirmed || !value.is_empty() { self.clear_transfer(ui); refused(ui); return; }
                let plan = self.transfer.plan.take();
                self.clear_transfer(ui);
                let Some(plan) = plan else { return };
                if self.busy() { refused(ui); return; }
                let ticket = plan.ticket;
                let proof = plan.proof;
                if self.submit_transfer(ui, op, &ticket, "workspace_transfer_cancel",
                    json!({"value": ticket.clone(), "confirmed": false}))
                {
                    self.transfer.active = Some((proof, None));
                }
            }
            _ => {}
        }
    }

    fn transfer_failed(&mut self, ui: &DeskWindow, committed: bool) {
        self.clear_transfer(ui);
        if committed {
            // A missing or malformed reply cannot prove whether the copy completed.
            self.session_valid = false;
            ui.global::<Desk>().set_step_history_incomplete(false);
            self.review_proof = None;
            self.recovery_active = false;
            let desk = ui.global::<Desk>();
            desk.set_can_save(false);
            desk.set_dirty(self.dirty());
            if desk.get_page() == 5 {
                set_status(ui, true, |lang| tr(lang,
                    "Copy outcome is unknown. Reopen the workspace and inspect the destination before trying again.",
                    "Copy outcome is unknown. Reopen the workspace and inspect the destination before trying again.",
                    "複製結果不明。重試前請重新開啟工作區並檢查目的地。",
                    "複製結果不明。重試前請重新開啟工作區並檢查目的地。",
                    "复制结果不明。重试前请重新打开工作区并检查目标位置。"));
            }
        } else if ui.global::<Desk>().get_page() == 5 {
            refused(ui);
        }
    }

    fn sync_studio_state(&mut self, ui: &DeskWindow) {
        if self.studio.take_lost_session() { self.invalidate(ui); }
        ui.global::<Desk>().set_dirty(self.dirty() || self.recovery_active || self.studio.has_draft());
    }

    /// Handle a workspace action. The caller repeats the exact action after confirmation.
    pub fn handle(&mut self, ui: &DeskWindow, op: &str, value: &str, confirmed: bool) -> bool {
        // OpenAI-Codex_WorkspacePathAR: Invalidate old proofs even for invalid path input.
        let path = workspace_path_op(op).then(|| workspace_input_path(op, value)).flatten();
        let invalid_path = workspace_path_op(op) && path.is_none();
        let value = path.unwrap_or(value);
        // A different action cannot reuse a record confirmation.
        if self.record_prompt_proof.is_some()
            && !(!invalid_path && confirmed && prompt_matches(self.prompt.as_ref(), op, value))
        {
            self.record_prompt_proof = None;
            self.prompt = None;
            ui.global::<Desk>().set_confirming(false);
        }
        if (op != "load" || invalid_path) && self.zip_path.is_some() { self.clear_zip_review(ui); }
        if op == "load" && !confirmed && self.zip_path.is_some() {
            refused(ui);
            return true;
        }
        if op == "load" && ui.global::<Desk>().get_page() != 5 {
            self.clear_zip_review(ui);
            refused(ui);
            return true;
        }
        if studio::Studio::accepts(op) {
            if self.pending.is_some() || (self.worker.busy() && !self.studio.busy())
                || self.dirty() || self.record_draft_active || self.recovery_active
                || ui.global::<Desk>().get_record_dirty() || self.prompt.is_some()
            {
                refused(ui);
                return true;
            }
            let scope = self.snapshot.as_ref().filter(|s|
                self.session_valid && s.root_index >= 0
            ).map(|s| (s.workspace_path.as_str(), s.root_token.as_str()));
            self.studio.handle(ui, &mut self.worker, scope, op, value, confirmed);
            self.sync_studio_state(ui);
            return true;
        }
        // The shell uses the same explicit discard confirmation on exit or
        // page navigation. Never discard while a submitted write is pending.
        if op == "discard" && confirmed && value.is_empty() && self.studio.has_draft() {
            if !self.studio.discard_local(ui) { return true; }
            self.sync_studio_state(ui);
        } else if self.studio.blocks_file_change() && (operation(op) || matches!(op, "edit" | "edit-page" | "editor-previous" | "editor-next" | "discard"
            | "transfer-item" | "import-plan" | "export-plan" | "transfer-apply" | "transfer-cancel"))
        {
            refused(ui);
            return true;
        }
        if matches!(op, "edit-page" | "editor-previous" | "editor-next") {
            self.page_action(ui, op, value);
            return true;
        }
        if matches!(op, "transfer-item" | "import-plan" | "export-plan" | "transfer-apply" | "transfer-cancel") {
            self.transfer_action(ui, op, value, confirmed);
            return true;
        }
        if operation(op) || matches!(op, "edit" | "discard") { self.clear_transfer(ui); }
        if !operation(op) && !matches!(op, "edit" | "discard") {
            return false;
        }
        if !organization_op(op) {
            self.organization_proof = None;
        }
        if op == "edit" {
            if self.prompt.take().is_some() {
                ui.global::<Desk>().set_confirming(false);
            }
            self.review_proof = None;
            if !self.text_editable() && self.editable() && draft_target_allowed(self.snapshot.as_ref(), ui.global::<Desk>().get_record_dirty()) {
                let previously_oversized = self.draft.len() > MAX_DOCUMENT;
                let desk = ui.global::<Desk>();
                if !self.update_draft(value, desk.get_record_dirty()) {
                    self.invalidate(ui);
                    refused(ui);
                    return true;
                }
                desk.set_document(self.draft.as_str().into());
                desk.set_dirty(self.dirty() || self.recovery_active || self.studio.has_draft());
                desk.set_record_dirty(self.record_editing() && self.record_draft_active);
                desk.set_can_save(self.can_save());
                if self.draft.len() > MAX_DOCUMENT {
                    set_status(ui, true, |lang| tr(lang,
                        "The draft exceeds the 4 MiB document limit. Your draft is retained.",
                        "The draft exceeds the 4 MiB document limit. Your draft is retained.",
                        "草稿超出 4 MiB 文件上限。草稿已保留。", "草稿超出 4 MiB 文件上限。草稿已保留。",
                        "草稿超出 4 MiB 文档上限。草稿已保留。"));
                } else if previously_oversized {
                    set_status(ui, false, |lang| tr(lang,
                        "The draft is within the document limit.", "The draft is within the document limit.",
                        "草稿已符合文件大小上限。", "草稿已符合文件大小上限。", "草稿已符合文档大小上限。"));
                }
            } else {
                refused(ui);
            }
            return true;
        }
        if op == "review-recovery" {
            if self.busy() || !value.is_empty() || self.proof().is_none() {
                refused(ui);
                return true;
            }
            if !confirmed {
                self.review_proof = self.proof();
                self.prompt = Some((op.to_owned(), value.to_owned()));
                let desk = ui.global::<Desk>();
                let lang = desk.get_lang();
                desk.set_prompt(tr(lang, "Keep the reviewed draft?", "Keep the reviewed draft?",
                    "要保留已核對的草稿嗎？", "要保留已核對的草稿嗎？", "要保留已核对的草稿吗？"));
                desk.set_prompt_detail(tr(lang,
                    "Check the current disk text again. This does not save the draft.",
                    "Check the current disk text again. This does not save the draft.",
                    "將再次核對目前磁碟原文。此操作不會儲存草稿。",
                    "將再次核對目前磁碟原文。此操作不會儲存草稿。",
                    "将再次核对当前磁盘原文。此操作不会保存草稿。"));
                desk.set_confirm_label(tr(lang, "Confirm", "Confirm", "確認", "確認", "确认"));
                desk.set_confirming(true);
                return true;
            }
            let proof = self.review_proof.take();
            if !prompt_matches(self.prompt.take().as_ref(), op, value) || proof != self.proof() {
                ui.global::<Desk>().set_confirming(false);
                refused(ui);
                return true;
            }
            ui.global::<Desk>().set_confirming(false);
            let Some(index) = self.snapshot.as_ref().map(|s| s.file_index) else {
                refused(ui);
                return true;
            };
            // This internal operation rereads the same JSON file without writing.
            match self.worker.submit("workspace_recheck_file", json!({"value": index.to_string(), "confirmed": false})) {
                Ok(_) => {
                    self.review_proof = proof;
                    self.pending = Some(Pending {
                        op: op.to_owned(), value: value.to_owned(), draft: self.current_draft().to_owned(),
                        draft_revision: self.draft_revision, recover_file: None,
                    });
                }
                Err(_) => {
                    self.invalidate(ui);
                    self.failed(ui);
                }
            }
            return true;
        }
        if op == "record-discard" {
            let record_dirty = self.record_draft_active || ui.global::<Desk>().get_record_dirty();
            if !record_discard_ready(self.busy(), record_dirty, value) {
                self.prompt = None;
                refused(ui);
            } else if confirmed {
                if !prompt_matches(self.prompt.take().as_ref(), op, value) {
                    refused(ui);
                    return true;
                }
                ui.global::<Desk>().set_confirming(false);
                if let Some(s) = self.snapshot.as_ref() {
                    self.draft = s.document.clone();
                }
                self.reset_pages();
                self.recovery_active = false;
                self.review_proof = None;
                self.record_draft_active = false;
                reset_record_draft(ui);
                self.publish(ui);
            } else {
                self.prompt = Some((op.to_owned(), value.to_owned()));
                prompt_for(ui, op, value, false);
            }
            return true;
        }
        if op == "discard" {
            let record_dirty = self.record_draft_active || ui.global::<Desk>().get_record_dirty();
            if !value.is_empty() || self.busy() {
                refused(ui);
            } else if !confirmed && (self.dirty() || record_dirty) {
                self.prompt = Some((op.to_owned(), value.to_owned()));
                prompt_for(ui, op, value, true);
                append_text_prompt_location(ui, op, self.snapshot.as_ref().filter(|_| self.session_valid));
            } else if confirmed {
                self.prompt = None;
                self.review_proof = None;
                self.recovery_active = false;
                ui.global::<Desk>().set_confirming(false);
                if let Some(s) = self.snapshot.as_ref() {
                    self.draft = s.document.clone();
                }
                self.reset_pages();
                self.record_draft_active = false;
                if record_dirty {
                    reset_record_draft(ui);
                }
                self.publish(ui);
            }
            return true;
        }
        if op == "reload-file" && (self.dirty() || self.record_draft_active || ui.global::<Desk>().get_record_dirty()) {
            set_status(ui, true, |lang| tr(lang,
                "Save or discard the current draft before reloading the file.",
                "Save or discard the current draft before reloading the file.",
                "重新載入檔案前，請先儲存或捨棄目前的草稿。",
                "重新載入檔案前，請先儲存或捨棄目前的草稿。",
                "重新加载文件前，请先保存或放弃当前草稿。"));
            return true;
        }
        // A record buffer belongs to the current database and selection. Do not
        // publish a different workspace snapshot over an unconfirmed draft.
        if !self.session_valid && self.record_editing() && (self.record_draft_active || self.dirty()) {
            self.failed(ui);
            return true;
        }
        if self.recovery_active {
            // Only an explicit review or discard may release a recovered draft.
            refused(ui);
            return true;
        }
        if (self.record_draft_active || ui.global::<Desk>().get_record_dirty()) && !record_action_with_draft(op) {
            record_draft_blocked(ui);
            return true;
        }
        // The UI may still hold the last published full document while a page is edited.
        // Never accept a page as a full document. Save only the authoritative draft.
        if op == "save" && !self.accepts_full_save(value) {
            self.prompt = None;
            refused(ui);
            return true;
        }
        let full_save = (op == "save").then(|| self.current_draft().to_owned());
        let value = full_save.as_deref().unwrap_or(value);
        if self.busy() || invalid_path || !valid_value(op, value) || !self.selected(op, value)
            || (record_action_with_draft(op) && value.len() > 1024 * 1024)
            || (op == "export" && (self.trained.is_none() || self.trained_origin.as_ref()
                .is_some_and(|origin| self.trained.as_ref() != Some(&origin.rows)
                    || !absolute_path(&origin.path, true) || !valid_digest(&origin.sha256))))
            || (!self.session_valid && !matches!(op, "root-open" | "root-create" | "load" | "export"))
        {
            self.prompt = None;
            if invalid_path {
                ui.global::<Desk>().set_confirming(false);
                if !self.busy() && (self.session_valid || matches!(op, "root-open" | "root-create" | "load" | "export")) {
                    workspace_path_refused(ui, matches!(op, "load" | "export"));
                } else { refused(ui); }
            } else { refused(ui); }
            return true;
        }
        let must_confirm = needs_confirmation(op, self.dirty() && !matches!(op, "load" | "export"));
        if confirmed {
            if organization_op(op) {
                let proof = self.organization_proof.take();
                if proof.is_none() || proof != self.organization_proof(op, value) {
                    self.prompt = None;
                    ui.global::<Desk>().set_confirming(false);
                    refused(ui);
                    return true;
                }
            }
            if matches!(op, "record-create" | "record-save" | "record-delete") {
                let proof = self.record_prompt_proof.take();
                let current = self.record_prompt_proof(op, value, ui.global::<Desk>().get_record_dirty());
                if proof.is_none() || proof != current {
                    self.prompt = None;
                    ui.global::<Desk>().set_confirming(false);
                    refused(ui);
                    return true;
                }
            }
            if !prompt_matches(self.prompt.as_ref(), op, value) {
                refused(ui);
                return true;
            }
            self.prompt = None;
            ui.global::<Desk>().set_confirming(false);
        } else if must_confirm {
            if matches!(op, "record-create" | "record-save" | "record-delete") {
                self.record_prompt_proof = self.record_prompt_proof(op, value, ui.global::<Desk>().get_record_dirty());
                if self.record_prompt_proof.is_none() {
                    self.prompt = None;
                    refused(ui);
                    return true;
                }
            }
            self.prompt = Some((op.to_owned(), value.to_owned()));
            prompt_for(ui, op, value, self.dirty());
            append_text_prompt_location(ui, op, self.snapshot.as_ref().filter(|_| self.session_valid));
            if matches!(op, "record-create" | "record-save" | "record-delete") {
                if let (Some(s), Some(proof)) = (self.snapshot.as_ref(), self.record_prompt_proof.as_ref()) {
                    let desk = ui.global::<Desk>();
                    if let Some(location) = record_prompt_location(desk.get_lang(), s, proof.record_id, op == "record-create") {
                        desk.set_prompt_detail(format!("{}\n{location}", desk.get_prompt_detail()).into());
                    }
                }
            }
            if organization_op(op) {
                self.organization_proof = self.organization_proof(op, value);
                let desk = ui.global::<Desk>();
                if let Some(s) = self.snapshot.as_ref() {
                    if let Some(target) = organization_target(s, op, value) {
                        let detail = desk.get_prompt_detail();
                        let source = if op == "new-folder" { "." } else { &s.file_name };
                        desk.set_prompt_detail(format!("{detail}\n{}\n{source} → {target}", s.workspace_path).into());
                    }
                }
            }
            let target = if op == "restore" {
                self.snapshot.as_ref().and_then(|s| s.restore_target.as_deref())
            } else if matches!(op, "root-create" | "new-json" | "new-db") {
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
                desk.set_prompt_detail(format!("{}\n{value}", desk.get_prompt_detail()).into());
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

        // The first confirmation permits a read. Only a matching second confirmation
        // permits adoption, using the digest returned by that read.
        let zip_digest = if op == "load" {
            if let Some(review) = self.zip_review.as_ref() {
                if self.zip_path.as_deref() != Some(value) || review.path != value {
                    self.clear_zip_review(ui);
                    refused(ui);
                    return true;
                }
                if review.preview.base_rows == 0 {
                    self.clear_zip_review(ui);
                    return true;
                }
                Some(review.preview.sha256.clone())
            } else if self.zip_path.is_some() {
                self.clear_zip_review(ui);
                refused(ui);
                return true;
            } else { None }
        } else { None };
        let (remote_op, params) = match op {
            "load" => ("load_zip".to_owned(), if let Some(sha) = zip_digest.as_ref() {
                json!({ "path": value, "expected_sha256": sha })
            } else { json!({ "path": value, "preview": true }) }),
            "export" => ("export_zip".to_owned(), self.export_params(value)),
            "record-create" | "record-save" | "record-delete" => {
                let Some(params) = self.snapshot.as_ref()
                    .and_then(|s| checked_record_params(s, op, value)).filter(|_| confirmed)
                else {
                    refused(ui);
                    return true;
                };
                (format!("workspace_checked_{}", op.replace('-', "_")), params)
            }
            _ => (format!("workspace_{}", op.replace('-', "_")),
                json!({ "value": value, "confirmed": confirmed })),
        };
        if op == "save" && self.pages.is_some() {
            self.draft = value.to_owned();
            ui.global::<Desk>().set_document(self.draft.as_str().into());
        }
        match self.worker.submit(&remote_op, params) {
            Ok(_) => {
                if op == "load" { self.zip_path = Some(value.to_owned()); }
                let recover_file = if op == "root-open" && !self.session_valid && self.text_editable()
                    && self.dirty() && self.snapshot.as_ref().is_some_and(|s| s.workspace_path == value)
                {
                    self.snapshot.as_ref().map(|s| s.file_name.clone())
                } else { None };
                self.pending = Some(Pending {
                    op: if op == "load" {
                        (if zip_digest.is_some() { "zip-adopt" } else { "zip-preview" }).to_owned()
                    } else { op.to_owned() },
                    value: value.to_owned(), draft: self.current_draft().to_owned(),
                    draft_revision: self.draft_revision, recover_file,
                });
            }
            Err("request_too_large") => {
                if op == "load" {
                    self.clear_zip_review(ui);
                    zip_gate_failed(ui);
                    return true;
                }
                set_status(ui, true, |lang| tr(lang,
                    "The draft exceeds the transfer limit. Your draft is retained.",
                    "The draft exceeds the transfer limit. Your draft is retained.",
                    "草稿超出傳輸上限。草稿已保留。", "草稿超出傳輸上限。草稿已保留。",
                    "草稿超出传输上限。草稿已保留。"));
            }
            Err(_) if op == "load" => {
                self.clear_zip_review(ui);
                zip_gate_failed(ui);
            }
            Err(_) => refused(ui),
        }
        true
    }

    /// Poll without performing pipe IO on the UI thread.
    pub fn tick(&mut self, ui: &DeskWindow) {
        let studio_scope = self.snapshot.as_ref().filter(|s| self.session_valid && s.root_index >= 0)
            .map(|s| (s.workspace_path.as_str(), s.root_token.as_str()));
        if self.studio.tick(ui, &mut self.worker, studio_scope) {
            self.sync_studio_state(ui);
            return;
        }
        let zip = self.pending.as_ref().is_some_and(|p| p.op == "export");
        let reply = self.worker.poll();
        let Some(reply) = reply else { return };
        let Some(pending) = self.pending.take() else {
            self.worker.cancel();
            self.invalidate(ui);
            self.failed(ui);
            return;
        };
        // Ignore late replies after focus, page or prompt ownership changed.
        if matches!(pending.op.as_str(), "zip-preview" | "zip-adopt") {
            let desk = ui.global::<Desk>();
            let current = self.zip_path.as_deref() == Some(pending.value.as_str())
                && desk.get_page() == 5 && !desk.get_confirming() && self.prompt.is_none();
            if !current {
                self.clear_zip_review(ui);
                return;
            }
            if pending.op == "zip-preview" {
                let preview = reply.result.ok().as_ref().and_then(decode_preview);
                if let Some(preview) = preview {
                    let review = ZipReview { path: pending.value.clone(), preview };
                    self.prompt = Some(("load".to_owned(), pending.value));
                    zip_review_prompt(ui, &review);
                    self.zip_review = Some(review);
                } else {
                    self.clear_zip_review(ui);
                    zip_gate_failed(ui);
                }
                return;
            }
            let loaded = reply.result.ok().as_ref().and_then(decode_zip);
            let verified = loaded.as_ref().is_some_and(|loaded|
                self.zip_review.as_ref().is_some_and(|r| r.path == pending.value
                    && matches_preview(&r.preview, loaded)));
            self.clear_zip_review(ui);
            if let Some(loaded) = loaded.filter(|_| verified) {
                self.loaded_origin = Some(ZipOrigin {
                    path: pending.value, sha256: loaded.sha256.clone(), rows: loaded.rows.clone(),
                });
                self.loaded = Some(loaded.rows);
                set_status(ui, false, |lang| zip_status(lang, true, loaded.extra, loaded.version, loaded.bytes, &loaded.sha256));
            } else {
                zip_gate_failed(ui);
            }
            return;
        }
        if matches!(pending.op.as_str(), "import-plan" | "export-plan") {
            let request = self.transfer.request.take();
            let current = request.as_ref().is_some_and(|r| self.snapshot.as_ref().is_some_and(|s|
                r.current(s, self.draft_revision, self.transfer.epoch, &ui.global::<Desk>().get_transfer_item())))
                && self.transfer_ready(ui) && self.pending_draft_matches(&pending, ui.global::<Desk>().get_record_dirty());
            if !current { return; }
            let plan = request.and_then(|r| reply.result.ok().and_then(|v| transfer::Plan::decode(r, v)));
            if let Some(plan) = plan {
                let desk = ui.global::<Desk>();
                desk.set_transfer_review(plan.review(desk.get_lang()).into());
                self.transfer.plan = Some(plan);
            } else {
                self.transfer_failed(ui, false);
            }
            return;
        }
        let transfer_result = if matches!(pending.op.as_str(), "transfer-apply" | "transfer-cancel") {
            let active = self.transfer.active.take();
            let committed = pending.op == "transfer-apply";
            if !active.as_ref().is_some_and(|(proof, _)| self.snapshot.as_ref().is_some_and(|s|
                proof.same_selection(s, self.draft_revision)))
                || !self.pending_draft_matches(&pending, ui.global::<Desk>().get_record_dirty())
                || reply.result.is_err()
            {
                self.transfer_failed(ui, committed);
                return;
            }
            active
        } else { None };
        let result = match reply.result {
            Ok(value) => value,
            Err(_) => {
                if zip {
                    self.zip_failed(ui);
                } else {
                    // A missing reply cannot prove whether a write completed.
                    self.worker.cancel();
                    self.invalidate(ui);
                    if pending.op == "save" { Self::save_outcome_unverified(ui); } else { self.failed(ui); }
                }
                return;
            }
        };
        if pending.op == "export" {
            let valid = result.as_object().is_some_and(|m| m.len() == 2)
                && result.get("bytes").and_then(Value::as_u64).is_some_and(|n| n > 0)
                && result.get("sha256").and_then(Value::as_str).is_some_and(valid_digest);
            if valid {
                set_status(ui, false, |lang| tr(lang, "Local ZIP exported.", "Local ZIP exported.",
                    "本機 ZIP 已匯出。", "本機 ZIP 已匯出。", "本地 ZIP 已导出。"));
            } else {
                self.worker.cancel();
                self.invalidate(ui);
                self.zip_failed(ui);
            }
            return;
        }
        let snapshot = serde_json::from_value::<Snapshot>(result).ok().filter(valid_snapshot);
        let Some(snapshot) = snapshot else {
            if transfer_result.is_some() { self.transfer_failed(ui, pending.op == "transfer-apply"); return; }
            self.worker.cancel();
            self.invalidate(ui);
            if pending.op == "save" { Self::save_outcome_unverified(ui); } else { self.failed(ui); }
            return;
        };
        if let Some((_, kind)) = transfer_result.as_ref() {
            let valid = self.snapshot.as_ref().is_some_and(|old| {
                let same_file = same_document(old, &snapshot, &old.file_name)
                    || (same_root(old, &snapshot) && old.file_index == -1 && snapshot.file_index == -1
                        && old.file_name.is_empty() && snapshot.file_name.is_empty());
                same_file && old.document == snapshot.document && match kind {
                    Some(kind) => {
                        let action = if *kind == transfer::Kind::Import { "import_items" } else { "export_items" };
                        snapshot.changed && ((snapshot.warning.is_none() && transfer::step_delta(&old.steps, &snapshot.steps, action))
                            || (snapshot.warning.as_deref() == Some("step_unavailable") && old.steps == snapshot.steps))
                    }
                    None => !snapshot.changed && snapshot.warning.is_none() && old.steps == snapshot.steps,
                }
            });
            if !valid { self.transfer_failed(ui, pending.op == "transfer-apply"); return; }
        }
        if pending.op == "reload-file" && !self.snapshot.as_ref().is_some_and(|old|
            same_document(old, &snapshot, &old.file_name)
                && snapshot.warning.is_none() && old.steps == snapshot.steps)
        {
            self.worker.cancel();
            self.invalidate(ui);
            self.failed(ui);
            return;
        }
        // A known path must retain its physical identity across selections.
        // Only explicit root selection can change the selected root.
        let expected_root = match pending.op.as_str() {
            "root-open" | "root-create" => snapshot.root_index >= 0,
            "root-switch" => self.snapshot.as_ref().is_some_and(|old|
                pending.value.parse::<usize>().ok().and_then(|i| old.roots.get(i))
                    == Some(&snapshot.workspace_path)),
            _ => self.snapshot.as_ref().is_some_and(|old| same_root(old, &snapshot)),
        };
        if !self.root_accepted(&snapshot) || !expected_root {
            if transfer_result.is_some() { self.transfer_failed(ui, pending.op == "transfer-apply"); return; }
            self.worker.cancel();
            self.invalidate(ui);
            if pending.op == "save" { Self::save_outcome_unverified(ui); } else { self.failed(ui); }
            return;
        }
        // A late editor change must survive a successful remote operation.
        if !self.pending_draft_matches(&pending, ui.global::<Desk>().get_record_dirty()) {
            self.worker.cancel();
            self.invalidate(ui);
            if pending.op == "save" { Self::save_outcome_unverified(ui); } else { self.failed(ui); }
            return;
        }
        if pending.op == "save" && matches!(snapshot.warning.as_deref(),
            Some("invalid_document" | "document_too_large"))
        {
            // These warnings precede any write. Never publish their snapshot over the draft.
            if !self.session_valid || !prewrite_save_rejected(
                self.snapshot.as_ref(), &snapshot, &pending.draft, self.current_draft())
            {
                self.worker.cancel();
                self.invalidate(ui);
                self.failed(ui);
            } else if snapshot.warning.as_deref() == Some("document_too_large") {
                set_status(ui, true, |lang| tr(lang,
                    "The UTF-8 document exceeds 4 MiB including its BOM and line endings. No write was attempted. Shorten the retained draft and save again.",
                    "The UTF-8 document exceeds 4 MiB including its BOM and line endings. No write was attempted. Shorten the retained draft and save again.",
                    "UTF-8 文件連同 BOM 和換行超出 4 MiB。未嘗試寫入。請縮短已保留的草稿後再儲存。",
                    "UTF-8 文件連同 BOM 和換行超出 4 MiB。未嘗試寫入。請縮短已保留的草稿後再儲存。",
                    "UTF-8 文件连同 BOM 和换行超出 4 MiB。未尝试写入。请缩短保留的草稿后再保存。"));
            } else {
                set_status(ui, true, |lang| tr(lang,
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
                self.failed(ui);
                return;
            }
            let index = index.unwrap().to_string();
            match self.worker.submit("workspace_file_open", json!({"value": index, "confirmed": false})) {
                Ok(_) => self.pending = Some(Pending {
                    op: "recover-file".into(), value: file.clone(), draft: pending.draft,
                    draft_revision: pending.draft_revision, recover_file: None,
                }),
                Err(_) => {
                    self.worker.cancel();
                    self.invalidate(ui);
                    self.failed(ui);
                }
            }
            return;
        }
        if pending.op == "recover-file" {
            let same_file = self.snapshot.as_ref()
                .is_some_and(|old| same_document(old, &snapshot, &pending.value));
            if !same_file || !snapshot.changed || snapshot.warning.is_some() {
                self.worker.cancel();
                self.invalidate(ui);
                self.failed(ui);
                return;
            }
            let disk_changed = self.snapshot.as_ref().is_some_and(|old| old.document != snapshot.document);
            self.remember_root(&snapshot);
            self.snapshot = Some(snapshot);
            self.draft = pending.draft;
            self.reset_pages();
            self.session_valid = true;
            self.recovery_active = disk_changed;
            self.publish(ui);
            set_status(ui, false, |lang| if disk_changed {
                tr(lang, "The disk text changed. Review it beside your retained draft before saving.",
                    "The disk text changed. Review it beside your retained draft before saving.",
                    "磁碟原文已變更。儲存前請與保留的草稿並列核對。",
                    "磁碟原文已變更。儲存前請與保留的草稿並列核對。",
                    "磁盘原文已更改。保存前请与保留的草稿并列核对。")
            } else {
                tr(lang, "Document reopened. Your draft is retained.",
                    "Document reopened. Your draft is retained.",
                    "文件已重新開啟，草稿已保留。", "文件已重新開啟，草稿已保留。",
                    "文档已重新打开，草稿已保留。")
            });
            return;
        }
        if pending.op == "review-recovery" {
            let proof = self.review_proof.take();
            let same_file = self.snapshot.as_ref().is_some_and(|old|
                same_document(old, &snapshot, &old.file_name));
            // A cached same-file response is not evidence of a fresh disk read.
            if !same_file || !snapshot.changed || snapshot.warning.is_some()
                || proof.is_none() || proof != self.proof()
            {
                self.worker.cancel();
                self.invalidate(ui);
                self.failed(ui);
                return;
            }
            let reviewed = proof.as_ref().is_some_and(|p| p.disk == snapshot.document);
            self.remember_root(&snapshot);
            self.snapshot = Some(snapshot);
            self.recovery_active = !reviewed;
            self.publish(ui);
            set_status(ui, !reviewed, |lang| if reviewed {
                tr(lang, "Draft retained. Review is complete; saving still requires confirmation.",
                    "Draft retained. Review is complete; saving still requires confirmation.",
                    "草稿已保留。核對已完成，儲存仍須確認。", "草稿已保留。核對已完成，儲存仍須確認。",
                    "草稿已保留。核对已完成，保存仍须确认。")
            } else {
                tr(lang, "The disk text changed again. Review it before saving.",
                    "The disk text changed again. Review it before saving.",
                    "磁碟原文再次變更。儲存前請重新核對。", "磁碟原文再次變更。儲存前請重新核對。",
                    "磁盘原文再次更改。保存前请重新核对。")
            });
            return;
        }
        if organization_op(&pending.op) {
            let valid = self.snapshot.as_ref().is_some_and(|old| {
                let Some(target) = organization_target(old, &pending.op, &pending.value) else { return false };
                same_root(old, &snapshot) && (!snapshot.changed ||
                    matches!(snapshot.warning.as_deref(), Some("scan_failed" | "open_failed" | "file_list_truncated"))
                    || if pending.op == "new-folder" {
                        snapshot.folders.iter().any(|f| f == &target)
                    } else {
                        snapshot.file_index >= 0 && snapshot.file_name == target
                    })
            });
            if !valid {
                self.worker.cancel();
                self.invalidate(ui);
                self.failed(ui);
                return;
            }
            if !snapshot.changed {
                set_status(ui, true, |lang| tr(lang,
                    "No organization change was made. Check the selected file and destination.",
                    "No organisation change was made. Check the selected file and destination.",
                    "未變更檔案配置。請核對所選檔案及目的地。", "未變更檔案配置。請核對所選檔案及目的地。",
                    "未更改文件组织。请核对所选文件及目标位置。"));
                return;
            }
        }
        let created_kind = match pending.op.as_str() { "new-json" => 1, "new-db" => 2, _ => 0 };
        if created_kind != 0
            && !created_form_matches(self.snapshot.as_ref(), &snapshot, &pending.op, &pending.value)
        {
            self.worker.cancel();
            self.invalidate(ui);
            self.failed(ui);
            return;
        }
        // Both changed and no-op replies must match the submitted draft.
        if pending.op == "save"
            && !save_reply_matches(self.snapshot.as_ref(), &snapshot, &pending.draft)
        {
            self.worker.cancel();
            self.invalidate(ui);
            Self::save_outcome_unverified(ui);
            return;
        }
        let record_change = if matches!(pending.op.as_str(), "record-create" | "record-save" | "record-delete") {
            match record_result(&pending.op, self.snapshot.as_ref(), &snapshot) {
                Some(true) => true,
                Some(false) => {
                    set_status(ui, true, |lang| tr(lang,
                        "No record change was reported. Your draft is retained.",
                        "No record change was reported. Your draft is retained.",
                        "未回報記錄變更。草稿已保留。", "未回報記錄變更。草稿已保留。",
                        "未报告记录更改。草稿已保留。"));
                    return;
                }
                None => {
                    self.worker.cancel();
                    self.invalidate(ui);
                    self.failed(ui);
                    return;
                }
            }
        } else { false };
        let changed = snapshot.changed;
        self.remember_root(&snapshot);
        self.draft = snapshot.document.clone();
        self.snapshot = Some(snapshot);
        self.reset_pages();
        self.session_valid = true;
        self.recovery_active = false;
        self.review_proof = None;
        if record_change {
            self.record_draft_active = false;
            reset_record_draft(ui);
        }
        self.publish(ui);
        if created_kind != 0 {
            let desk = ui.global::<Desk>();
            desk.set_created_form_kind(created_kind);
            desk.set_created_form_revision(desk.get_created_form_revision().wrapping_add(1));
        }
        if transfer_result.is_some() && ui.global::<Desk>().get_page() != 5 { return; }
        let warning = self.snapshot.as_ref().and_then(|s| s.warning.as_deref());
        set_status(ui, warning.is_some(), |lang| workspace_status(lang, changed, warning));
    }

    /// Cancel only in-flight work. An interrupted workspace cannot reuse its old indices.
    pub fn stop(&mut self, ui: &DeskWindow) {
        self.record_prompt_proof = None;
        self.studio.stop(ui, &mut self.worker);
        self.sync_studio_state(ui);
        self.clear_transfer(ui);
        // Submitted writes must drain their reply before shutdown.
        if self.write_pending() { return; }
        self.transfer.request = None;
        self.transfer.active = None;
        self.clear_zip_review(ui);
        let pending = self.pending.take();
        let had_pending = pending.is_some();
        if pending.as_ref().is_some_and(|p| matches!(p.op.as_str(), "zip-preview" | "zip-adopt")) {
            self.worker.cancel();
            return;
        }
        self.prompt = None;
        self.review_proof = None;
        let retained_draft = self.dirty() || self.record_draft_active
            || (self.record_editing() && ui.global::<Desk>().get_record_dirty());
        if self.recovery_active || retained_draft {
            self.worker.cancel();
            self.invalidate(ui);
        }
        self.loaded = None;
        self.loaded_origin = None;
        self.handoff_origin = None;
        ui.global::<Desk>().set_confirming(false);
        if let Some(pending) = pending {
            let zip = matches!(pending.op.as_str(), "load" | "export");
            self.worker.cancel();
            self.invalidate(ui);
            set_status(ui, true, |lang| if zip {
                tr(lang, "ZIP operation stopped. Check the destination before retrying an export.",
                    "ZIP operation stopped. Check the destination before retrying an export.",
                    "ZIP 操作已停止。重試匯出前請核對目的地。", "ZIP 操作已停止。重試匯出前請核對目的地。", "ZIP 操作已停止。重试导出前请核对目标位置。")
            } else {
                workspace_stopped(lang, retained_draft)
            });
        }
        if retained_draft && self.record_editing() {
            self.failed(ui);
        } else if retained_draft && !had_pending {
            set_status(ui, true, |lang| tr(lang,
                "Workspace stopped. Your draft is retained. Reopen the same folder to check the file.",
                "Workspace stopped. Your draft is retained. Reopen the same folder to check the file.",
                "工作區已停止，草稿已保留。請重新開啟同一資料夾以核對檔案。",
                "工作區已停止，草稿已保留。請重新開啟同一資料夾以核對檔案。",
                "工作区已停止，草稿已保留。请重新打开同一文件夹以核对文件。"));
        }
    }

    pub fn busy(&self) -> bool {
        self.pending.is_some() || self.worker.busy() || self.studio.busy()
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
        set_status(ui, true, |lang| tr(lang,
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
        "workspace_path": "/game", "root_token": "a".repeat(64), "changed": false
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

    fn paged_workspace(file: &str, document: &str) -> Workspace {
        let snapshot: Snapshot = serde_json::from_value(json!({
            "roots": ["/game"], "root_index": 0, "files": [file],
            "file_index": 0, "file_name": file, "document": document,
            "steps": [], "records": [], "record_index": -1, "record_page": 0,
            "more_records": false, "can_save": false, "dirty": false,
            "workspace_path": "/game", "root_token": "a".repeat(64), "changed": false
        })).unwrap();
        let mut workspace = Workspace::default();
        workspace.draft = document.to_owned();
        workspace.snapshot = Some(snapshot);
        workspace.session_valid = true;
        workspace.reset_pages();
        workspace
    }

    #[test]
    fn text_prompt_location_requires_the_current_selected_text_file() {
        let workspace = paged_workspace("data.jsonl", "{}");
        let snapshot = workspace.snapshot.as_ref().unwrap();
        for op in ["save", "reload-file", "discard"] {
            assert_eq!(text_prompt_location(snapshot, op), Some(("/game", "data.jsonl")));
        }
        for op in ["record-save", "record-discard", "rename-file", "export"] {
            assert_eq!(text_prompt_location(snapshot, op), None);
        }
        let mut invalid = snapshot.clone();
        invalid.file_index = -1;
        assert_eq!(text_prompt_location(&invalid, "discard"), None);
        invalid = snapshot.clone();
        invalid.file_name = "other.jsonl".into();
        assert_eq!(text_prompt_location(&invalid, "save"), None);
        invalid = snapshot.clone();
        invalid.workspace_path.clear();
        assert_eq!(text_prompt_location(&invalid, "reload-file"), None);
        let database = paged_workspace("data.sqlite3", "{}");
        assert_eq!(text_prompt_location(database.snapshot.as_ref().unwrap(), "save"), None);
    }


    #[test]
    fn page_widget_preserves_unedited_utf8_and_line_endings() {
        let original = "\u{feff}{\r\n  \"字\": \"😀\",\r\n  \"n\": 1\n}\r\n";
        let normalized = "\u{feff}{\n  \"字\": \"😀\",\n  \"n\": 1\n}\n";
        assert_eq!(page_editor_text(original, normalized), original);
        assert_eq!(page_editor_text(original, &normalized.replace('1', "2")),
            original.replace('1', "2"));
        assert_eq!(page_editor_text("a\r\nb", "a\nx\nb"), "a\r\nx\r\nb");
        assert_eq!(page_editor_text("a\r😀", "a\n😀!"), "a\r😀!");
        assert_eq!(page_editor_text("a\r\nb", ""), "");
        assert_eq!(page_editor_text("abc", "a\nbc"), "a\nbc");
    }

    #[test]
    fn page_tokens_bind_edits_to_full_draft_and_never_authorize_a_page_as_save() {
        let original = format!("\u{feff}{}\r\n尾😀", "a".repeat(70_000));
        let mut workspace = paged_workspace("data.jsonl", &original);
        let first_id = workspace.page_id.to_string();
        assert!(workspace.page_id_matches(&first_id));
        assert!(!workspace.page_id_matches(&format!("0{first_id}")));
        let first = workspace.page_token.clone().unwrap();
        let pages = workspace.pages.as_mut().unwrap();
        let fragment = pages.page().text.to_owned();
        assert!(pages.page().has_next);
        let next = pages.next_page(&first).unwrap();
        assert!(pages.replace_page(&first, "wrong").is_err());
        let tail = pages.page().text.to_owned();
        let edited = format!("{tail}!");
        pages.replace_page(&next, &edited).unwrap();
        workspace.draft_revision += 1;
        assert!(workspace.renew_page());
        assert!(!workspace.page_id_matches(&first_id));
        assert!(workspace.dirty() && workspace.can_save());
        // A local edit must leave the last engine snapshot untouched.
        let snapshot = workspace.snapshot.as_ref().unwrap();
        assert!(!snapshot.dirty && !snapshot.can_save);
        assert_eq!(workspace.current_draft(), format!("{original}!"));
        assert!(workspace.accepts_full_save(&original)); // Last published full document.
        assert!(workspace.accepts_full_save(workspace.current_draft()));
        assert!(!workspace.accepts_full_save(&fragment));
        assert!(!workspace.accepts_full_save(&edited));
        let pending = Pending {
            op: "save".into(), value: String::new(), draft: workspace.current_draft().to_owned(),
            draft_revision: workspace.draft_revision, recover_file: None,
        };
        assert!(workspace.pending_draft_matches(&pending, false));
        let old = workspace.page_token.clone().unwrap();
        let pages = workspace.pages.as_mut().unwrap();
        pages.previous_page(&old).unwrap();
        assert_eq!(pages.draft(), format!("{original}!"));
        assert!(pages.replace_page(&old, "stale").is_err());
        assert!(workspace.renew_page());
        workspace.draft = workspace.current_draft().to_owned();
        workspace.reset_pages();
        assert!(!workspace.page_id_matches(&first_id));
        assert!(workspace.pages.as_mut().unwrap().replace_page(&old, "other file").is_err());
        workspace.draft_revision += 1;
        assert!(!workspace.pending_draft_matches(&pending, false));
    }

    #[test]
    fn accepted_page_summaries_follow_reverts_and_session_resets() {
        let mut workspace = paged_workspace("data.json", "abc");
        let token = workspace.page_token.clone().unwrap();
        let pages = workspace.pages.as_mut().unwrap();
        let delta = step_changes::DraftDelta::between(pages.page().token.range(), pages.page().text, "axc");
        pages.replace_page(&token, "axc").unwrap();
        assert!(workspace.finish_draft_step(delta));
        assert_eq!(workspace.draft_ledger.labels(0).len(), 1);
        let pages = workspace.pages.as_mut().unwrap();
        let token = pages.page().token;
        let delta = step_changes::DraftDelta::between(pages.page().token.range(), pages.page().text, "abc");
        pages.replace_page(&token, "abc").unwrap();
        assert!(!workspace.finish_draft_step(delta));
        assert!(workspace.draft_ledger.labels(0).is_empty());
        let pages = workspace.pages.as_mut().unwrap();
        let token = pages.page().token;
        let delta = step_changes::DraftDelta::between(pages.page().token.range(), pages.page().text, "ab!");
        pages.replace_page(&token, "ab!").unwrap();
        assert!(workspace.finish_draft_step(delta));
        workspace.draft = "abc".into();
        workspace.reset_pages();
        assert!(workspace.draft_ledger.labels(0).is_empty());
    }

    #[test]
    fn oversized_and_database_drafts_keep_their_original_rules() {
        let original = "x".repeat(MAX_DOCUMENT + 1);
        let mut workspace = paged_workspace("data.json", &original);
        assert_eq!(workspace.current_draft().len(), MAX_DOCUMENT + 1);
        assert!(!workspace.can_save());
        let token = workspace.page_token.clone().unwrap();
        let pages = workspace.pages.as_mut().unwrap();
        pages.replace_page(&token, "").unwrap();
        assert_eq!(pages.draft().len(), MAX_DOCUMENT + 1 - crate::workspace_pages::PAGE_BYTES);
        assert!(workspace.renew_page());
        assert!(workspace.can_save());
        let mut database = paged_workspace("data.sqlite3", "{}");
        assert!(database.pages.is_none());
        assert!(!database.page_id_matches("1"));
        assert!(database.update_draft("{\"row\":1}", true));
        assert_eq!(database.current_draft(), "{\"row\":1}");
        assert!(database.record_draft_active);
    }


    #[test]
    fn workspace_status_rebuilds_translations_without_changing_zip_metadata() {
        let sha = "a1".repeat(32);
        let expected = ["Workspace updated.", "Workspace updated.", "工作區已更新。", "工作區已更新。", "工作区已更新。"];
        for lang in 0..5 {
            assert_eq!(workspace_status(lang, true, None).to_string(), expected[lang as usize]);
            assert_ne!(workspace_status(lang, true, None), workspace_status(lang, false, None));
            assert_eq!(workspace_status(lang, true, Some("scan_failed")),
                workspace_status(lang, false, Some("open_failed")));
            assert_ne!(workspace_status(lang, true, Some("unknown")), workspace_status(lang, true, None));
            for (base, extra) in [(true, true), (true, false), (false, true), (false, false)] {
                let text = zip_status(lang, base, extra, 8, 12345, &sha).to_string();
                assert!(text.contains("v8 · 12345 B · SHA-256 "));
                assert!(text.ends_with(&sha));
            }
        }
        assert_eq!(workspace_status(99, true, None), workspace_status(0, true, None));
        assert_eq!(zip_status(-1, true, true, 8, 12345, &sha), zip_status(0, true, true, 8, 12345, &sha));
    }

    #[test]
    fn editor_newlines_are_equivalent_only_for_json_documents() {
        for file in ["data.json", "data.JSONL"] {
            assert!(same_editor_text(file, "{\r\n  \"a\": 1\r\n}", "{\n  \"a\": 1\n}"));
            assert!(same_editor_text(file, "a\rb\r\nc", "a\nb\nc"));
            assert!(!same_editor_text(file, "a\r\nb", "a\nc"));
            assert!(!same_editor_text(file, "a\n", "a"));
        }
        assert!(!same_editor_text("data.sqlite3", "a\r\n", "a\n"));
        assert!(!same_editor_text("data.txt", "a\r\n", "a\n"));
        let snapshot: Snapshot = serde_json::from_value(json!({
            "roots": ["/game"], "root_index": 0, "files": ["data.json"],
            "file_index": 0, "file_name": "data.json", "document": "{\r\n}",
            "steps": [], "records": [], "record_index": -1, "record_page": 0,
            "more_records": false, "can_save": false, "dirty": false,
            "workspace_path": "/game", "root_token": "a".repeat(64), "changed": false
        })).unwrap();
        let mut workspace = Workspace::default();
        workspace.snapshot = Some(snapshot);
        workspace.draft = "{\n}".into();
        assert!(!workspace.dirty());
        assert_eq!(workspace.draft, "{\n}");
        workspace.draft = "{\n  \"a\": 1\n}".into();
        assert!(workspace.dirty());
    }

    #[test]
    fn only_submitted_storage_writes_must_drain() {
        let mut workspace = Workspace::default();
        assert!(!workspace.write_pending());
        assert!(!workspace.transfer_committing());
        for op in ["transfer-apply", "save", "export", "root-create", "new-json", "new-db",
            "trash", "restore", "record-create", "record-save", "record-delete"]
        {
            workspace.pending = Some(Pending {
                op: op.into(), value: String::new(), draft: String::new(),
                draft_revision: 0, recover_file: None,
            });
            assert!(workspace.write_pending(), "{op}");
            assert_eq!(workspace.transfer_committing(), op == "transfer-apply", "{op}");
        }
        for op in ["import-plan", "export-plan", "transfer-cancel", "reload-file",
            "root-open", "root-switch", "files", "file-open", "load", "review-recovery"]
        {
            workspace.pending.as_mut().unwrap().op = op.into();
            assert!(!workspace.write_pending(), "{op}");
            assert!(!workspace.transfer_committing(), "{op}");
        }
    }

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
            "workspace_path": "/game", "root_token": "a".repeat(64), "changed": false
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
    fn zip_preview_requires_exact_metadata_and_binds_the_adoption() {
        let preview = json!({
            "version": 8, "sha256": "a".repeat(64), "bytes": 123, "extra": true,
            "base_rows": 12, "temporal": true, "temporal_rows": 2,
            "visual_projects": 1, "visual_examples": 3, "review": true, "quality": false
        });
        let p = decode_preview(&preview).unwrap();
        let result = json!({"rows": rows(), "version": 8, "sha256": "a".repeat(64),
            "bytes": 123, "extra": true});
        assert!(matches_preview(&p, &decode_zip(&result).unwrap()));
        for (key, value) in [
            ("version", json!(7)), ("sha256", json!("b".repeat(64))),
            ("bytes", json!(124)), ("extra", json!(false)), ("rows", json!([])),
        ] {
            let mut changed = result.clone();
            changed[key] = value;
            assert!(!matches_preview(&p, &decode_zip(&changed).unwrap()), "{key}");
        }
        let mut no_base = p.clone();
        no_base.base_rows = 0;
        assert!(!matches_preview(&no_base, &decode_zip(&result).unwrap()));
        for (key, value) in [
            ("version", json!(9)), ("sha256", json!("A".repeat(64))),
            ("bytes", json!(0)), ("base_rows", json!(2049)), ("base_rows", json!(true)),
            ("temporal_rows", json!(2049)), ("temporal", json!(0)),
            ("visual_projects", json!(-1)), ("quality", Value::Null), ("unexpected", json!(1)),
        ] {
            let mut bad = preview.clone();
            bad[key] = value;
            assert!(decode_preview(&bad).is_none(), "{key}");
        }
        // Legacy indices may exist without a trained temporal model.
        let mut indices_only = preview.clone();
        indices_only["temporal"] = json!(false);
        assert!(decode_preview(&indices_only).is_some());
        let mut missing = preview;
        missing.as_object_mut().unwrap().remove("review");
        assert!(decode_preview(&missing).is_none());
    }

    #[test]
    fn zip_review_cancellation_cannot_attach_to_another_prompt() {
        let preview = decode_preview(&json!({
            "version": 1, "sha256": "a".repeat(64), "bytes": 1, "extra": false,
            "base_rows": 0, "temporal": false, "temporal_rows": 0,
            "visual_projects": 0, "visual_examples": 0, "review": false, "quality": false
        })).unwrap();
        let mut workspace = Workspace::default();
        workspace.zip_path = Some("/a.zip".into());
        workspace.zip_review = Some(ZipReview { path: "/a.zip".into(), preview });
        workspace.prompt = Some(("load".into(), "/a.zip".into()));
        assert_eq!(workspace.zip_prompt(), Some("/a.zip"));
        workspace.cancel_zip_prompt("/b.zip");
        assert_eq!(workspace.zip_prompt(), Some("/a.zip"));
        workspace.prompt = Some(("export".into(), "/a.zip".into()));
        assert!(workspace.zip_prompt().is_none());
        workspace.cancel_zip_prompt("/a.zip");
        assert!(workspace.zip_review.is_none());
        assert!(prompt_matches(workspace.prompt.as_ref(), "export", "/a.zip"));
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
    fn step_history_flag_is_optional_strict_and_scoped_to_live_snapshots() {
        let mut value = json!({
            "roots": [], "root_index": -1, "files": [], "file_index": -1,
            "file_name": "", "document": "", "steps": [], "records": [],
            "record_index": -1, "record_page": 0, "more_records": false,
            "can_save": false, "dirty": false, "workspace_path": "",
            "root_token": "", "changed": false
        });
        let legacy: Snapshot = serde_json::from_value(value.clone()).unwrap();
        assert!(!legacy.step_history_incomplete);
        assert!(!history_incomplete(Some(&legacy), true));
        value["step_history_incomplete"] = json!(true);
        let unselected: Snapshot = serde_json::from_value(value.clone()).unwrap();
        assert!(!history_incomplete(Some(&unselected), true));
        value["roots"] = json!(["/game"]);
        value["root_index"] = json!(0);
        value["workspace_path"] = json!("/game");
        value["root_token"] = json!("a".repeat(64));
        let truncated: Snapshot = serde_json::from_value(value.clone()).unwrap();
        assert!(valid_snapshot(&truncated));
        assert!(history_incomplete(Some(&truncated), true));
        assert!(!history_incomplete(Some(&truncated), false));
        assert!(!history_incomplete(None, true));
        value["step_history_incomplete"] = json!(false);
        let next: Snapshot = serde_json::from_value(value.clone()).unwrap();
        assert!(!history_incomplete(Some(&next), true));
        for invalid in [json!(null), json!(0), json!("true")] {
            value["step_history_incomplete"] = invalid;
            assert!(serde_json::from_value::<Snapshot>(value.clone()).is_err());
        }
    }

    #[test]
    fn failure_and_stop_only_claim_a_retained_draft_when_present() {
        for lang in 0..5 {
            let failed = workspace_failed(lang, false).to_string();
            let failed_draft = workspace_failed(lang, true).to_string();
            let stopped = workspace_stopped(lang, false).to_string();
            let stopped_draft = workspace_stopped(lang, true).to_string();
            assert_ne!(failed, failed_draft);
            assert_ne!(stopped, stopped_draft);
            for text in [&failed, &stopped] {
                assert!(!text.contains("draft") && !text.contains("草稿"));
            }
            for text in [&failed_draft, &stopped_draft] {
                assert!(text.contains(if lang < 2 { "draft" } else { "草稿" }));
            }
        }
    }

    #[test]
    fn step_details_accept_legacy_and_bound_local_snapshots() {
        let mut example = json!({
            "roots": ["/game"], "root_index": 0, "files": ["data.json"],
            "file_index": 0, "file_name": "data.json", "document": "{}",
            "steps": ["7: save_text | data.json | saved"], "records": [],
            "record_index": -1, "record_page": 0, "more_records": false,
            "can_save": false, "dirty": false, "workspace_path": "/game",
            "root_token": "a".repeat(64), "changed": false
        });
        let legacy: Snapshot = serde_json::from_value(example.clone()).unwrap();
        assert!(legacy.step_changes.is_none());
        assert!(!step_changes::labels(0, &legacy.steps, None)[0].contains('\n'));
        example["step_changes"] = json!([{
            "number": 7, "kind": "json_text",
            "before": [true, 1, 2, 1], "after": [true, 1, 3, 1],
            "fields": [["$.score", 1, 2]], "limited": false
        }]);
        let current: Snapshot = serde_json::from_value(example.clone()).unwrap();
        assert!(valid_snapshot(&current));
        let rendered = step_changes::labels(0, &current.steps, current.step_changes.as_ref());
        assert!(rendered[0].contains("\n$.score: 1 → 2"));
        example["step_changes"][0]["number"] = json!(8);
        let mismatched: Snapshot = serde_json::from_value(example).unwrap();
        let rendered = step_changes::labels(0, &mismatched.steps, mismatched.step_changes.as_ref());
        assert!(!rendered[0].contains('\n'));
    }

    #[test]
    fn save_reply_requires_same_document_and_submitted_text() {
        let original = paged_workspace("data.json", "{\n}").snapshot.unwrap();
        let mut reply = original.clone();
        assert!(save_reply_matches(Some(&original), &reply, "{\r\n}"));
        assert!(!save_reply_matches(None, &reply, "{\n}"));
        reply.changed = true;
        assert!(!save_reply_matches(Some(&original), &reply, "{\r\n}"));
        reply.document = "{\n\"other\": 1\n}".into();
        assert!(save_reply_matches(Some(&original), &reply, "{\r\n\"other\": 1\r\n}"));
        assert!(!save_reply_matches(Some(&original), &reply, "{\"other\":2}"));
        reply.changed = false;
        assert!(!save_reply_matches(Some(&original), &reply, "{\n\"other\": 1\n}"));
        reply.changed = true;
        reply.root_token = "b".repeat(64);
        assert!(!save_reply_matches(Some(&original), &reply, "{\n\"other\": 1\n}"));
        reply = original.clone();
        reply.changed = true;
        reply.document = "{\"other\":1}".into();
        reply.file_name = "other.json".into();
        assert!(!save_reply_matches(Some(&original), &reply, "{\"other\":1}"));
    }
    #[test]
    fn prewrite_rejection_retains_the_same_session_and_draft() {
        let old: Snapshot = serde_json::from_value(json!({
            "roots": ["/game"], "root_index": 0, "files": ["data.json"],
            "file_index": 0, "file_name": "data.json", "document": "{}",
            "steps": [], "records": [], "record_index": -1, "record_page": 0,
            "more_records": false, "can_save": false, "dirty": false,
            "workspace_path": "/game", "root_token": "a".repeat(64), "changed": false
        })).unwrap();
        let draft = "x".repeat(MAX_DOCUMENT);
        for warning in ["invalid_document", "document_too_large"] {
            let mut reply = old.clone();
            reply.warning = Some(warning.into());
            assert!(prewrite_save_rejected(Some(&old), &reply, &draft, &draft));
            assert!(!prewrite_save_rejected(None, &reply, &draft, &draft));
            assert!(!prewrite_save_rejected(Some(&old), &reply, &draft, "new draft"));
            reply.changed = true;
            assert!(!prewrite_save_rejected(Some(&old), &reply, &draft, &draft));
            reply.changed = false;
            reply.root_token = "b".repeat(64);
            assert!(!prewrite_save_rejected(Some(&old), &reply, &draft, &draft));
            reply.root_token = old.root_token.clone();
            reply.file_name = "other.json".into();
            assert!(!prewrite_save_rejected(Some(&old), &reply, &draft, &draft));
        }
    }

    #[test]
    fn mixed_newline_save_checks_the_complete_document() {
        let original = "{\r\n\"items\": [\n\"字😀\"\r]\n}\r\n";
        let old = paged_workspace("data.json", original).snapshot.unwrap();
        let mut reply = old.clone();
        // A newline-only change is a no-op and must return the original bytes.
        assert!(save_reply_matches(Some(&old), &reply, "{\n\"items\": [\n\"字😀\"\n]\n}\n"));
        reply.document = "{\n\"items\": [\n\"字😀\"\n]\n}\n".into();
        assert!(!save_reply_matches(Some(&old), &reply, original));
        let draft = "{\r\n\"items\": [\n\"新😀\"\r]\n}\r\n";
        reply.changed = true;
        reply.document = draft.into();
        assert!(save_reply_matches(Some(&old), &reply, draft));
        reply.document = "{\r\n\"items\": [\r\n\"新😀\"\r\n]\r\n}\r\n".into();
        assert!(!save_reply_matches(Some(&old), &reply, draft));
        reply.document = "{\r\n\"items\": [\n\"新😀\"".into();
        assert!(!save_reply_matches(Some(&old), &reply, draft));
        reply.document = draft.into();
        reply.workspace_path = "/other".into();
        assert!(!save_reply_matches(Some(&old), &reply, draft));
        reply.workspace_path = old.workspace_path.clone();
        reply.file_name = "other.json".into();
        assert!(!save_reply_matches(Some(&old), &reply, draft));
    }

    #[test]
    fn mixed_save_checks_all_pages_and_the_exact_edited_text() {
        let original = format!("{{\r\n\"items\": [\n{}\"末\"\r]\n}}\r\n", "\"字😀\",\r\n".repeat(100));
        let workspace = paged_workspace("data.json", &original);
        let old = workspace.snapshot.as_ref().unwrap();
        let mut pages = crate::workspace_pages::WorkspacePages::new(original.clone());
        let token = pages.page().token;
        let first = pages.page().text.replacen("\"items\"", "\"項目\"", 1);
        let token = pages.replace_page(&token, &first).unwrap();
        let token = pages.next_page(&token).unwrap();
        assert!(pages.page().has_previous);
        let second_start = token.range().start;
        let second = pages.page().text.replacen("\"字😀\"", "\"改😀\"", 1);
        pages.replace_page(&token, &second).unwrap();
        let mut expected = original.replacen("\"items\"", "\"項目\"", 1);
        let relative = expected[second_start..].find("\"字😀\"").unwrap();
        let at = second_start + relative;
        expected.replace_range(at..at + "\"字😀\"".len(), "\"改😀\"");
        assert_eq!(pages.draft(), expected);
        let mut reply = old.clone();
        reply.changed = true;
        reply.document = expected.clone();
        assert!(save_reply_matches(Some(old), &reply, pages.draft()));
        reply.document = first;
        assert!(!save_reply_matches(Some(old), &reply, pages.draft()));
        reply.document = expected.replace("\r\n", "\n");
        assert!(!save_reply_matches(Some(old), &reply, pages.draft()));
    }
    #[test]
    fn recovery_requires_the_same_workspace_and_document() {
        let example = json!({
            "roots": ["C:\\game"], "root_index": 0, "files": ["data.json"],
            "file_index": 0, "file_name": "data.json", "document": "{}",
            "steps": [], "records": [], "record_index": -1, "record_page": 0,
            "more_records": false, "can_save": false, "dirty": false,
            "workspace_path": "C:\\game", "root_token": "a".repeat(64), "changed": false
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
    fn root_identity_and_recovery_proof_are_bound_to_the_current_document() {
        let example = json!({
            "roots": ["/game"], "root_index": 0, "files": ["data.json"],
            "file_index": 0, "file_name": "data.json", "document": "{\"disk\":1}",
            "steps": [], "records": [], "record_index": -1, "record_page": 0,
            "more_records": false, "can_save": false, "dirty": false,
            "workspace_path": "/game", "root_token": "a".repeat(64), "changed": true
        });
        let original: Snapshot = serde_json::from_value(example).unwrap();
        assert!(valid_snapshot(&original));
        let mut workspace = Workspace::default();
        workspace.remember_root(&original);
        workspace.snapshot = Some(original.clone());
        workspace.draft = "{\"draft\":2}".into();
        workspace.session_valid = true;
        workspace.recovery_active = true;
        let proof = workspace.proof().unwrap();
        assert!(!workspace.can_save());

        let mut other = original.clone();
        other.root_token = "b".repeat(64);
        assert!(!valid_digest("A".repeat(64).as_str()));
        assert!(!same_root(&original, &other));
        assert!(!workspace.root_accepted(&other));
        assert!(recovery_file_index(&original, &other, "data.json").is_none());
        other.workspace_path = "/other".into();
        other.roots[0] = "/other".into();
        assert!(workspace.root_accepted(&other));
        assert!(!same_document(&original, &other, "data.json"));

        workspace.draft.push(' ');
        assert!(workspace.proof().as_ref() != Some(&proof));
        workspace.draft = proof.draft.clone();
        workspace.snapshot.as_mut().unwrap().document.push(' ');
        assert!(workspace.proof().as_ref() != Some(&proof));
        workspace.snapshot.as_mut().unwrap().document = proof.disk.clone();
        workspace.recovery_active = false;
        assert!(workspace.proof().is_none());
        assert!(workspace.can_save());
        workspace.session_valid = false;
        assert!(!workspace.can_save());
    }

    #[test]
    fn identical_new_records_and_late_replies_keep_the_explicit_draft() {
        let data = json!({
            "roots": ["/game"], "root_index": 0, "files": ["data.sqlite3"],
            "file_index": 0, "file_name": "data.sqlite3", "document": "{}",
            "steps": [], "records": ["summary only"], "record_index": 0, "record_page": 0,
            "more_records": false, "can_save": false, "dirty": false,
            "workspace_path": "/game", "root_token": "a".repeat(64), "changed": false
        });
        let mut workspace = Workspace::default();
        workspace.snapshot = Some(serde_json::from_value(data).unwrap());
        workspace.draft = "{}".into();
        workspace.session_valid = true;
        assert!(workspace.update_draft("{}", true));
        assert!(!workspace.dirty());
        assert!(workspace.record_draft_active);
        assert!(workspace.selected("record-create", "{}"));

        let pending = Pending {
            op: "record-create".into(), value: "{}".into(), draft: "{}".into(),
            draft_revision: workspace.draft_revision, recover_file: None,
        };
        assert!(workspace.pending_draft_matches(&pending, true));
        // Even a same-text edit invalidates a reply from the previous draft.
        assert!(workspace.update_draft("{}", true));
        assert!(!workspace.pending_draft_matches(&pending, true));
        assert!(workspace.record_draft_active);
        assert_eq!(workspace.draft, "{}");

        // A UI-owned new draft may arrive before its edit action is drained.
        workspace.record_draft_active = false;
        let current = Pending { draft_revision: workspace.draft_revision, ..pending };
        assert!(!workspace.pending_draft_matches(&current, true));
        assert!(workspace.pending_draft_matches(&current, false));
    }

    #[test]
    fn creation_acknowledges_only_the_selected_target_and_draft_kind() {
        let old: Snapshot = serde_json::from_value(json!({
            "roots": ["/game"], "root_index": 0, "files": ["data.JsOnL"],
            "file_index": 0, "file_name": "data.JsOnL", "document": "{}",
            "steps": [], "records": [], "record_index": -1, "record_page": 0,
            "more_records": false, "can_save": false, "dirty": false,
            "workspace_path": "/game", "root_token": "a".repeat(64), "changed": false
        })).unwrap();
        let mut next = old.clone();
        next.changed = true;
        assert_eq!(document_kind(&next), 1);
        assert!(created_form_matches(Some(&old), &next, "new-json", "data.JsOnL"));
        assert!(!created_form_matches(Some(&old), &next, "new-db", "data.JsOnL"));
        assert!(!created_form_matches(Some(&old), &next, "new-json", "other.jsonl"));
        assert!(draft_target_allowed(Some(&next), false));
        assert!(!draft_target_allowed(Some(&next), true));
        next.warning = Some("step_unavailable".into());
        assert!(created_form_matches(Some(&old), &next, "new-json", "data.JsOnL"));
        next.warning = Some("file_list_truncated".into());
        assert!(created_form_matches(Some(&old), &next, "new-json", "data.JsOnL"));
        next.file_index = 1;
        assert!(!created_form_matches(Some(&old), &next, "new-json", "data.JsOnL"));
        next.file_index = 0;
        next.files[0] = "other.jsonl".into();
        assert!(!created_form_matches(Some(&old), &next, "new-json", "data.JsOnL"));
        next.files[0] = next.file_name.clone();
        next.warning = Some("scan_failed".into());
        assert!(!created_form_matches(Some(&old), &next, "new-json", "data.JsOnL"));
        next.warning = Some("open_failed".into());
        assert!(!created_form_matches(Some(&old), &next, "new-json", "data.JsOnL"));
        next.warning = None;
        next.changed = false;
        assert!(!created_form_matches(Some(&old), &next, "new-json", "data.JsOnL"));
        next.changed = true;
        next.file_name = "data.Sqlite3".into();
        next.files[0] = next.file_name.clone();
        assert_eq!(document_kind(&next), 2);
        assert!(created_form_matches(Some(&old), &next, "new-db", "data.Sqlite3"));
        assert!(draft_target_allowed(Some(&next), true));
        next.workspace_path = "/other".into();
        assert!(!created_form_matches(Some(&old), &next, "new-db", "data.Sqlite3"));
        next.file_index = -1;
        assert_eq!(document_kind(&next), 0);
        assert!(!draft_target_allowed(Some(&next), false));
    }

    #[test]
    fn database_creation_and_drafts_require_explicit_valid_targets() {
        assert!(operation("new-db"));
        assert!(needs_confirmation("new-db", false));
        assert!(valid_value("new-db", "data/new.sqlite3"));
        for value in ["", "../x.sqlite3", "/x.sqlite3", "C:x.sqlite3",
            "x\\y.sqlite3", "a//b.sqlite3", ".sqlite3", "x.json"]
        {
            assert!(!valid_value("new-db", value));
        }
        let data = json!({
            "roots": ["/game"], "root_index": 0, "files": ["data.sqlite3"],
            "file_index": 0, "file_name": "data.sqlite3", "document": "{}",
            "steps": [], "records": ["summary only"], "record_index": 0, "record_page": 0,
            "more_records": false, "can_save": false, "dirty": false,
            "workspace_path": "/game", "root_token": "a".repeat(64), "changed": false
        });
        let mut workspace = Workspace::default();
        workspace.snapshot = Some(serde_json::from_value(data).unwrap());
        workspace.draft = "{\"label\":\"edited\"}".into();
        workspace.record_draft_active = true;
        workspace.session_valid = true;
        assert!(workspace.record_editing());
        assert!(workspace.can_save());
        assert!(workspace.selected("record-save", &workspace.draft));
        assert!(!workspace.selected("record-save", "summary only"));
        assert!(!workspace.selected("save", &workspace.draft));
        workspace.session_valid = false;
        assert!(!workspace.can_save());
        assert!(!workspace.selected("record-save", &workspace.draft));
        assert_eq!(workspace.draft, "{\"label\":\"edited\"}");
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
    fn organization_is_scoped_to_clean_selected_text_files() {
        let mut snapshot: Snapshot = serde_json::from_value(json!({
            "roots": ["/game"], "root_index": 0, "files": ["sub/a.JsOnL", "db.sqlite3"],
            "folders": ["sub", "other"], "file_index": 0, "file_name": "sub/a.JsOnL",
            "document": "[]", "steps": [], "records": [], "record_index": -1, "record_page": 0,
            "more_records": false, "can_save": false, "dirty": false,
            "workspace_path": "/game", "root_token": "a".repeat(64), "changed": false
        })).unwrap();
        assert!(valid_snapshot(&snapshot));
        assert_eq!(organization_target(&snapshot, "rename-file", "b.JsOnL").as_deref(), Some("sub/b.JsOnL"));
        assert_eq!(organization_target(&snapshot, "move-file", "other").as_deref(), Some("other/a.JsOnL"));
        assert_eq!(organization_target(&snapshot, "move-file", ".").as_deref(), Some("a.JsOnL"));
        assert_eq!(organization_target(&snapshot, "new-folder", "sub/new").as_deref(), Some("sub/new"));
        for (op, value) in [("rename-file", "b.jsonl"), ("rename-file", "../b.JsOnL"),
            ("rename-file", "a.JsOnL"), ("move-file", "sub"), ("move-file", "../other"),
            ("move-file", "missing"), ("new-folder", "sub"), ("new-folder", "missing/new")] {
            assert!(organization_target(&snapshot, op, value).is_none(), "{op}: {value}");
        }
        let mut workspace = Workspace::default();
        workspace.session_valid = true;
        workspace.draft = "[]".into();
        workspace.snapshot = Some(snapshot.clone());
        let proof = workspace.organization_proof("move-file", "other");
        assert!(proof.is_some());
        workspace.draft = "[1]".into();
        assert!(workspace.organization_proof("move-file", "other").is_none());
        workspace.draft = "[]".into();
        workspace.draft_revision += 1;
        assert!(proof != workspace.organization_proof("move-file", "other"));
        snapshot.file_index = 1;
        snapshot.file_name = "db.sqlite3".into();
        assert!(organization_target(&snapshot, "rename-file", "other.sqlite3").is_none());
        assert!(organization_target(&snapshot, "move-file", "other").is_none());
        for op in ["new-folder", "rename-file", "move-file"] {
            assert!(operation(op) && storage_write(op) && needs_confirmation(op, false));
        }
    }

    #[test]
    fn record_prompt_binds_database_id_selection_and_draft() {
        let mut workspace = paged_workspace("data.sqlite3", "original");
        let snapshot = workspace.snapshot.as_mut().unwrap();
        let root = if cfg!(windows) { "C:/game" } else { "/game" };
        snapshot.roots[0] = root.into();
        snapshot.workspace_path = root.into();
        snapshot.records = vec!["7: private label (kind)".into(), "9: other (kind)".into()];
        snapshot.record_index = 0;
        workspace.draft = "edited".into();
        workspace.record_draft_active = true;
        let proof = workspace.record_prompt_proof("record-save", "edited", true).unwrap();
        assert_eq!(proof.record_id, Some(7));
        assert!(workspace.record_prompt_proof("record-delete", "", true).is_none());
        assert!(workspace.record_prompt_proof("record-save", "other", true).is_none());
        workspace.snapshot.as_mut().unwrap().record_index = 1;
        assert!(Some(proof.clone()) != workspace.record_prompt_proof("record-save", "edited", true));
        workspace.snapshot.as_mut().unwrap().record_index = 0;
        workspace.draft_revision += 1;
        assert!(Some(proof) != workspace.record_prompt_proof("record-save", "edited", true));
        workspace.record_draft_active = false;
        workspace.draft = "original".into();
        let delete = workspace.record_prompt_proof("record-delete", "", false).unwrap();
        assert_eq!(delete.record_id, Some(7));
        let s = workspace.snapshot.as_ref().unwrap();
        let wire = checked_record_params(s, "record-delete", "").unwrap();
        assert_eq!(wire["record_id"], 7);
        assert_eq!(wire["database"], "data.sqlite3");
        assert_eq!(wire["root_token"], s.root_token);
        assert!(wire.get("workspace_path").is_none());
        assert!(checked_record_params(s, "record-delete", "other").is_none());
        assert!(record_prompt_location(0, s, delete.record_id, false).unwrap().ends_with("Record ID 7"));
        assert!(record_prompt_location(0, s, None, false).is_none());
        assert!(record_prompt_location(0, s, None, true).unwrap().ends_with("New record"));
        workspace.snapshot.as_mut().unwrap().record_index = -1;
        let s = workspace.snapshot.as_ref().unwrap();
        assert!(checked_record_params(s, "record-create", "{}").unwrap()["record_id"].is_null());
        assert!(checked_record_params(s, "record-save", "{}").is_none());
        assert!(checked_record_params(s, "record-delete", "").is_none());
        workspace.snapshot.as_mut().unwrap().record_index = 0;
        for bad in ["0: x", "07: x", "+7: x", "7", "9223372036854775808: x"] {
            workspace.snapshot.as_mut().unwrap().records[0] = bad.into();
            assert!(workspace.record_prompt_proof("record-delete", "", false).is_none());
        }
    }
    #[test]
    fn organization_name_comparison_matches_the_platform() {
        let mut workspace = paged_workspace("case.json", "{}");
        let snapshot = workspace.snapshot.as_mut().unwrap();
        snapshot.folders.push("group".into());
        assert!(organization_target(snapshot, "rename-file", "case.json").is_none());
        assert_eq!(organization_target(snapshot, "rename-file", "CASE.json").is_some(), !cfg!(windows));
        assert_eq!(organization_target(snapshot, "new-folder", "GROUP").is_some(), !cfg!(windows));
        assert!(organization_target(snapshot, "new-folder", "group").is_none());
        assert!(organization_target(snapshot, "rename-file", "../case.json").is_none());
    }
    #[test]
    fn workspace_paths_unquote_only_at_explicit_entry_points() {
        // OpenAI-Codex_WorkspacePathAR: Exercise native absolute paths without filesystem access.
        #[cfg(windows)]
        let (folder, zip) = (r"C:\My Game\遊戲", r"C:\My Game\學習.ZIP");
        #[cfg(not(windows))]
        let (folder, zip) = ("/My Game/遊戲", "/My Game/學習.ZIP");
        for op in ["root-open", "root-create", "load", "export"] {
            let path = if matches!(op, "load" | "export") { zip } else { folder };
            let quoted = format!("\"{path}\"");
            assert_eq!(workspace_input_path(op, path), Some(path));
            assert_eq!(workspace_input_path(op, &quoted), Some(path));
            for bad in [format!("{path}\""), format!("\"{path}"), format!(" \"{path}\""),
                format!("\"{path}\" "), format!("\"{path}\"\""), format!("\"{path}\"more\""),
                format!("\"{path}\n\""), format!("{path}\r"), format!("{path}/../other"),
                "relative".into(), "\"relative\"".into(), "\"\"".into(), "".into(),
                r"\\server\share\file.zip".into(), r"\\?\C:\file.zip".into(),
                "file:///tmp/file.zip".into()] {
                assert!(workspace_input_path(op, &bad).is_none(), "{op}");
            }
            let too_long = format!("\"{path}{}\"", "x".repeat(MAX_PATH));
            assert!(workspace_input_path(op, &too_long).is_none());
        }
        assert!(workspace_input_path("new-json", folder).is_none());
        assert!(workspace_input_path("load", folder).is_none());
        assert!(workspace_input_path("export", folder).is_none());
        #[cfg(windows)]
        for bad in [r"C:\NUL.zip", r"C:\Game\COM1.zip", r"C:\Game\file.zip:stream",
            r"\\.\C:\file.zip"] {
            assert!(workspace_input_path("load", bad).is_none());
        }
    }

    #[test]
    fn quoted_zip_cancel_and_reentry_bind_the_same_path() {
        #[cfg(windows)]
        let path = r"C:\My Game\學習.zip";
        #[cfg(not(windows))]
        let path = "/My Game/學習.zip";
        let quoted = format!("\"{path}\"");
        let canonical = workspace_input_path("load", &quoted).unwrap();
        let mut workspace = Workspace::default();
        workspace.prompt = Some(("load".into(), canonical.into()));
        workspace.zip_path = Some(canonical.into());
        assert!(prompt_matches(workspace.prompt.as_ref(), "load", workspace_input_path("load", path).unwrap()));
        assert!(!prompt_matches(workspace.prompt.as_ref(), "export", canonical));
        workspace.cancel_zip_prompt(&quoted);
        assert!(workspace.prompt.is_none() && workspace.zip_path.is_none());
        workspace.prompt = Some(("export".into(), canonical.into()));
        workspace.cancel_zip_prompt(&quoted);
        assert!(prompt_matches(workspace.prompt.as_ref(), "export", canonical));
        assert_eq!(workspace_input_path("load", &quoted), Some(path));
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
