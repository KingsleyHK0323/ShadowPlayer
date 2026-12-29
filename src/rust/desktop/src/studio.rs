//! One coordinator for Files, Game data and Video learning.
//! OpenAI-Codex_StudioRust56
//! OpenAI-Codex_SourceCode03
//! OpenAI-Codex_BatchShell52
//! OpenAI-Codex_RecordsReasonV
//! OpenAI-Codex_TimingWireX
//! OpenAI-Codex_DraftLanguageZ
//! OpenAI-Codex_KnowledgeLanguageAA
//! OpenAI-Codex_AssessmentViewAD
//! OpenAI-Codex_InventoryViewAI
//! OpenAI-Codex_InventoryIdentityFollowup

use crate::{messages::tr, worker::Worker, Desk, DeskWindow, Studio as StudioState};
use serde::Deserialize;
use serde_json::{json, Value};
use slint::ComponentHandle;
use std::collections::VecDeque;
use std::path::{Component, Path};

#[path = "studio_knowledge.rs"]
mod knowledge;
#[path = "studio_video.rs"]
mod video;

fn text(lang: i32, key: &str) -> slint::SharedString {
    let words = match key {
        "draft-discarded" => ["Local draft discarded. Reopen Files to continue.", "Local draft discarded. Reopen Files to continue.", "本機草稿已捨棄。請重新開啟檔案頁以繼續。", "本機草稿已捨棄。請重新開啟檔案頁以繼續。", "本机草稿已放弃。请重新打开文件页以继续。"],
        "draft" => ["Draft retained. Copy it before discarding and reopening.", "Draft retained. Copy it before discarding and reopening.", "草稿已保留。捨棄並重新開啟前請先複製。", "草稿已保留。捨棄並重新開啟前請先複製。", "草稿已保留。放弃并重新打开前请先复制。"],
        "busy" => ["Wait for the current operation to finish.", "Wait for the current operation to finish.", "請等候目前操作完成。", "請等候目前操作完成。", "请等待当前操作完成。"],
        "failed" => ["The studio request could not be verified. Check the current state before continuing.", "The studio request could not be verified. Check the current state before continuing.", "無法核實工作室請求。繼續前請核對目前狀態。", "無法核實工作室請求。繼續前請核對目前狀態。", "无法核实工作室请求。继续前请核对当前状态。"],
        "scope" => ["Select the authorized game folder in Files first.", "Select the authorised game folder in Files first.", "請先在檔案頁選取已授權的遊戲資料夾。", "請先在檔案頁選取已授權的遊戲資料夾。", "请先在文件页选择已授权的游戏文件夹。"],
        "records-saved" => ["Independent JSONL created. The source remains unchanged. No history or training authorization was copied.", "Independent JSONL created. The source remains unchanged. No history or training authorisation was copied.", "已建立獨立 JSONL。來源維持不變，未複製歷史或訓練授權。", "已建立獨立 JSONL。來源維持不變，未複製歷史或訓練授權。", "已创建独立 JSONL。来源保持不变，未复制历史或训练授权。"],
        "migration-records-ready" => ["Independent file created. Choose Preview records to inspect it. The Records preview is not open.", "Independent file created. Choose Preview records to inspect it. The Records preview is not open.", "已建立獨立檔案。可按「預覽記錄」檢視，目前尚未開啟記錄預覽。", "已建立獨立檔案。可按「預覽記錄」檢視，目前尚未開啟記錄預覽。", "已创建独立文件。可按“预览记录”查看，当前尚未打开记录预览。"],
        "migration-records-manual" => ["Independent file created. Keep existing inputs and enter its path in Records preview when ready.", "Independent file created. Keep existing inputs and enter its path in Records preview when ready.", "已建立獨立檔案。現有輸入已保留；準備好後請在記錄預覽手動輸入新檔路徑。", "已建立獨立檔案。現有輸入已保留；準備好後請在記錄預覽手動輸入新檔路徑。", "已创建独立文件。现有输入已保留，准备好后请在记录预览手动输入新文件路径。"],
        "migration" => ["Independent v3 file created. The original remains unchanged. No game was registered or media or control access granted.", "Independent v3 file created. The original remains unchanged. No game was registered or media or control access granted.", "已建立獨立 v3 檔案。原件維持不變，未登記遊戲或授予媒體及控制權限。", "已建立獨立 v3 檔案。原件維持不變，未登記遊戲或授予媒體及控制權限。", "已创建独立 v3 文件。原件保持不变，未登记游戏或授予媒体及控制权限。"],
        "write-unknown" => ["The write result is unknown. Check the workspace before continuing.", "The write result is unknown. Check the workspace before continuing.", "寫入結果不明。繼續前請核對工作區。", "寫入結果不明。繼續前請核對工作區。", "写入结果不明。继续前请核对工作区。"],
        "uncertain" => ["Migration outcome is unknown. Check the files before continuing. Do not retry this ticket.", "Migration outcome is unknown. Check the files before continuing. Do not retry this ticket.", "遷移結果不明。繼續前請核對檔案，勿重用此票據。", "遷移結果不明。繼續前請核對檔案，勿重用此票據。", "迁移结果不明。继续前请核对文件，勿重用此票据。"],
        _ => ["Save or discard the current draft before switching tabs.", "Save or discard the current draft before switching tabs.", "切換分頁前請先儲存或捨棄目前草稿。", "切換分頁前請先儲存或捨棄目前草稿。", "切换分页前请先保存或放弃当前草稿。"],
    };
    tr(lang, words[0], words[1], words[2], words[3], words[4])
}

fn notice(ui: &DeskWindow, key: &str) {
    super::set_status(ui, true, |lang| text(lang, key));
}

fn valid_game(s: &str) -> bool {
    s.len() == 32 && s.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn valid_ticket(s: &str) -> bool {
    s.len() == 32 && s.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn sqlite_path(s: &str) -> bool {
    let p = Path::new(s);
    !s.is_empty() && s.len() <= 4096 && !s.chars().any(char::is_control) && !s.starts_with("//")
        && !s.starts_with("\\\\") && p.is_absolute()
        && !p.components().any(|c| matches!(c, Component::ParentDir))
        && p.extension().and_then(|e| e.to_str()).is_some_and(|e| e.eq_ignore_ascii_case("sqlite3"))
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct Game { id: String, name: String }

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct StudioReply {
    games: Vec<Game>,
    game_id: String,
    status: String,
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct Migration {
    ticket: String,
    source: String,
    backup: String,
    destination: String,
    bytes: u64,
    records: u64,
    game_id: String,
    source_version: u8,
    target_version: u8,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Preview {
    games: Vec<Game>,
    game_id: String,
    status: String,
    migration: Migration,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Migrated {
    games: Vec<Game>,
    game_id: String,
    status: String,
    migration: MigratedFile,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct MigratedFile {
    game_id: String,
    backup: String,
    destination: String,
}

fn valid_games(games: &[Game], id: &str) -> bool {
    games.len() <= 256 && games.iter().all(|g| valid_game(&g.id) && !g.name.is_empty()
        && g.name.len() <= 320)
        && games.iter().enumerate().all(|(i, g)| !games[..i].iter().any(|other| other.id == g.id))
        && (id.is_empty() || games.iter().any(|g| g.id == id))
}

#[derive(Clone)]
struct Paths { source: String, backup: String, destination: String }

impl Paths {
    fn valid(&self) -> bool {
        sqlite_path(&self.source) && sqlite_path(&self.backup) && sqlite_path(&self.destination)
            && self.source != self.backup && self.source != self.destination
            && self.backup != self.destination
    }

    fn value(&self) -> String {
        json!({"source": self.source, "backup": self.backup, "destination": self.destination}).to_string()
    }

    fn current(&self, ui: &DeskWindow) -> bool {
        let st = ui.global::<StudioState>();
        self.source == st.get_m_source().as_str() && self.backup == st.get_m_backup().as_str()
            && self.destination == st.get_m_destination().as_str()
    }
}

impl Migration {
    fn valid_for(&self, paths: &Paths) -> bool {
        paths.valid() && self.source == paths.source && self.backup == paths.backup
            && self.destination == paths.destination && valid_game(&self.game_id)
            && matches!(self.source_version, 1 | 2) && self.target_version == 3
            && valid_ticket(&self.ticket) && self.bytes > 0
    }
}

// The preview is bound to the exact destination and ticket retained by the UI.
fn migration_detail(lang: i32, m: &Migration) -> slint::SharedString {
    let (source, target, bytes, records, destination) =
        (m.source_version, m.target_version, m.bytes, m.records, &m.destination);
    tr(lang,
        &format!("v{source} → v{target} · {bytes} bytes · {records} records\nDestination: {destination}\nIndependent copy. The original remains unchanged."),
        &format!("v{source} → v{target} · {bytes} bytes · {records} records\nDestination: {destination}\nIndependent copy. The original remains unchanged."),
        &format!("v{source} → v{target} · {bytes} 位元組 · {records} 筆記錄\n目的地：{destination}\n建立獨立副本，保留原件不變。"),
        &format!("v{source} → v{target} · {bytes} 位元組 · {records} 筆記錄\n目的地：{destination}\n建立獨立副本，保留原件不變。"),
        &format!("v{source} → v{target} · {bytes} 字节 · {records} 条记录\n目标：{destination}\n创建独立副本，原件保持不变。"))
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Job { Games, Select, Revoke, Preview, Apply, Cancel, RecordsPreview, RecordsSave, RecordsCancel }

#[derive(Debug, PartialEq, Eq)]
enum FocusReview { None, AbandonPreview, CancelTicket, Submitted }

fn focus_review(job: Option<Job>, ticket: bool) -> FocusReview {
    match job {
        Some(Job::Apply) => FocusReview::Submitted,
        Some(Job::Preview) => FocusReview::AbandonPreview,
        Some(Job::Cancel) => FocusReview::None,
        _ if ticket => FocusReview::CancelTicket,
        _ => FocusReview::None,
    }
}

fn valid_control(job: Job, reply: &StudioReply) -> bool {
    let expected = match job {
        Job::Games | Job::Select => "ready",
        Job::Revoke => "revoked",
        Job::Cancel | Job::RecordsCancel => "cancelled",
        _ => return false,
    };
    reply.status == expected && valid_games(&reply.games, &reply.game_id)
}

// A successful migration never authorizes opening the output.
#[derive(Clone, Copy)]
struct MigrationPrefill {
    verified: bool, same_scope: bool, on_files: bool, clean: bool,
    idle: bool, current_paths: bool, empty_records: bool,
}

impl MigrationPrefill {
    fn allowed(self) -> bool {
        self.verified && self.same_scope && self.on_files && self.clean
            && self.idle && self.current_paths && self.empty_records
    }
}

fn valid_migrated(result: Value, expected: Option<&Migration>) -> bool {
    let Ok(reply) = serde_json::from_value::<Migrated>(result) else { return false };
    reply.status == "migrated" && valid_games(&reply.games, &reply.game_id)
        && expected.is_some_and(|m| reply.migration.game_id == m.game_id
            && reply.migration.backup == m.backup && reply.migration.destination == m.destination)
}

enum Owner { Studio(u64, Job), Knowledge, Video, Drain }

// Preserve editable local text across a reset. Tickets and previews never
// survive revocation and must be created again after discarding the draft.
// The source and destination are only names here. The host verifies the
// filesystem identities and binds the single-use ticket to its own context.
fn jsonl_path(s: &str) -> bool {
    let p = Path::new(s);
    !s.is_empty() && s.len() <= 4096 && !s.chars().any(char::is_control)
        && !s.starts_with("//") && !s.starts_with("\\\\") && p.is_absolute()
        && !p.components().any(|c| matches!(c, Component::ParentDir))
        && p.extension().and_then(|e| e.to_str()).is_some_and(|e| e.eq_ignore_ascii_case("jsonl"))
}

fn digest(s: &str) -> bool {
    s.len() == 64 && s.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

#[derive(Clone)]
struct RecordsPaths {
    source: String, destination: String, scope: (String, String), selected_game: String,
}

impl RecordsPaths {
    fn valid(&self) -> bool {
        sqlite_path(&self.source) && (self.destination.is_empty() || jsonl_path(&self.destination))
    }

    fn current(&self, ui: &DeskWindow, scope: Option<(&str, &str)>, game: &str) -> bool {
        let st = ui.global::<StudioState>();
        self.valid() && scope == Some((self.scope.0.as_str(), self.scope.1.as_str()))
            && self.selected_game == game && self.source == st.get_r_source().as_str()
            && self.destination == st.get_r_destination().as_str()
            && ui.global::<Desk>().get_page() == 5 && st.get_tab() == 0
    }

    fn value(&self) -> String {
        json!({"source": self.source, "destination": self.destination}).to_string()
    }
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct Records {
    source: String, destination: String, source_version: u8, game_id: String,
    records: u64, bytes: u64, sha256: String, preview: String, ticket: String,
    #[serde(default, deserialize_with = "present_assessments")]
    assessments: Option<Assessments>,
    #[serde(default, deserialize_with = "present_inventory")]
    inventory: Option<Inventory>,
}


// OpenAI-Codex_AssessmentViewAD: Missing legacy summaries are distinct from explicit null.
fn present_assessments<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<Assessments>, D::Error> {
    Assessments::deserialize(d).map(Some)
}

fn present_inventory<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<Inventory>, D::Error> {
    Inventory::deserialize(d).map(Some)
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct Inventory {
    session: u64, observation: u64, action: u64, outcome: u64, annotation: u64,
    model_version: u64, evaluation: u64, samples: u64, changes: u64,
}

impl Inventory {
    fn valid(&self, assessments: Option<&Assessments>) -> bool {
        let items = [self.session, self.observation, self.action, self.outcome,
            self.annotation, self.model_version, self.evaluation];
        items.iter().map(|n| u128::from(*n)).sum::<u128>() <= 50_000
            && self.samples <= 50_000 && self.changes <= 200_000
            && assessments.is_none_or(|a| self.model_version == a.models_total
                && self.evaluation == a.evaluations_total)
    }
}

fn required_nullable<'de, D, T>(d: D) -> Result<Option<T>, D::Error>
where D: serde::Deserializer<'de>, T: Deserialize<'de> {
    Option::<T>::deserialize(d)
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct Assessments {
    models_total: u64,
    evaluations_total: u64,
    recent_models: Vec<AssessmentModel>,
    recent_evaluations: Vec<AssessmentEvaluation>,
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct AssessmentModel {
    id: u64,
    revision: u64,
    #[serde(deserialize_with = "required_nullable")]
    version: Option<String>,
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct AssessmentEvaluation {
    id: u64,
    revision: u64,
    model_id: u64,
    #[serde(deserialize_with = "required_nullable")]
    score: Option<f64>,
}

fn positive_sql_id(n: u64) -> bool { n > 0 && n <= i64::MAX as u64 }

fn assessment_version(s: &str) -> bool {
    let s = s.strip_prefix('v').or_else(|| s.strip_prefix('V')).unwrap_or(s);
    if s.len() > 35 { return false; }
    let parts: Vec<_> = s.split('.').collect();
    (1..=4).contains(&parts.len()) && parts.iter().all(|p|
        (1..=8).contains(&p.len()) && p.bytes().all(|b| b.is_ascii_digit()))
}

impl Assessments {
    fn valid(&self) -> bool {
        if self.models_total > 50_000 || self.evaluations_total > 50_000
            || (self.evaluations_total > 0 && self.models_total == 0)
            || self.recent_models.len() as u64 != self.models_total.min(8)
            || self.recent_evaluations.len() as u64 != self.evaluations_total.min(8)
            || !self.recent_models.windows(2).all(|w| w[0].id > w[1].id)
            || !self.recent_evaluations.windows(2).all(|w| w[0].id > w[1].id) {
            return false;
        }
        let mut ids = std::collections::HashSet::new();
        let mut models = std::collections::HashSet::new();
        for m in &self.recent_models {
            if !positive_sql_id(m.id) || !positive_sql_id(m.revision) || !ids.insert(m.id)
                || !m.version.as_deref().is_none_or(assessment_version) { return false; }
            models.insert(m.id);
        }
        for e in &self.recent_evaluations {
            if !positive_sql_id(e.id) || !positive_sql_id(e.revision) || !positive_sql_id(e.model_id)
                || !ids.insert(e.id) || !e.score.is_none_or(|v| v.is_finite() && v.abs() <= 1e12) {
                return false;
            }
        }
        for e in &self.recent_evaluations {
            // An omitted parent must fall below the smallest of the eight displayed model IDs.
            if !models.contains(&e.model_id) && (self.models_total <= 8
                || self.recent_models.last().is_none_or(|m| e.model_id >= m.id)
                || ids.contains(&e.model_id)) { return false; }
        }
        true
    }
}

fn assessment_detail(lang: i32, game: &str, a: &Assessments) -> String {
    let label = |us, gb, hk, tw, cn| tr(lang, us, gb, hk, tw, cn);
    let missing = label("Not recorded", "Not recorded", "未記載", "未記載", "未记录").to_string();
    let mut lines = vec![format!("{}: {}", label("Source database game ID", "Source database game ID",
        "來源資料庫遊戲 ID", "來源資料庫遊戲 ID", "来源数据库游戏 ID"), game),
        label("Selected file records only. No evaluation was run. Scores have no specified unit and are not accuracy percentages. Missing scores are not zero.",
            "Selected file records only. No evaluation was run. Scores have no specified unit and are not accuracy percentages. Missing scores are not zero.",
            "僅顯示所選檔案的記錄，未執行評估。分數未指定單位，並非準確率百分比；未記載不等於零。",
            "僅顯示所選檔案的記錄，未執行評估。分數未指定單位，並非準確率百分比；未記載不等於零。",
            "仅显示所选文件的记录，未执行评估。分数未指定单位，并非准确率百分比；未记录不等于零。").to_string(),
        format!("{}: {}", label("Models (largest 8 IDs)", "Models (largest 8 IDs)", "模型（最大 8 個 ID）",
            "模型（最大 8 個 ID）", "模型（最大 8 个 ID）"), a.models_total)];
    let revision = label("Revision", "Revision", "修訂", "修訂", "修订");
    let version = label("Version", "Version", "版本", "版本", "版本");
    for m in &a.recent_models {
        lines.push(format!("ID {} · {revision} {} · {version} {}", m.id, m.revision,
            m.version.as_deref().unwrap_or(&missing)));
    }
    lines.push(format!("{}: {}", label("Evaluations (largest 8 IDs)", "Evaluations (largest 8 IDs)",
        "評估（最大 8 個 ID）", "評估（最大 8 個 ID）", "评估（最大 8 个 ID）"), a.evaluations_total));
    let model = label("Model ID", "Model ID", "模型 ID", "模型 ID", "模型 ID");
    let score = label("Score", "Score", "分數", "分數", "分数");
    for e in &a.recent_evaluations {
        let value = e.score.and_then(serde_json::Number::from_f64).map(|n| n.to_string())
            .unwrap_or_else(|| missing.clone());
        lines.push(format!("ID {} · {revision} {} · {model} {} · {score} {value}", e.id, e.revision, e.model_id));
    }
    lines.join("\n")
}

impl Records {
    fn valid_for(&self, paths: &RecordsPaths) -> bool {
        self.inventory.as_ref().is_none_or(|i| i.valid(self.assessments.as_ref()))
            && self.assessments.as_ref().is_none_or(Assessments::valid)
            && paths.valid() && self.source == paths.source && self.destination == paths.destination
            && matches!(self.source_version, 2 | 3) && valid_game(&self.game_id)
            && self.records <= 50_000 && self.bytes <= 32 * 1024 * 1024
            && (self.records == 0 || self.bytes > 0) && digest(&self.sha256)
            && self.preview.chars().count() <= 160 && !self.preview.chars().any(char::is_control)
            && (self.ticket.is_empty() || (valid_ticket(&self.ticket)
                && !self.destination.is_empty() && self.records > 0
                && self.bytes > 0 && self.bytes <= 4 * 1024 * 1024))
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RecordsPreview { games: Vec<Game>, game_id: String, status: String, records: Records }

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RecordsFile { destination: String, bytes: u64, sha256: String }

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RecordsSaved { games: Vec<Game>, game_id: String, status: String, records: RecordsFile }

fn revoke_ready(owner: bool, queued: bool, worker: bool, video: bool, knowledge: bool, write: bool) -> bool {
    !owner && !queued && !worker && !video && !knowledge && !write
}

fn records_saved(reply: &RecordsSaved, preview: &RecordsPreview) -> bool {
    reply.status == "records_saved" && valid_games(&reply.games, &reply.game_id)
        && reply.game_id == preview.game_id && reply.records.destination == preview.records.destination
        && reply.records.bytes == preview.records.bytes && reply.records.sha256 == preview.records.sha256
}

// Explain why a preview cannot create a copy without granting a new ticket.
fn records_readonly_reason(lang: i32, r: &Records) -> slint::SharedString {
    let words = if r.records == 0 {
        ["No legacy records can be exported. Other data types are not included in JSONL.",
         "No legacy records can be exported. Other data types are not included in JSONL.",
         "沒有可匯出的舊式記錄。JSONL 不包含其他資料類型。",
         "沒有可匯出的舊式記錄。JSONL 不包含其他資料類型。",
         "没有可导出的旧式记录。JSONL 不包含其他数据类型。"]
    } else if r.bytes > 4 * 1024 * 1024 {
        ["The JSONL exceeds the 4 MiB editing limit. Select a smaller source and preview again.",
         "The JSONL exceeds the 4 MiB editing limit. Select a smaller source and preview again.",
         "JSONL 超過 4 MiB 編輯上限。請選取較小的來源並重新預覽。",
         "JSONL 超過 4 MiB 編輯上限。請選取較小的來源並重新預覽。",
         "JSONL 超过 4 MiB 编辑上限。请选择较小的来源并重新预览。"]
    } else if r.destination.is_empty() {
        ["No destination was selected. Choose a new JSONL destination and preview again.",
         "No destination was selected. Choose a new JSONL destination and preview again.",
         "尚未指定目的地。請選取新的 JSONL 目的地並重新預覽。",
         "尚未指定目的地。請選取新的 JSONL 目的地並重新預覽。",
         "尚未指定目标。请选择新的 JSONL 目标并重新预览。"]
    } else {
        ["The export did not pass the editing checks. Review the source records and destination before previewing again.",
         "The export did not pass the editing checks. Review the source records and destination before previewing again.",
         "匯出內容未通過編輯檢查。請核對來源記錄及目的地，再重新預覽。",
         "匯出內容未通過編輯檢查。請核對來源記錄及目的地，再重新預覽。",
         "导出内容未通过编辑检查。请核对来源记录及目标，再重新预览。"]
    };
    tr(lang, words[0], words[1], words[2], words[3], words[4])
}

// Record labels are shown verbatim after validation. No payload, history or
// training authorization is included in this independent JSONL copy.
fn inventory_detail(lang: i32, game: &str, inventory: Option<&Inventory>) -> String {
    let label = |us, gb, hk, tw, cn| tr(lang, us, gb, hk, tw, cn);
    let mut lines = vec![format!("{}: {}", label("Source database game ID", "Source database game ID",
        "來源資料庫遊戲 ID", "來源資料庫遊戲 ID", "来源数据库游戏 ID"), game)];
    let Some(i) = inventory else {
        lines.push(label("Inventory not provided", "Inventory not provided", "未提供資料清單",
            "未提供資料清單", "未提供数据清单").to_string());
        return lines.join("\n");
    };
    lines.push(label("Source database counts", "Source database counts", "來源資料庫數量",
        "來源資料庫數量", "来源数据库数量").to_string());
    let counts = [
        (label("Sessions", "Sessions", "場次", "場次", "场次"), i.session),
        (label("Observations", "Observations", "觀察", "觀察", "观察"), i.observation),
        (label("Actions", "Actions", "動作", "動作", "动作"), i.action),
        (label("Outcomes", "Outcomes", "結果", "結果", "结果"), i.outcome),
        (label("Annotations", "Annotations", "人工標註", "人工標註", "人工标注"), i.annotation),
        (label("Model versions", "Model versions", "模型版本", "模型版本", "模型版本"), i.model_version),
        (label("Evaluations", "Evaluations", "評估", "評估", "评估"), i.evaluation),
        (label("Samples", "Samples", "樣本", "樣本", "样本"), i.samples),
        (label("Changes", "Changes", "變更", "變更", "变更"), i.changes),
    ];
    for (name, count) in counts { lines.push(format!("{name}: {count}")); }
    lines.join("\n")
}

fn records_detail(lang: i32, r: &Records, selected_game: &str) -> slint::SharedString {
    let (version, count, bytes, dest, preview) =
        (r.source_version, r.records, r.bytes, &r.destination, &r.preview);
    let target = if dest.is_empty() { "—" } else { dest.as_str() };
    let mode = if r.ticket.is_empty() {
        tr(lang, "Read-only preview", "Read-only preview", "唯讀預覽", "唯讀預覽", "只读预览")
    } else {
        tr(lang, "Confirm to create a new file", "Confirm to create a new file",
            "確認後建立新檔", "確認後建立新檔", "确认后创建新文件")
    };
    let detail = tr(lang,
        &format!("{mode} · v{version} · {count} records · {bytes} bytes\nDestination: {target}\n{preview}\nRecords only. No full history or training authorization."),
        &format!("{mode} · v{version} · {count} records · {bytes} bytes\nDestination: {target}\n{preview}\nRecords only. No full history or training authorisation."),
        &format!("{mode} · v{version} · {count} 筆記錄 · {bytes} 位元組\n目的地：{target}\n{preview}\n僅複製記錄，不含完整歷史或訓練授權。"),
        &format!("{mode} · v{version} · {count} 筆記錄 · {bytes} 位元組\n目的地：{target}\n{preview}\n僅複製記錄，不含完整歷史或訓練授權。"),
        &format!("{mode} · v{version} · {count} 条记录 · {bytes} 字节\n目标：{target}\n{preview}\n仅复制记录，不含完整历史或训练授权。"));
    // The source database and the selected Studio game are independent identities.
    let selected_label = tr(lang, "Selected Studio game ID", "Selected Studio game ID",
        "工作室選取的遊戲 ID", "工作室選取的遊戲 ID", "工作室所选游戏 ID");
    let none = tr(lang, "None selected", "None selected", "未選取", "未選取", "未选择");
    let selected = if selected_game.is_empty() { none.as_str() } else { selected_game };
    let independence = tr(lang,
        "Only an independent JSONL copy is created on confirmation. No Studio game is changed or imported into.",
        "Only an independent JSONL copy is created on confirmation. No Studio game is changed or imported into.",
        "確認後僅建立獨立 JSONL 副本，不會變更任何工作室遊戲或將資料匯入其中。",
        "確認後僅建立獨立 JSONL 副本，不會變更任何工作室遊戲或將資料匯入其中。",
        "确认后仅创建独立 JSONL 副本，不会更改任何工作室游戏或将数据导入其中。");
    let detail = format!("{detail}\n{selected_label}: {selected}\n{independence}\n{}",
        inventory_detail(lang, &r.game_id, r.inventory.as_ref()));
    let detail = if let Some(a) = &r.assessments {
        format!("{detail}\n{}", assessment_detail(lang, &r.game_id, a))
    } else { detail };
    if r.ticket.is_empty() {
        let no_write = tr(lang, "This preview writes no files.", "This preview writes no files.",
            "此預覽不會寫入任何檔案。", "此預覽不會寫入任何檔案。", "此预览不会写入任何文件。");
        format!("{detail}\n{}\n{no_write}", records_readonly_reason(lang, r)).into()
    } else { detail.into() }
}

#[derive(Clone, PartialEq, Eq)]
struct VideoOwner { scope: (String, String), game: String }

impl VideoOwner {
    fn new(scope: Option<&(String, String)>, game: &str) -> Option<Self> {
        if !valid_game(game) { return None; }
        scope.map(|scope| Self { scope: scope.clone(), game: game.to_owned() })
    }

    fn matches(&self, scope: Option<&(String, String)>, game: &str) -> bool {
        scope == Some(&self.scope) && game == self.game.as_str()
    }
}

fn mask_draft_pending(values: [&str; 4]) -> bool {
    values.iter().any(|v| !v.is_empty())
}

fn mask_blocks_action(op: &str) -> bool {
    matches!(op, "video-review-area" | "video-predict" | "video-seek"
        | "video-play" | "video-preview" | "video-analyze" | "video-resume")
}

// OpenAI-Codex_SourceCode03: preserve the exact draft while appending one
// dropped path. This is lexical validation only; no filesystem access occurs.
fn append_batch_path(draft: &str, path: &str) -> Option<String> {
    use crate::worker::batch_video_path_key;
    let key = batch_video_path_key(path)?;
    if draft.len() > 65_536 { return None; }
    let mut keys = std::collections::HashSet::new();
    if !draft.is_empty() {
        for line in draft.split_terminator('\n') {
            let line = line.strip_suffix('\r').unwrap_or(line).trim_matches(' ');
            let line = if line.starts_with('"') || line.ends_with('"') {
                if line.len() < 2 || !line.starts_with('"') || !line.ends_with('"') { return None; }
                &line[1..line.len() - 1]
            } else { line };
            if !keys.insert(batch_video_path_key(line)?) { return None; }
        }
    }
    if keys.len() >= 16 || !keys.insert(key) { return None; }
    let separator = if draft.is_empty() || draft.ends_with('\n') { "" } else { "\n" };
    let next = format!("{draft}{separator}{path}");
    (next.len() <= 65_536).then_some(next)
}

#[derive(Clone)]
struct VideoDraft { owner: Option<VideoOwner>, values: Vec<String> }

impl VideoDraft {
    const INPUT_TIME: usize = 23;
    const VALUE_COUNT: usize = 24;

    fn input_time(&self) -> Option<&str> {
        (self.values.len() == Self::VALUE_COUNT).then(|| self.values[Self::INPUT_TIME].as_str())
    }

    fn belongs_to(&self, scope: Option<&(String, String)>, game: &str) -> bool {
        self.owner.as_ref().is_some_and(|owner| owner.matches(scope, game))
    }

    fn capture(ui: &DeskWindow, owner: Option<VideoOwner>) -> Self {
        let s = ui.global::<StudioState>();
        Self { owner, values: vec![s.get_v_video_path().to_string(), s.get_v_clip_start().to_string(),
            s.get_v_clip_end().to_string(), s.get_v_region_left().to_string(),
            s.get_v_region_top().to_string(), s.get_v_region_right().to_string(),
            s.get_v_region_bottom().to_string(), s.get_v_mask_left().to_string(),
            s.get_v_mask_top().to_string(), s.get_v_mask_right().to_string(),
            s.get_v_mask_bottom().to_string(), s.get_v_annotation_time().to_string(),
            s.get_v_annotation_label().to_string(), s.get_v_annotation_value().to_string(),
            s.get_v_configuration_name().to_string(), s.get_v_configuration_value().to_string(),
            s.get_v_catalog_query().to_string(), s.get_v_sync_source_clip().to_string(),
            s.get_v_sync_target_clip().to_string(), s.get_v_sync_source_time().to_string(),
            s.get_v_sync_target_time().to_string(), s.get_v_transfer_path().to_string(),
            s.get_v_batch_paths().to_string(), s.get_v_annotation_input_time().to_string()] }
    }

    fn restore(&self, ui: &DeskWindow) {
        let s = ui.global::<StudioState>();
        let Some(input_time) = self.input_time() else { return; };
        let v = &self.values;
        s.set_v_video_path(v[0].as_str().into()); s.set_v_clip_start(v[1].as_str().into());
        s.set_v_clip_end(v[2].as_str().into()); s.set_v_region_left(v[3].as_str().into());
        s.set_v_region_top(v[4].as_str().into()); s.set_v_region_right(v[5].as_str().into());
        s.set_v_region_bottom(v[6].as_str().into()); s.set_v_mask_left(v[7].as_str().into());
        s.set_v_mask_top(v[8].as_str().into()); s.set_v_mask_right(v[9].as_str().into());
        s.set_v_mask_bottom(v[10].as_str().into()); s.set_v_annotation_time(v[11].as_str().into());
        s.set_v_annotation_label(v[12].as_str().into()); s.set_v_annotation_value(v[13].as_str().into());
        s.set_v_configuration_name(v[14].as_str().into()); s.set_v_configuration_value(v[15].as_str().into());
        s.set_v_catalog_query(v[16].as_str().into()); s.set_v_sync_source_clip(v[17].as_str().into());
        s.set_v_sync_target_clip(v[18].as_str().into()); s.set_v_sync_source_time(v[19].as_str().into());
        s.set_v_sync_target_time(v[20].as_str().into()); s.set_v_transfer_path(v[21].as_str().into());
        s.set_v_batch_paths(v[22].as_str().into());
        s.set_v_annotation_input_time(input_time.into());
    }
}

#[derive(Clone)]
struct Command { job: Job, value: String, confirmed: bool }

#[derive(Default)]
pub(super) struct Studio {
    tab: i32,
    scope: Option<(String, String)>,
    game: String,
    target: Option<i32>,
    owner: Option<Owner>,
    queue: VecDeque<Command>,
    closing: bool,
    closing_prepared: bool,
    lost_session: bool,
    migration: Option<Migration>,
    migration_paths: Option<Paths>,
    migration_abandoned: bool,
    video_draft: Option<VideoDraft>,
    video_owner: Option<VideoOwner>,
    video_suspended: bool,
    video_write_seen: bool,
    records_paths: Option<RecordsPaths>,
    records: Option<RecordsPreview>,
    records_abandoned: bool,
    video_edit_signal: bool,
    knowledge: knowledge::KnowledgeHost,
    video: video::VideoHost,
}

impl Studio {
    pub(super) fn accepts(op: &str) -> bool {
        op == "studio-tab" || op.starts_with("studio-migration-")
            || op.starts_with("studio-records-") || op.starts_with("knowledge-")
            || op.starts_with("field-") || op.starts_with("video-")
    }

    pub(super) fn has_draft(&self) -> bool {
        self.knowledge.dirty() || self.video.dirty() || self.video_edit_signal || self.video_draft.is_some()
    }

    pub(super) fn write_pending(&self) -> bool {
        matches!(self.owner, Some(Owner::Studio(_, Job::Apply | Job::RecordsSave)))
            || self.knowledge.write_pending() || self.video.write_pending()
    }

    pub(super) fn busy(&self) -> bool {
        self.owner.is_some() || !self.queue.is_empty() || self.closing || self.target.is_some()
            || self.knowledge.busy() || self.video.busy()
    }

    pub(super) fn blocks_file_change(&self) -> bool {
        self.tab != 0 || self.has_draft() || self.records_paths.is_some()
    }

    // The shell supplies only a visible window drop. Keep the scope and
    // ownership checks here, alongside the video session state.
    pub(super) fn append_video_drop(&mut self, ui: &DeskWindow,
        scope: Option<(&str, &str)>, path: &Path) -> bool
    {
        let st = ui.global::<StudioState>();
        if self.tab != 2 || self.closing || self.busy() || self.video_draft.is_some()
            || self.migration.is_some() || self.records_paths.is_some()
            || scope.is_none() || scope != self.scope.as_ref().map(|(p, t)| (p.as_str(), t.as_str()))
            || !self.video_owner.as_ref().is_some_and(|o| o.matches(self.scope.as_ref(), &self.game))
            || !st.get_v_verified() || !st.get_v_game_selected() || st.get_v_paused()
            || st.get_v_busy() || st.get_v_review_stage() != 0 || !st.get_v_review_token().is_empty()
            || st.get_m_reviewing() || st.get_r_reviewing() || ui.global::<Desk>().get_confirming() {
            return false;
        }
        let Some(path) = path.to_str() else { return false; };
        let Some(next) = append_batch_path(st.get_v_batch_paths().as_str(), path) else { return false; };
        st.set_v_batch_paths(next.into());
        true
    }

    pub(super) fn language_changed(&mut self, ui: &DeskWindow) {
        if self.tab == 1 && !self.closing && self.scope.is_some() {
            self.knowledge.language_changed();
            self.knowledge.refresh_language_notice(ui, &self.game);
        }
        if self.tab == 2 && self.video_draft.is_some() {
            ui.global::<StudioState>().set_v_status(text(ui.global::<Desk>().get_lang(), "draft"));
        }
        if self.migration.is_some() { self.publish_migration_detail(ui); }
        if let Some(r) = &self.records {
            ui.global::<StudioState>().set_r_detail(records_detail(ui.global::<Desk>().get_lang(), &r.records, &self.game));
        }
    }

    fn publish_migration_detail(&self, ui: &DeskWindow) {
        let Some(m) = self.migration.as_ref() else { return };
        ui.global::<StudioState>().set_m_detail(migration_detail(ui.global::<Desk>().get_lang(), m));
    }

    pub(super) fn take_lost_session(&mut self) -> bool {
        std::mem::take(&mut self.lost_session)
    }

    // Called only after the shell explicitly confirms discarding local drafts.
    pub(super) fn discard_local(&mut self, ui: &DeskWindow) -> bool {
        if self.busy() { notice(ui, "busy"); return false; }
        self.knowledge.discard_local(ui);
        self.hide_video(ui);
        self.video.reset(ui);
        self.video_suspended = true;
        self.clear_records(ui);
        self.video_draft = None;
        self.video_edit_signal = false;
        if self.tab == 0 && !self.has_draft() { self.scope = None; self.game.clear(); }
        true
    }

    fn enqueue(&mut self, job: Job, value: String, confirmed: bool) {
        self.queue.push_back(Command { job, value, confirmed });
    }

    fn clear_migration(&mut self, ui: &DeskWindow) {
        self.migration = None;
        self.migration_paths = None;
        self.migration_abandoned = false;
        let st = ui.global::<StudioState>();
        st.set_m_token("".into());
        st.set_m_detail("".into());
        st.set_m_reviewing(false);
        st.set_m_busy(false);
    }

    fn pump(&mut self, ui: &DeskWindow, worker: &mut Worker) {
        if self.owner.is_some() || worker.busy() { return; }
        let Some(cmd) = self.queue.pop_front() else { return };
        let action = match cmd.job {
            Job::Games => "games", Job::Select => "select", Job::Revoke => "revoke",
            Job::Preview => "migration-preview", Job::Apply => "migration-apply",
            Job::Cancel => "migration-cancel", Job::RecordsPreview => "records-preview",
            Job::RecordsSave => "records-save", Job::RecordsCancel => "records-cancel",
        };
        let params = json!({"action": action, "value": cmd.value, "confirmed": cmd.confirmed});
        match worker.submit("workspace_studio", params) {
            Ok(id) => {
                if matches!(cmd.job, Job::Preview | Job::Apply | Job::Cancel) {
                    ui.global::<StudioState>().set_m_busy(true);
                }
                if matches!(cmd.job, Job::RecordsPreview | Job::RecordsSave | Job::RecordsCancel) {
                    ui.global::<StudioState>().set_r_busy(true);
                }
                self.owner = Some(Owner::Studio(id, cmd.job));
            }
            Err(_) => {
                self.failed_transition(ui, worker);
                if cmd.job == Job::RecordsSave { notice(ui, "write-unknown"); }
            }
        }
    }

    // Hide the Slint fields before releasing access. A suspended draft has no
    // media grant and can only be restored to its original scope and game.
    fn hide_video(&mut self, ui: &DeskWindow) {
        let st = ui.global::<StudioState>();
        // Never leave a batch draft visible under another scope or game.
        if (!st.get_v_batch_paths().is_empty() || !st.get_v_annotation_input_time().is_empty())
            && self.video_draft.is_none() {
            self.video_draft = Some(VideoDraft::capture(ui, self.video_owner.clone()));
        }
        st.set_v_batch_paths("".into());
        st.set_v_annotation_input_time("".into());
        self.video_owner = None;
        st.set_v_draft_owner("".into());
        st.set_v_can_discard_draft(false);
        st.set_v_game_selected(false);
    }

    fn suspend_video(&mut self, ui: &DeskWindow) {
        if !self.video_suspended {
            if (self.video.dirty() || self.video_edit_signal || !ui.global::<StudioState>().get_v_batch_paths().is_empty()) && self.video_draft.is_none() {
                self.video_draft = Some(VideoDraft::capture(ui, self.video_owner.clone()));
            }
            self.video_edit_signal = false;
            self.hide_video(ui);
            self.video.reset(ui);
            self.video_suspended = true;
        } else {
            self.hide_video(ui);
        }
    }

    // Retire the shared connection only after the host has joined its decoders.
    fn poll_video(&mut self, ui: &DeskWindow, worker: &mut Worker) -> bool {
        self.video_write_seen |= self.video.write_pending();
        self.video.tick(ui, worker);
        if self.video.revoke_required() {
            let uncertain = self.video_write_seen;
            self.failed_transition(ui, worker);
            if uncertain { notice(ui, "write-unknown"); }
            return false;
        }
        if !self.video.busy() { self.video_write_seen = false; }
        true
    }

    fn sync_video_owner(&mut self, ui: &DeskWindow) {
        let st = ui.global::<StudioState>();
        let active = self.tab == 2 && !self.closing && self.video_draft.is_none()
            && self.video_owner.as_ref().is_some_and(|o| o.matches(self.scope.as_ref(), &self.game));
        if active && st.get_v_verified() {
            if st.get_v_draft_owner().as_str() != self.game {
                st.set_v_draft_owner(self.game.as_str().into());
            }
            st.set_v_can_discard_draft(false);
            st.set_v_game_selected(true);
        } else if !active {
            // A restored draft is displayed only after activate has checked it.
            if self.tab == 2 && !self.closing && self.video_draft.as_ref()
                .is_some_and(|d| d.belongs_to(self.scope.as_ref(), &self.game)) {
                return;
            }
            st.set_v_draft_owner("".into());
            st.set_v_can_discard_draft(false);
            st.set_v_game_selected(false);
        } else {
            st.set_v_draft_owner("".into());
            st.set_v_can_discard_draft(false);
            st.set_v_game_selected(false);
            // A failed refresh cannot grant a visible editor.
            if !self.video.busy() { self.suspend_video(ui); }
        }
    }

    fn start_video(&mut self, ui: &DeskWindow, worker: &mut Worker) {
        let Some(owner) = VideoOwner::new(self.scope.as_ref(), &self.game) else {
            self.hide_video(ui);
            return;
        };
        self.video_owner = Some(owner);
        self.video_suspended = false;
        if self.video.handle(ui, worker, "video-refresh", "") {
            if worker.busy() { self.owner = Some(Owner::Video); }
        } else {
            self.hide_video(ui);
        }
    }

    // OpenAI-Codex_SourceCode03
    // Focus loss revokes reviews, not the workspace session or background video.
    pub(super) fn focus_lost(&mut self, ui: &DeskWindow, worker: &mut Worker) {
        self.video.focus_lost(ui);
        let job = match self.owner.as_ref() { Some(Owner::Studio(_, job)) => Some(*job), _ => None };
        // Queued commands have not reached the worker. Never submit them after blur.
        self.queue.retain(|c| !matches!(c.job, Job::Preview | Job::Apply
            | Job::RecordsPreview | Job::RecordsSave));
        if self.records_paths.is_some() { self.invalidate_records(ui); }
        match focus_review(job, self.migration.is_some()) {
            FocusReview::AbandonPreview => {
                self.migration_abandoned = true;
                let st = ui.global::<StudioState>();
                st.set_m_token("".into()); st.set_m_detail("".into()); st.set_m_reviewing(false);
            }
            FocusReview::Submitted => {
                // Keep the snapshot for the one submitted write's reply.
                let st = ui.global::<StudioState>();
                st.set_m_token("".into()); st.set_m_reviewing(false);
            }
            FocusReview::CancelTicket => {
                if !self.queue.iter().any(|c| c.job == Job::Cancel) {
                    if let Some(m) = self.migration.as_ref() {
                        let ticket = m.ticket.clone();
                        self.clear_migration(ui);
                        self.enqueue(Job::Cancel, ticket, false);
                    }
                }
            }
            FocusReview::None => {
                if job != Some(Job::Cancel) && self.migration_paths.is_some() {
                    self.clear_migration(ui);
                }
            }
        }
        self.pump(ui, worker);
    }

    fn clear_records(&mut self, ui: &DeskWindow) {
        self.records_paths = None;
        self.records = None;
        self.records_abandoned = false;
        let st = ui.global::<StudioState>();
        st.set_r_token("".into());
        st.set_r_detail("".into());
        st.set_r_busy(false);
        st.set_r_reviewing(false);
    }

    // The UI cancels on focus or mode loss, including during a pending preview.
    // A reviewed ticket also requires the UI's live reviewing flag and token.
    fn records_current(&self, ui: &DeskWindow) -> bool {
        let scope = self.scope.as_ref().map(|(p, t)| (p.as_str(), t.as_str()));
        self.records_paths.as_ref().is_some_and(|p| p.current(ui, scope, &self.game))
            && !self.records_abandoned
            && self.records.as_ref().is_none_or(|r| r.records.ticket.is_empty()
                || (ui.global::<StudioState>().get_r_reviewing()
                    && ui.global::<StudioState>().get_r_token().as_str() == r.records.ticket))
    }

    fn invalidate_records(&mut self, ui: &DeskWindow) {
        // An in-flight save is never cancelled or submitted again.
        if matches!(self.owner, Some(Owner::Studio(_, Job::RecordsSave))) {
            let st = ui.global::<StudioState>();
            st.set_r_token("".into());
            st.set_r_reviewing(false);
            return;
        }
        if matches!(self.owner, Some(Owner::Studio(_, Job::RecordsPreview))) {
            self.records_abandoned = true;
            let st = ui.global::<StudioState>();
            st.set_r_token("".into());
            st.set_r_detail("".into());
            st.set_r_reviewing(false);
            return;
        }
        let ticket = self.records.as_ref().map(|r| r.records.ticket.clone()).unwrap_or_default();
        self.clear_records(ui);
        if !ticket.is_empty() && !self.closing {
            self.enqueue(Job::RecordsCancel, ticket, false);
        }
    }

    fn handle_records(&mut self, ui: &DeskWindow, worker: &mut Worker, action: &str,
        value: &str, confirmed: bool, scope: &(String, String))
    {
        if confirmed || self.closing || self.tab != 0 || self.migration.is_some()
            || self.migration_paths.is_some() {
            notice(ui, "busy"); return;
        }
        let st = ui.global::<StudioState>();
        match action {
            "preview" if value.is_empty() && !self.busy() && self.records_paths.is_none() => {
                let paths = RecordsPaths {
                    source: st.get_r_source().to_string(), destination: st.get_r_destination().to_string(),
                    scope: scope.clone(), selected_game: self.game.clone(),
                };
                if !paths.valid() { notice(ui, "failed"); return; }
                let payload = paths.value();
                self.scope = Some(scope.clone());
                self.records_paths = Some(paths);
                st.set_r_token("".into()); st.set_r_detail("".into()); st.set_r_reviewing(false);
                self.enqueue(Job::RecordsPreview, payload, false);
            }
            "cancel" if self.records_paths.is_some() && !self.write_pending() => {
                let expected = self.records.as_ref().map(|r| r.records.ticket.as_str()).unwrap_or("");
                if value != expected { notice(ui, "failed"); return; }
                self.invalidate_records(ui);
            }
            "save" if !self.busy() && self.records_current(ui) => {
                let Some(r) = self.records.as_ref() else { notice(ui, "failed"); return; };
                if r.records.ticket.is_empty() || value != r.records.ticket {
                    notice(ui, "failed"); return;
                }
                // Consume the visible ticket before submitting the one write.
                st.set_r_token("".into()); st.set_r_reviewing(false);
                self.enqueue(Job::RecordsSave, value.into(), true);
            }
            _ => { notice(ui, "failed"); return; }
        }
        self.pump(ui, worker);
    }

    fn start_tab(&mut self, ui: &DeskWindow, tab: i32) {
        self.target = Some(tab);
        if self.tab == 2 {
            self.suspend_video(ui);
            if self.video.busy() || self.owner.is_some() {
                ui.global::<StudioState>().set_k_busy(true);
                return;
            }
        }
        if self.tab != 0 {
            self.enqueue(Job::Revoke, String::new(), false);
        } else if tab == 0 {
            self.target = None;
            return;
        } else {
            self.enqueue(Job::Games, String::new(), false);
        }
        ui.global::<StudioState>().set_k_busy(true);
    }

    fn activate(&mut self, ui: &DeskWindow, worker: &mut Worker) {
        let Some(tab) = self.target.take() else { return };
        self.tab = tab;
        let st = ui.global::<StudioState>();
        st.set_tab(tab);
        // VideoHost binds its context to the same selected game ID.
        st.set_k_game_id(self.game.as_str().into());
        self.hide_video(ui);
        st.set_k_busy(false);
        if tab == 1 {
            self.knowledge.activate(ui, worker, &self.game);
            if self.knowledge.busy() { self.owner = Some(Owner::Knowledge); }
        } else if tab == 2 {
            // Reset before restoring text, so changed callbacks cannot clear it.
            self.suspend_video(ui);
            if let Some(draft) = self.video_draft.as_ref() {
                if draft.belongs_to(self.scope.as_ref(), &self.game) {
                    st.set_v_game_selected(true);
                    st.set_v_draft_owner(self.game.as_str().into());
                    st.set_v_can_discard_draft(true);
                    draft.restore(ui);
                    self.video_suspended = false;
                    st.set_v_status(text(ui.global::<Desk>().get_lang(), "draft"));
                }
            } else {
                self.start_video(ui, worker);
            }
        }
    }

    fn result(&mut self, ui: &DeskWindow, worker: &mut Worker, job: Job, result: Value, scope: Option<(&str, &str)>) {
        match job {
            Job::Games | Job::Select | Job::Revoke => {
                let decoded = serde_json::from_value::<StudioReply>(result).ok()
                    .filter(|r| valid_control(job, r));
                let Some(reply) = decoded else { self.failed_transition(ui, worker); return };
                if job == Job::Revoke {
                    self.tab = 0;
                    ui.global::<StudioState>().set_tab(0);
                    if self.closing {
                        self.knowledge.suspend(ui);
                        self.suspend_video(ui);
                        self.closing = false;
                        self.closing_prepared = false;
                        if !self.has_draft() { self.scope = None; self.game.clear(); }
                        return;
                    }
                    self.knowledge.suspend(ui);
                    self.suspend_video(ui);
                    if self.target == Some(0) {
                        self.target = None;
                        if !self.has_draft() { self.scope = None; self.game.clear(); }
                    } else {
                        self.enqueue(Job::Games, String::new(), false);
                    }
                    return;
                }
                if self.closing { return; }
                if job == Job::Games {
                    if !reply.game_id.is_empty() {
                        self.game = reply.game_id;
                    } else if !reply.games.iter().any(|g| g.id == self.game) {
                        self.game.clear();
                    }
                    if self.game.is_empty() { self.activate(ui, worker); }
                    else { self.enqueue(Job::Select, self.game.clone(), false); }
                } else {
                    if reply.game_id != self.game { self.failed_transition(ui, worker); return; }
                    self.activate(ui, worker);
                }
            }
            Job::RecordsPreview => {
                if self.closing { self.clear_records(ui); return; }
                let decoded = serde_json::from_value::<RecordsPreview>(result).ok().filter(|r|
                    r.status == "records_preview" && valid_games(&r.games, &r.game_id)
                    && self.records_paths.as_ref().is_some_and(|p| r.records.valid_for(p)));
                let Some(reply) = decoded else { self.failed_transition(ui, worker); return; };
                if !self.records_current(ui) {
                    self.records = Some(reply);
                    self.invalidate_records(ui);
                    return;
                }
                let st = ui.global::<StudioState>();
                st.set_r_token(reply.records.ticket.as_str().into());
                st.set_r_reviewing(!reply.records.ticket.is_empty());
                st.set_r_busy(false);
                st.set_r_detail(records_detail(ui.global::<Desk>().get_lang(), &reply.records, &self.game));
                self.records = Some(reply);
            }
            Job::RecordsSave => {
                let valid = serde_json::from_value::<RecordsSaved>(result).ok()
                    .is_some_and(|r| self.records.as_ref().is_some_and(|p| records_saved(&r, p)));
                self.clear_records(ui);
                if valid { super::set_status(ui, false, |lang| text(lang, "records-saved")); }
                else { notice(ui, "write-unknown"); }
            }
            Job::RecordsCancel => {
                let valid = serde_json::from_value::<StudioReply>(result).ok()
                    .is_some_and(|r| valid_control(Job::RecordsCancel, &r));
                if valid { self.clear_records(ui); }
                else { self.failed_transition(ui, worker); }
            }
            Job::Preview => {
                let decoded = serde_json::from_value::<Preview>(result).ok().filter(|r|
                    r.status == "preview" && valid_games(&r.games, &r.game_id)
                    && self.migration_paths.as_ref().is_some_and(|p| r.migration.valid_for(p)));
                let Some(r) = decoded else { self.clear_migration(ui); notice(ui, "failed"); return };
                if self.closing { self.clear_migration(ui); return; }
                if self.migration_abandoned || !self.migration_paths.as_ref().is_some_and(|p| p.current(ui)) {
                    let ticket = r.migration.ticket;
                    self.clear_migration(ui);
                    self.enqueue(Job::Cancel, ticket, false);
                    return;
                }
                let st = ui.global::<StudioState>();
                let m = r.migration;
                st.set_m_token(m.ticket.as_str().into());
                st.set_m_busy(false);
                st.set_m_reviewing(true);
                self.migration = Some(m);
                self.publish_migration_detail(ui);
            }
            Job::Apply => {
                let valid = valid_migrated(result, self.migration.as_ref());
                let st = ui.global::<StudioState>();
                let desk = ui.global::<Desk>();
                let same_scope = scope.is_some() && scope == self.scope.as_ref()
                    .map(|(p, t)| (p.as_str(), t.as_str()));
                let can_prefill = MigrationPrefill {
                    verified: valid, same_scope, on_files: self.tab == 0 && desk.get_page() == 5,
                    clean: !self.has_draft() && !desk.get_dirty() && !desk.get_record_dirty(),
                    idle: !self.closing && self.records_paths.is_none() && self.queue.is_empty()
                        && self.target.is_none() && !st.get_r_reviewing() && !st.get_r_busy(),
                    current_paths: self.migration_paths.as_ref().is_some_and(|p| p.current(ui)),
                    empty_records: st.get_r_source().is_empty() && st.get_r_destination().is_empty()
                        && st.get_r_token().is_empty(),
                }.allowed();
                let destination = if can_prefill { self.migration.as_ref().map(|m| m.destination.clone()) } else { None };
                self.clear_migration(ui);
                if valid {
                    if let Some(path) = destination {
                        st.set_r_source(path.as_str().into());
                        super::set_status(ui, false, |lang| text(lang, "migration-records-ready"));
                    } else {
                        super::set_status(ui, false, |lang| text(lang, "migration-records-manual"));
                    }
                } else { notice(ui, "uncertain"); }
            }
            Job::Cancel => {
                let valid = serde_json::from_value::<StudioReply>(result).ok()
                    .is_some_and(|r| valid_control(Job::Cancel, &r));
                if valid { self.clear_migration(ui); }
                else { self.failed_transition(ui, worker); }
            }
        }
    }

    fn failed_transition(&mut self, ui: &DeskWindow, worker: &mut Worker) {
        // A failed control exchange cannot establish which session is live.
        // Retire it and require the Files root to be opened again.
        worker.cancel();
        if self.video.revoke_required() { let _ = self.video.engine_revoked(ui); }
        self.owner = None;
        self.video_write_seen = false;
        self.lost_session = true;
        self.knowledge.suspend(ui);
        self.suspend_video(ui);
        self.queue.clear();
        self.target = None;
        self.closing = false;
        self.closing_prepared = false;
        self.tab = 0;
        ui.global::<StudioState>().set_tab(0);
        ui.global::<StudioState>().set_v_game_selected(false);
        ui.global::<StudioState>().set_k_busy(false);
        self.clear_migration(ui);
        self.clear_records(ui);
        if !self.has_draft() { self.scope = None; self.game.clear(); }
        notice(ui, "failed");
    }

    pub(super) fn handle(&mut self, ui: &DeskWindow, worker: &mut Worker,
        scope: Option<(&str, &str)>, op: &str, value: &str, confirmed: bool) -> bool
    {
        if !Self::accepts(op) { return false; }
        let Some((path, token)) = scope else {
            self.stop(ui, worker);
            notice(ui, "scope");
            return true;
        };
        let current = (path.to_owned(), token.to_owned());
        if self.scope.as_ref().is_some_and(|s| s != &current) {
            self.stop(ui, worker);
            notice(ui, "draft");
            return true;
        }
        if let Some(action) = op.strip_prefix("studio-records-") {
            self.handle_records(ui, worker, action, value, confirmed, &current);
            return true;
        }
        if self.records_paths.is_some() {
            if self.write_pending() { notice(ui, "busy"); return true; }
            self.invalidate_records(ui);
            self.pump(ui, worker);
            notice(ui, "busy");
            return true;
        }
        if op == "studio-tab" {
            // Re-evaluate edits before a tab change even if a field event was
            // coalesced by the UI.
            if self.tab == 2 && !self.closing && self.owner.is_none() && !worker.busy() {
                if !self.poll_video(ui, worker) { return true; }
                self.video_edit_signal = !ui.global::<StudioState>().get_v_batch_paths().is_empty();
                if worker.busy() { self.owner = Some(Owner::Video); }
            }
            let target = match value { "0" => 0, "1" => 1, "2" => 2, _ => { notice(ui, "failed"); return true } };
            let resuming = self.tab == 0 && ((target == 1 && self.knowledge.dirty())
                || (target == 2 && self.video_draft.is_some()));
            let leaving_video = self.tab == 2 && target != 2 && !self.write_pending()
                && !self.closing && self.target.is_none() && self.queue.is_empty()
                && (self.owner.is_none() || matches!(self.owner, Some(Owner::Video)));
            if confirmed || (self.busy() && !leaving_video) || (self.has_draft() && !resuming) || self.migration.is_some() {
                notice(ui, if self.has_draft() { "draft" } else { "busy" });
                return true;
            }
            if target == self.tab { return true; }
            self.scope = Some(current);
            self.start_tab(ui, target);
            self.pump(ui, worker);
            return true;
        }
        if let Some(action) = op.strip_prefix("studio-migration-") {
            if self.tab != 0 || self.busy() || self.has_draft() || confirmed { notice(ui, "busy"); return true; }
            self.scope = Some(current);
            let st = ui.global::<StudioState>();
            match action {
                "preview" if value.is_empty() && self.migration.is_none() => {
                    let paths = Paths { source: st.get_m_source().to_string(), backup: st.get_m_backup().to_string(),
                        destination: st.get_m_destination().to_string() };
                    if !paths.valid() { notice(ui, "failed"); return true; }
                    let payload = paths.value();
                    self.migration_paths = Some(paths);
                    self.enqueue(Job::Preview, payload, false);
                }
                "apply" | "cancel" => {
                    let Some(m) = self.migration.as_ref() else { notice(ui, "failed"); return true };
                    if value != m.ticket || value != st.get_m_token().as_str() {
                        notice(ui, "failed"); return true;
                    }
                    let unchanged = self.migration_paths.as_ref().is_some_and(|p| p.current(ui));
                    if action == "apply" && unchanged {
                        self.enqueue(Job::Apply, value.into(), true);
                    } else {
                        self.enqueue(Job::Cancel, value.into(), false);
                    }
                    // A ticket is single use as soon as it is submitted.
                    st.set_m_token("".into());
                    st.set_m_reviewing(false);
                }
                _ => { notice(ui, "failed"); return true; }
            }
            self.pump(ui, worker);
            return true;
        }
        if self.closing || !self.queue.is_empty() || matches!(self.owner, Some(Owner::Studio(..) | Owner::Drain)) {
            notice(ui, "busy"); return true;
        }
        if op.starts_with("video-") {
            let st = ui.global::<StudioState>();
            let mask_pending = mask_draft_pending([st.get_v_mask_left().as_str(),
                st.get_v_mask_top().as_str(), st.get_v_mask_right().as_str(), st.get_v_mask_bottom().as_str()]);
            if mask_pending && op == "video-draft-changed" {
                st.set_v_has_preview(false);
                st.set_v_preview(slint::Image::default());
                st.set_v_prediction_current(false);
            }
            if mask_pending && (mask_blocks_action(op)
                || (op == "video-confirm-review" && st.get_v_review_kind().as_str() == "area")) {
                st.set_v_status(tr(ui.global::<Desk>().get_lang(),
                    "Add the mask or clear the mask fields before reviewing or analyzing.",
                    "Add the mask or clear the mask fields before reviewing or analysing.",
                    "請先新增遮罩或清空遮罩欄，再進行審閱或分析。",
                    "請先新增遮罩或清空遮罩欄，再進行檢視或分析。",
                    "请先添加遮罩或清空遮罩字段，再进行审阅或分析。"));
                return true;
            }
            if op == "video-draft-changed" {
                if self.tab == 2 && value.is_empty() && !confirmed && !self.closing {
                    self.video_edit_signal = true;
                    if self.owner.is_none() && !worker.busy() {
                        if !self.poll_video(ui, worker) { return true; }
                        self.video_edit_signal = !ui.global::<StudioState>().get_v_batch_paths().is_empty();
                        if worker.busy() { self.owner = Some(Owner::Video); }
                    }
                }
                return true;
            }
            if op == "video-discard-draft" && self.tab == 2 && value.is_empty()
                && self.video_draft.as_ref().is_some_and(|d| d.belongs_to(self.scope.as_ref(), &self.game))
                && !self.busy() && !confirmed {
                self.hide_video(ui);
                self.video.reset(ui);
                self.video_suspended = true;
                self.video_draft = None;
                self.start_video(ui, worker);
                return true;
            }
            if self.tab != 2 || self.game.is_empty() || self.video_draft.is_some() || confirmed
                || (self.owner.is_some() && !matches!(self.owner, Some(Owner::Video))) {
                notice(ui, "scope"); return true;
            }
            let handled = self.video.handle(ui, worker, op, value);
            if handled && worker.busy() { self.owner = Some(Owner::Video); }
            return handled;
        }
        if self.tab != 1 || confirmed
            || (self.owner.is_some() && !matches!(self.owner, Some(Owner::Knowledge))) {
            notice(ui, "busy"); return true;
        }
        let handled = self.knowledge.handle(ui, worker, op, value);
        let retired = self.knowledge.take_retire();
        let failed = self.knowledge.take_failure();
        if retired || failed.is_some() {
            self.failed_transition(ui, worker);
            if retired { notice(ui, "draft-discarded"); }
            else if failed == Some(true) { notice(ui, "write-unknown"); }
            return handled;
        }
        if self.knowledge.busy() && worker.busy() { self.owner = Some(Owner::Knowledge); }
        handled
    }

    // Return true only when this coordinator owned the worker at entry.
    pub(super) fn tick(&mut self, ui: &DeskWindow, worker: &mut Worker,
        scope: Option<(&str, &str)>) -> bool {
        if self.records_paths.is_some() && !self.write_pending() {
            if scope != self.scope.as_ref().map(|(p, t)| (p.as_str(), t.as_str()))
                || ui.global::<Desk>().get_page() != 5 {
                self.stop(ui, worker);
            } else if !self.records_current(ui) {
                self.invalidate_records(ui);
            }
        }
        let owned = self.owner.is_some() || !self.queue.is_empty() || self.closing || self.target.is_some()
            || self.knowledge.busy() || self.video.busy();
        if !owned || (self.owner.is_none() && worker.busy()) { return false; }
        match self.owner.take() {
            Some(Owner::Studio(id, job)) => {
                let Some(reply) = worker.poll() else {
                    self.owner = Some(Owner::Studio(id, job)); return true;
                };
                if reply.id != id || reply.frame_rgb.is_some() {
                    self.failed_transition(ui, worker);
                    if job == Job::RecordsSave { notice(ui, "write-unknown"); }
                    else if job == Job::Apply { notice(ui, "uncertain"); }
                    return true;
                }
                match reply.result {
                    Ok(value) => self.result(ui, worker, job, value, scope),
                    Err(_) => {
                        if job == Job::Apply { self.clear_migration(ui); notice(ui, "uncertain"); }
                        else if job == Job::RecordsSave {
                            self.failed_transition(ui, worker);
                            notice(ui, "write-unknown");
                        } else { self.failed_transition(ui, worker); }
                    }
                }
            }
            Some(Owner::Knowledge) => {
                self.knowledge.tick(ui, worker, self.closing);
                if let Some(write) = self.knowledge.take_failure() {
                    self.failed_transition(ui, worker);
                    if write { notice(ui, "write-unknown"); }
                    return true;
                }
                if worker.busy() { self.owner = Some(Owner::Knowledge); }
                if !worker.busy() && !self.knowledge.busy() {
                    let game = self.knowledge.game_id();
                    if game.is_empty() || valid_game(&game) { self.game = game; }
                    self.sync_video_owner(ui);
                }
            }
            Some(Owner::Video) => {
                if !self.poll_video(ui, worker) { return true; }
                self.video_edit_signal = !ui.global::<StudioState>().get_v_batch_paths().is_empty();
                if worker.busy() {
                    self.owner = Some(Owner::Video);
                } else if self.closing {
                    // Closing preparation waits for any submitted write.
                    if !self.write_pending() { self.suspend_video(ui); }
                } else {
                    self.sync_video_owner(ui);
                }
            }
            Some(Owner::Drain) => {
                if worker.poll().is_none() && worker.busy() {
                    self.owner = Some(Owner::Drain); return true;
                }
            }
            None => {
                if !worker.busy() && self.video.busy() {
                    if !self.poll_video(ui, worker) { return true; }
                    if worker.busy() { self.owner = Some(Owner::Video); }
                    self.sync_video_owner(ui);
                } else if !worker.busy() && self.tab == 1 && self.knowledge.busy() {
                    self.knowledge.tick(ui, worker, self.closing);
                    if let Some(write) = self.knowledge.take_failure() {
                        self.failed_transition(ui, worker);
                        if write { notice(ui, "write-unknown"); }
                        return true;
                    }
                    if worker.busy() { self.owner = Some(Owner::Knowledge); }
                }
            }
        }
        if self.closing && !self.closing_prepared && !self.write_pending() {
            self.knowledge.suspend(ui);
            self.suspend_video(ui);
            self.closing_prepared = true;
        }
        // Revoke only after decoder joins, release requests and submitted writes.
        let ready = revoke_ready(self.owner.is_some(), !self.queue.is_empty(), worker.busy(),
            self.video.busy(), self.knowledge.busy(), self.write_pending());
        if ready && ((!self.closing && self.tab == 2 && self.target.is_some())
            || (self.closing && self.closing_prepared)) {
            self.enqueue(Job::Revoke, String::new(), false);
        }
        self.pump(ui, worker);
        true
    }

    // Revocation is immediate at the UI boundary. Submitted writes drain first.
    pub(super) fn stop(&mut self, ui: &DeskWindow, worker: &mut Worker) {
        if self.closing { return; }
        if self.tab == 0 && self.target.is_none() && self.owner.is_none()
            && self.queue.is_empty() && self.migration.is_none()
            && self.records_paths.is_none() && !self.closing { return; }
        self.closing = true;
        self.target = None;
        self.queue.clear();
        if matches!(self.owner, Some(Owner::Studio(_, Job::RecordsSave))) {
            self.invalidate_records(ui);
        } else {
            self.clear_records(ui);
        }
        if !matches!(self.owner, Some(Owner::Studio(_, Job::Apply))) { self.clear_migration(ui); }
        if (self.video.dirty() || self.video_edit_signal || !ui.global::<StudioState>().get_v_batch_paths().is_empty()) && self.video_draft.is_none() {
            self.video_draft = Some(VideoDraft::capture(ui, self.video_owner.clone()));
        }
        self.video_edit_signal = false;
        self.hide_video(ui);
        if !self.write_pending() {
            self.knowledge.suspend(ui);
            self.suspend_video(ui);
            self.closing_prepared = true;
            if matches!(self.owner, Some(Owner::Video) | Some(Owner::Studio(_, Job::Revoke)))
                && worker.busy() {
                // Drain the video request or the already submitted revocation.
            } else {
                if self.owner.is_some() && worker.busy() {
                    worker.cancel();
                    self.lost_session = true;
                }
                self.owner = if worker.busy() { Some(Owner::Drain) } else { None };
            }
        }
        if self.closing_prepared && revoke_ready(self.owner.is_some(), !self.queue.is_empty(),
            worker.busy(), self.video.busy(), self.knowledge.busy(), self.write_pending()) {
            self.tab = 0;
            ui.global::<StudioState>().set_tab(0);
            self.enqueue(Job::Revoke, String::new(), false);
            self.pump(ui, worker);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn inventory_is_optional_but_present_values_are_strict_and_consistent() {
        let source = if cfg!(windows) { r"C:\game\old.sqlite3" } else { "/game/old.sqlite3" };
        let paths = RecordsPaths { source: source.into(), destination: String::new(),
            scope: ("root".into(), "token".into()), selected_game: "c".repeat(32) };
        let base = json!({"source": source, "destination": "", "source_version": 2,
            "game_id": "a".repeat(32), "records": 7, "bytes": 80, "sha256": "b".repeat(64),
            "preview": "", "ticket": ""});
        let counts = json!({"session": 1, "observation": 2, "action": 3, "outcome": 4,
            "annotation": 5, "model_version": 1, "evaluation": 1, "samples": 0, "changes": 12});
        let assessments = json!({"models_total": 1, "evaluations_total": 1,
            "recent_models": [{"id": 1, "revision": 1, "version": null}],
            "recent_evaluations": [{"id": 2, "revision": 1, "model_id": 1, "score": null}]});
        let legacy: Records = serde_json::from_value(base.clone()).unwrap();
        assert!(legacy.valid_for(&paths));
        assert!(inventory_detail(0, &legacy.game_id, None).contains("Inventory not provided"));
        let mut full = base.clone();
        full["inventory"] = counts.clone();
        full["assessments"] = assessments;
        let parsed: Records = serde_json::from_value(full.clone()).unwrap();
        assert!(parsed.valid_for(&paths));
        for (lang, label) in [(0, "Samples: 0"), (1, "Samples: 0"), (2, "樣本: 0"),
            (3, "樣本: 0"), (4, "样本: 0")] {
            let detail = records_detail(lang, &parsed, &paths.selected_game).to_string();
            assert!(detail.contains(label) && detail.contains(&parsed.game_id));
            assert!(detail.contains(&paths.selected_game));
        }
        let keys = ["session", "observation", "action", "outcome", "annotation",
            "model_version", "evaluation", "samples", "changes"];
        for key in keys {
            let mut missing = full.clone();
            missing["inventory"].as_object_mut().unwrap().remove(key);
            assert!(serde_json::from_value::<Records>(missing).is_err());
            for value in [Value::Null, json!(true), json!(1.0), json!(-1), json!("1")] {
                let mut bad = full.clone(); bad["inventory"][key] = value;
                assert!(serde_json::from_value::<Records>(bad).is_err());
            }
        }
        for (key, value) in [("session", json!(u64::MAX)), ("samples", json!(50_001)),
            ("changes", json!(200_001)), ("model_version", json!(2)), ("evaluation", json!(2)),
            ("extra", json!(0))] {
            let mut bad = full.clone(); bad["inventory"][key] = value;
            assert!(serde_json::from_value::<Records>(bad).ok().is_none_or(|r| !r.valid_for(&paths)));
        }
        full["inventory"] = Value::Null;
        assert!(serde_json::from_value::<Records>(full).is_err());
        let mut boundary = counts;
        boundary["session"] = json!(49_984);
        boundary["samples"] = json!(50_000);
        boundary["changes"] = json!(200_000);
        assert!(serde_json::from_value::<Inventory>(boundary.clone()).unwrap().valid(None));
        boundary["session"] = json!(49_985);
        assert!(!serde_json::from_value::<Inventory>(boundary).unwrap().valid(None));
    }

    #[test]
    fn migration_prefill_requires_every_guard() {
        let ready = MigrationPrefill { verified: true, same_scope: true, on_files: true,
            clean: true, idle: true, current_paths: true, empty_records: true };
        assert!(ready.allowed());
        for blocked in [
            MigrationPrefill { verified: false, ..ready },
            MigrationPrefill { same_scope: false, ..ready },
            MigrationPrefill { on_files: false, ..ready },
            MigrationPrefill { clean: false, ..ready },
            MigrationPrefill { idle: false, ..ready },
            MigrationPrefill { current_paths: false, ..ready },
            MigrationPrefill { empty_records: false, ..ready },
        ] { assert!(!blocked.allowed()); }
    }

    fn migration_fixture() -> (Paths, Value) {
        let paths = if cfg!(windows) {
            Paths { source: r"C:\game\source.sqlite3".into(), backup: r"C:\game\backup.sqlite3".into(),
                destination: r"C:\game\copy.sqlite3".into() }
        } else {
            Paths { source: "/game/source.sqlite3".into(), backup: "/game/backup.sqlite3".into(),
                destination: "/game/copy.sqlite3".into() }
        };
        let value = json!({"ticket": "b".repeat(32), "source": paths.source, "backup": paths.backup,
            "destination": paths.destination, "bytes": 123, "records": 4,
            "game_id": "a".repeat(32), "source_version": 1, "target_version": 3});
        (paths, value)
    }

    #[test]
    fn migration_preview_requires_exact_versions_and_bound_paths() {
        let (paths, value) = migration_fixture();
        for source in [1, 2] {
            let mut v = value.clone();
            v["source_version"] = json!(source);
            let m: Migration = serde_json::from_value(v).unwrap();
            assert!(m.valid_for(&paths));
            for lang in 0..5 {
                let detail = migration_detail(lang, &m).to_string();
                assert!(detail.contains(&format!("v{source} → v3")));
                assert!(detail.contains(&paths.destination));
                assert!(detail.contains("123") && detail.contains('4'));
            }
        }
        for key in ["source_version", "target_version"] {
            for bad in [json!(true), json!(1.0), json!("1"), Value::Null, json!(-1), json!(256)] {
                let mut v = value.clone();
                v[key] = bad;
                assert!(serde_json::from_value::<Migration>(v).is_err());
            }
            let mut v = value.clone();
            v.as_object_mut().unwrap().remove(key);
            assert!(serde_json::from_value::<Migration>(v).is_err());
        }
        for (key, bad) in [
            ("source_version", json!(0)), ("source_version", json!(3)),
            ("target_version", json!(2)), ("target_version", json!(4)),
            ("game_id", json!("card.v1")), ("ticket", json!("")),
            ("ticket", json!("bad\nvalue")), ("bytes", json!(0)),
            ("destination", json!("another.sqlite3")), ("extra", json!(true)),
        ] {
            let mut v = value.clone();
            v[key] = bad;
            assert!(serde_json::from_value::<Migration>(v).ok().is_none_or(|m| !m.valid_for(&paths)));
        }
    }

    #[test]
    fn control_replies_require_the_status_for_the_requested_job() {
        let game = "a".repeat(32);
        for (job, status) in [(Job::Games, "ready"), (Job::Select, "ready"),
                              (Job::Revoke, "revoked"), (Job::Cancel, "cancelled")] {
            let value = json!({"games": [{"id": game, "name": "Game"}],
                "game_id": game, "status": status});
            let reply: StudioReply = serde_json::from_value(value.clone()).unwrap();
            assert!(valid_control(job, &reply));
            for wrong in ["ready", "revoked", "cancelled", "dirty", "unknown"] {
                if wrong == status { continue; }
                let mut bad = value.clone();
                bad["status"] = json!(wrong);
                let reply: StudioReply = serde_json::from_value(bad).unwrap();
                assert!(!valid_control(job, &reply));
            }
            let mut bad = value;
            bad["game_id"] = json!("not-a-game");
            let reply: StudioReply = serde_json::from_value(bad).unwrap();
            assert!(!valid_control(job, &reply));
        }
    }

    #[test]
    fn migration_success_reply_matches_nested_python_shape() {
        let (_, value) = migration_fixture();
        let m: Migration = serde_json::from_value(value.clone()).unwrap();
        // The selected game may be empty or differ from the migrated file's ID.
        let selected = "c".repeat(32);
        let file = json!({"game_id": value["game_id"], "backup": value["backup"],
            "destination": value["destination"]});
        let reply = json!({"games": [{"id": selected, "name": "Selected"}],
            "game_id": selected, "status": "migrated", "migration": file});
        assert!(valid_migrated(reply.clone(), Some(&m)));
        let mut no_selection = reply.clone();
        no_selection["game_id"] = json!("");
        assert!(valid_migrated(no_selection, Some(&m)));
        assert!(!valid_migrated(reply.clone(), None));
        for status in ["ready", "dirty", "cancelled", "migration_incomplete", "unknown"] {
            let mut bad = reply.clone();
            bad["status"] = json!(status);
            assert!(!valid_migrated(bad, Some(&m)));
        }
        for key in ["game_id", "backup", "destination"] {
            let mut bad = reply.clone();
            bad["migration"][key] = json!("wrong");
            assert!(!valid_migrated(bad, Some(&m)));
        }
        let mut flat = file;
        flat["status"] = json!("migrated");
        assert!(!valid_migrated(flat, Some(&m)));
        let mut extra = reply.clone();
        extra["migration"]["extra"] = json!(true);
        assert!(!valid_migrated(extra, Some(&m)));
        let mut bad_selection = reply;
        bad_selection["game_id"] = json!("not-registered");
        assert!(!valid_migrated(bad_selection, Some(&m)));
    }

    #[test]
    fn focus_loss_abandons_preview_but_preserves_submitted_write() {
        assert_eq!(focus_review(Some(Job::Preview), false), FocusReview::AbandonPreview);
        assert_eq!(focus_review(None, true), FocusReview::CancelTicket);
        assert_eq!(focus_review(Some(Job::Apply), true), FocusReview::Submitted);
        assert_eq!(focus_review(Some(Job::Cancel), true), FocusReview::None);
        assert_eq!(focus_review(None, false), FocusReview::None);
    }

    #[test]
    fn studio_revocation_waits_for_all_local_and_submitted_work() {
        assert!(revoke_ready(false, false, false, false, false, false));
        for busy in 0..6 {
            let mut flags = [false; 6];
            flags[busy] = true;
            assert!(!revoke_ready(flags[0], flags[1], flags[2], flags[3], flags[4], flags[5]));
        }
    }


    #[test]
    fn assessments_validate_exact_wire_and_legacy_absence() {
        let source = if cfg!(windows) { r"C:\game\old.sqlite3" } else { "/game/old.sqlite3" };
        let destination = if cfg!(windows) { r"C:\game\copy.jsonl" } else { "/game/copy.jsonl" };
        let game = "a".repeat(32);
        let record = json!({"source":source,"destination":destination,"source_version":3,
            "game_id":game,"records":2,"bytes":12,"sha256":"b".repeat(64),
            "preview":"自訂 label","ticket":""});
        let paths = RecordsPaths { source: source.into(), destination: destination.into(),
            scope: ("root".into(), "token".into()), selected_game: String::new() };
        let legacy: Records = serde_json::from_value(record.clone()).unwrap();
        assert!(legacy.assessments.is_none() && legacy.valid_for(&paths));
        let a = json!({"models_total":1,"evaluations_total":2,
            "recent_models":[{"id":1,"revision":1,"version":"v1.2.3"}],
            "recent_evaluations":[{"id":4,"revision":2,"model_id":1,"score":0},
                                  {"id":3,"revision":1,"model_id":1,"score":null}]});
        let mut full = record.clone(); full["assessments"] = a.clone();
        let parsed: Records = serde_json::from_value(full.clone()).unwrap();
        assert!(parsed.valid_for(&paths));
        for lang in 0..5 {
            let detail = records_detail(lang, &parsed, &paths.selected_game).to_string();
            assert!(detail.contains(&game) && detail.contains("自訂 label") && detail.contains("v1.2.3"));
            assert!(detail.contains("ID 4") && detail.contains("ID 3") && detail.contains("ID 1"));
            let missing = ["Not recorded", "Not recorded", "未記載", "未記載", "未记录"][lang as usize];
            assert!(detail.contains(missing));
            assert!(!detail.contains("0%"));
        }
        assert!(assessment_detail(0, &game, parsed.assessments.as_ref().unwrap()).contains("Score 0.0"));
        for (pointer, value) in [
            ("/models_total", json!(50001)), ("/evaluations_total", json!(0)),
            ("/recent_models/0/id", json!(0)), ("/recent_models/0/revision", json!(9223372036854775808u64)),
            ("/recent_models/0/version", json!("v1.2-beta")),
            ("/recent_evaluations/0/id", json!(1)), ("/recent_evaluations/0/model_id", json!(9)),
            ("/recent_evaluations/0/score", json!(true)),
            ("/recent_evaluations/0/score", json!(1000000000001u64)),
            ("/recent_evaluations/1/id", json!(4)),
        ] {
            let mut bad = a.clone(); *bad.pointer_mut(pointer).unwrap() = value;
            assert!(serde_json::from_value::<Assessments>(bad).ok().is_none_or(|v| !v.valid()), "{pointer}");
        }
        for (array, field) in [("recent_models", "version"), ("recent_evaluations", "score")] {
            let mut bad = a.clone();
            bad[array][0].as_object_mut().unwrap().remove(field);
            assert!(serde_json::from_value::<Assessments>(bad).is_err());
        }
        full["assessments"] = Value::Null;
        assert!(serde_json::from_value::<Records>(full).is_err());
        let mut extra = a.clone(); extra["payload"] = json!("private");
        assert!(serde_json::from_value::<Assessments>(extra).is_err());
        let mut older = a;
        older["models_total"] = json!(9);
        older["recent_models"] = json!((10..18).rev().map(|id|
            json!({"id":id,"revision":1,"version":null})).collect::<Vec<_>>());
        assert!(serde_json::from_value::<Assessments>(older.clone()).unwrap().valid());
        older["recent_evaluations"][0]["model_id"] = json!(18);
        assert!(!serde_json::from_value::<Assessments>(older).unwrap().valid());
        for s in ["1", "V12345678.1.2.3", "v0.0"] { assert!(assessment_version(s)); }
        for s in ["", "v", "1.", "1.2.3.4.5", "123456789", " 1", "１"] { assert!(!assessment_version(s)); }
    }


    #[test]
    fn records_preview_and_save_require_exact_bound_metadata() {
        let source = if cfg!(windows) { r"C:\game\old.sqlite3" } else { "/game/old.sqlite3" };
        let destination = if cfg!(windows) { r"C:\game\copy.jsonl" } else { "/game/copy.jsonl" };
        let game = "a".repeat(32);
        let paths = RecordsPaths { source: source.into(), destination: destination.into(),
            scope: ("root".into(), "token".into()), selected_game: String::new() };
        let record = json!({"source":source,"destination":destination,"source_version":2,
            "game_id":game,"records":2,"bytes":12,"sha256":"b".repeat(64),
            "preview":"card: Example","ticket":"c".repeat(32)});
        let outer = json!({"games":[],"game_id":"","status":"records_preview","records":record});
        let preview: RecordsPreview = serde_json::from_value(outer.clone()).unwrap();
        assert!(preview.records.valid_for(&paths));
        assert!(valid_games(&preview.games, &preview.game_id));
        for (key, value) in [("source", json!("other")), ("destination", json!("other")),
            ("source_version", json!(1)), ("game_id", json!("bad")), ("records", json!(0)),
            ("bytes", json!(4_194_305)), ("sha256", json!("bad")),
            ("preview", json!("bad\nlabel")), ("ticket", json!("bad"))] {
            let mut bad = outer.clone(); bad["records"][key] = value;
            assert!(serde_json::from_value::<RecordsPreview>(bad).ok()
                .is_none_or(|r| !r.records.valid_for(&paths)));
        }
        let mut readonly = outer.clone();
        readonly["records"]["destination"] = json!("");
        readonly["records"]["ticket"] = json!("");
        let read: RecordsPreview = serde_json::from_value(readonly).unwrap();
        let read_paths = RecordsPaths { destination: String::new(), ..paths.clone() };
        assert!(read.records.valid_for(&read_paths));
        let saved = json!({"games":[],"game_id":"","status":"records_saved",
            "records":{"destination":destination,"bytes":12,"sha256":"b".repeat(64)}});
        let reply: RecordsSaved = serde_json::from_value(saved.clone()).unwrap();
        assert!(records_saved(&reply, &preview));
        for (key, value) in [("destination", json!("other")), ("bytes", json!(13)), ("sha256", json!("c".repeat(64)))] {
            let mut bad = saved.clone(); bad["records"][key] = value;
            let reply: RecordsSaved = serde_json::from_value(bad).unwrap();
            assert!(!records_saved(&reply, &preview));
        }
        for lang in 0..5 {
            let detail = records_detail(lang, &preview.records, "").to_string();
            assert!(detail.contains(destination) && detail.contains("card: Example"));
        }
        assert!(!jsonl_path("../copy.jsonl"));
    }

    #[test]
    fn records_preview_distinguishes_source_and_studio_game() {
        let source_game = "a".repeat(32);
        let selected_game = "c".repeat(32);
        let record: Records = serde_json::from_value(json!({
            "source": "source.sqlite3", "destination": "", "source_version": 3,
            "game_id": source_game, "records": 0, "bytes": 0, "sha256": "b".repeat(64),
            "preview": "", "ticket": "",
            "inventory": {"session": 1, "observation": 0, "action": 0, "outcome": 0,
                "annotation": 0, "model_version": 0, "evaluation": 0, "samples": 0, "changes": 1}
        })).unwrap();
        let labels = [
            ("Source database game ID", "Selected Studio game ID", "No Studio game is changed",
                "No legacy records can be exported", "None selected"),
            ("Source database game ID", "Selected Studio game ID", "No Studio game is changed",
                "No legacy records can be exported", "None selected"),
            ("來源資料庫遊戲 ID", "工作室選取的遊戲 ID", "不會變更任何工作室遊戲",
                "沒有可匯出的舊式記錄", "未選取"),
            ("來源資料庫遊戲 ID", "工作室選取的遊戲 ID", "不會變更任何工作室遊戲",
                "沒有可匯出的舊式記錄", "未選取"),
            ("来源数据库游戏 ID", "工作室所选游戏 ID", "不会更改任何工作室游戏",
                "没有可导出的旧式记录", "未选择"),
        ];
        for (lang, (source, selected, independent, empty, none)) in labels.into_iter().enumerate() {
            let detail = records_detail(lang as i32, &record, &selected_game).to_string();
            assert!(detail.contains(source) && detail.contains(&source_game));
            assert!(detail.contains(selected) && detail.contains(&selected_game));
            assert!(detail.contains(independent) && detail.contains(empty));
            let unselected = records_detail(lang as i32, &record, "").to_string();
            assert!(unselected.contains(none) && !unselected.contains(&selected_game));
        }
    }

    #[test]
    fn records_details_explain_readonly_without_changing_user_text() {
        let record = Records {
            source: "source.sqlite3".into(), destination: "new.jsonl".into(),
            source_version: 3, game_id: "a".repeat(32), records: 2, bytes: 12,
            sha256: "b".repeat(64), preview: "自訂 label · kind".into(), ticket: String::new(),
            assessments: None,
            inventory: None,
        };
        let empty = Records { records: 0, bytes: 0, ..record.clone() };
        let large = Records { bytes: 4 * 1024 * 1024 + 1, ..record.clone() };
        let no_dest = Records { destination: String::new(), ..record.clone() };
        let writable = Records { ticket: "c".repeat(32), ..record.clone() };
        let expected = [
            ["No legacy records", "4 MiB", "No destination", "editing checks", "writes no files", "Confirm to create a new file"],
            ["No legacy records", "4 MiB", "No destination", "editing checks", "writes no files", "Confirm to create a new file"],
            ["沒有可匯出的舊式記錄", "4 MiB", "尚未指定目的地", "未通過編輯檢查", "不會寫入", "確認後建立新檔"],
            ["沒有可匯出的舊式記錄", "4 MiB", "尚未指定目的地", "未通過編輯檢查", "不會寫入", "確認後建立新檔"],
            ["没有可导出的旧式记录", "4 MiB", "尚未指定目标", "未通过编辑检查", "不会写入", "确认后创建新文件"],
        ];
        for lang in 0..5 {
            for (index, r) in [&empty, &large, &no_dest, &record].iter().enumerate() {
                let detail = records_detail(lang, r, "").to_string();
                assert!(detail.contains(expected[lang as usize][index]));
                assert!(detail.contains(expected[lang as usize][4]));
                assert!(detail.contains(r.preview.as_str()));
                if !r.destination.is_empty() { assert!(detail.contains(r.destination.as_str())); }
            }
            let success = records_detail(lang, &writable, "").to_string();
            assert!(success.contains(expected[lang as usize][5]) && success.contains(record.preview.as_str()));
            assert!(!success.contains(expected[lang as usize][4]));
        }
    }

    #[test]
    fn batch_drop_and_mask_guards_are_lexical() {
        let path = |i: usize| {
            if cfg!(windows) { format!(r"C:\Videos\clip{i}.mp4") }
            else { format!("/videos/clip{i}.mp4") }
        };
        let first = path(0);
        let quoted = format!("\"{first}\"\n");
        let next = append_batch_path(&quoted, &path(1)).unwrap();
        assert_eq!(next, format!("{quoted}{}", path(1)));
        assert!(append_batch_path(&next, &first).is_none());
        assert!(append_batch_path(&next, "../other.mp4").is_none());
        assert!(append_batch_path(&next, &format!("{}\n", path(2))).is_none());
        let full = (0..16).map(path).collect::<Vec<_>>().join("\n");
        assert!(append_batch_path(&full, &path(16)).is_none());
        assert!(!mask_draft_pending(["", "", "", ""]));
        for i in 0..4 {
            let mut fields = [""; 4]; fields[i] = " ";
            assert!(mask_draft_pending(fields));
        }
        for op in ["video-review-area", "video-predict", "video-seek", "video-analyze", "video-resume"] {
            assert!(mask_blocks_action(op));
        }
        for op in ["video-add-mask", "video-remove-mask", "video-pause", "video-cancel-job"] {
            assert!(!mask_blocks_action(op));
        }
    }

    #[test]
    fn video_draft_keeps_input_time_after_batch_paths() {
        let draft = VideoDraft { owner: None, values: (0..24).map(|i| i.to_string()).collect() };
        assert_eq!(draft.values[22], "22");
        assert_eq!(draft.input_time(), Some("23"));
        let mut incomplete = draft.clone();
        incomplete.values.pop();
        assert_eq!(incomplete.input_time(), None);
        incomplete.values.extend(["23".into(), "extra".into()]);
        assert_eq!(incomplete.input_time(), None);
    }

    #[test]
    fn suspended_video_draft_is_bound_to_scope_and_game() {
        let scope = ("root-a".to_owned(), "token-a".to_owned());
        let game = "a".repeat(32);
        let owner = VideoOwner::new(Some(&scope), &game).unwrap();
        let draft = VideoDraft { owner: Some(owner), values: vec!["draft".into()] };
        assert!(draft.belongs_to(Some(&scope), &game));
        assert!(!draft.belongs_to(None, &game));
        assert!(!draft.belongs_to(Some(&scope), ""));
        assert!(!draft.belongs_to(Some(&scope), &"b".repeat(32)));
        assert!(!draft.belongs_to(Some(&("root-b".into(), "token-a".into())), &game));
        assert!(!draft.belongs_to(Some(&("root-a".into(), "token-b".into())), &game));
        let unbound = VideoDraft { owner: None, values: vec!["retained".into()] };
        assert!(!unbound.belongs_to(Some(&scope), &game));
        assert_eq!(unbound.values[0], "retained");
        assert!(VideoOwner::new(Some(&scope), "invalid").is_none());
    }

    #[test]
    fn migration_requires_distinct_absolute_sqlite_paths() {
        assert!(valid_game(&"a".repeat(32)));
        assert!(!valid_game("card.v1"));
        let p = Paths { source: "relative.sqlite3".into(), backup: "a".into(), destination: "b".into() };
        assert!(!p.valid());
        assert!(!sqlite_path("../data.sqlite3"));
        assert!(!sqlite_path("/game/../other.sqlite3"));
    }
}
