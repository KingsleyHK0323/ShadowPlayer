//! Local, game-scoped numerical learning and evaluation.
//! OpenAI-Codex_SourceCode03
//! OpenAI-Codex_main_rules

use crate::{Desk, DeskWindow, EvaluationState};
use serde::{Deserialize, Serialize};
use slint::{ComponentHandle, SharedString};
use std::collections::BTreeMap;
use std::sync::{Arc, atomic::{AtomicBool, AtomicUsize, Ordering}, mpsc};
use std::path::{Component, Path, PathBuf};

const MAX_ROWS: usize = 2048;
const MAX_EVENTS: usize = 500;
const MAX_VERSIONS: usize = 64;
const MAX_SOURCES: usize = 128;
const MAX_SCORES: usize = 512;
const MAX_BYTES: u64 = 2 * 1024 * 1024;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
enum Split { Train, Validation, Test }

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Row {
    #[serde(default)]
    source_key: String,
    segment: String,
    split: Split,
    x: f64,
    y: f64,
    action: f64,
}

impl Row {
    fn valid(&self) -> bool {
        valid_key(&self.source_key) && valid_label(&self.segment, 80) && self.x.is_finite() && self.y.is_finite()
            && self.x.abs() <= 1e6 && self.y.abs() <= 1e6
            && self.action.is_finite() && (-1.0..=1.0).contains(&self.action)
    }
}

fn valid_label(s: &str, limit: usize) -> bool {
    !s.trim().is_empty() && s.len() <= limit && !s.chars().any(char::is_control)
}

fn game_id(s: &str) -> Option<&str> {
    let (game, source) = s.rsplit_once(".s")?;
    let hex = game.strip_prefix("g1.")?;
    if hex.len() != 32 || !hex.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        || source.is_empty() || source.starts_with('0') || !source.bytes().all(|b| b.is_ascii_digit())
        || source.parse::<u32>().ok()? == 0 { return None; }
    Some(game)
}

fn valid_key(s: &str) -> bool { game_id(s).is_some() }

// A segment may never straddle partitions. Identical numeric examples across
// partitions are rejected as well. Near-duplicate review remains a separate step.
fn valid_rows(rows: &[Row]) -> bool {
    if rows.len() > MAX_ROWS || rows.iter().any(|r| !r.valid()) { return false; }
    let mut segments = BTreeMap::new();
    let mut points = BTreeMap::new();
    for r in rows {
        if segments.insert((&r.source_key, &r.segment), r.split).is_some_and(|s| s != r.split) { return false; }
        let bits = |n: f64| if n == 0.0 { 0 } else { n.to_bits() };
        if points.insert((bits(r.x), bits(r.y)), r.split).is_some_and(|s| s != r.split) {
            return false;
        }
    }
    true
}

#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Rules {
    success: String,
    failure: String,
    limits: String,
    timeout_ms: String,
    retries: String,
}

impl Rules {
    fn valid(&self) -> bool {
        valid_label(&self.success, 160) && valid_label(&self.failure, 160)
            && valid_label(&self.limits, 160)
            && self.timeout_ms.parse::<u64>().is_ok_and(|v| (1..=86_400_000).contains(&v))
            && self.retries.parse::<u32>().is_ok_and(|v| v <= 100)
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Model {
    source_key: String,
    version: u32,
    goal: String,
    rules: Rules,
    training: Vec<Row>,
}

impl Model {
    fn fit(source_key: &str, version: u32, goal: &str, rules: &Rules, rows: &[Row]) -> Option<Self> {
        if !valid_key(source_key) || !valid_label(goal, 160) || !rules.valid() || !valid_rows(rows) { return None; }
        let training: Vec<_> = rows.iter().filter(|r| r.split == Split::Train).cloned().collect();
        if training.len() < 12 || !training.iter().any(|r| r.action != training[0].action) {
            return None;
        }
        Some(Self { source_key: source_key.into(), version, goal: goal.to_owned(), rules: rules.clone(), training })
    }

    // Distance-weighted nearest neighbours, with abstention on conflicting
    // identical observations. No input is sent to another process.
    fn predict(&self, x: f64, y: f64) -> Option<f64> {
        if !x.is_finite() || !y.is_finite() || self.training.len() < 12 { return None; }
        let bounds = |f: fn(&Row) -> f64| {
            let lo = self.training.iter().map(f).fold(f64::INFINITY, f64::min);
            let hi = self.training.iter().map(f).fold(f64::NEG_INFINITY, f64::max);
            (hi - lo).max(1e-9)
        };
        let sx = bounds(|r| r.x);
        let sy = bounds(|r| r.y);
        let mut neighbors: Vec<_> = self.training.iter().map(|r| {
            (((r.x - x) / sx).powi(2) + ((r.y - y) / sy).powi(2), r.action)
        }).collect();
        neighbors.sort_by(|a, b| a.0.total_cmp(&b.0));
        let first = neighbors.first()?;
        if first.0 > 1.0 { return None; }
        if first.0 == 0.0 {
            return neighbors.iter().take_while(|n| n.0 == 0.0)
                .all(|n| n.1 == first.1).then_some(first.1);
        }
        let (sum, weights) = neighbors.iter().take(3).fold((0.0, 0.0), |(sum, weights), n| {
            let w = 1.0 / (0.01 + n.0);
            (sum + w * n.1, weights + w)
        });
        Some((sum / weights).clamp(-1.0, 1.0))
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
enum Outcome { Success, Failure, Unknown, Assisted, Interrupted, Invalid }

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Event {
    source_key: String,
    version: u32,
    environment: String,
    scenario: String,
    kind: String,
    outcome: Outcome,
    elapsed_ms: u64,
    limit_violation: bool,
    timeout: bool,
}

impl Event {
    fn valid(&self) -> bool {
        valid_key(&self.source_key) && valid_label(&self.environment, 80)
            && valid_label(&self.scenario, 80) && valid_kind(&self.kind)
            && self.elapsed_ms <= 86_400_000
            && !(self.timeout && matches!(self.outcome, Outcome::Success | Outcome::Assisted))
    }
    fn valid_for(&self, model: &Model) -> bool {
        self.valid() && self.version == model.version && model.rules.timeout_ms.parse::<u64>()
            .is_ok_and(|limit| self.elapsed_ms < limit || self.timeout)
    }
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
struct Counts { success: usize, failure: usize, unknown: usize, assisted: usize, interrupted: usize, invalid: usize }

impl Counts {
    fn for_events(events: &[Event], key: &str, version: u32, environment: &str, scenario: &str, kind: &str) -> Self {
        let mut counts = Self::default();
        for event in events.iter().filter(|e| e.source_key == key && e.version == version
            && e.environment == environment && e.scenario == scenario && e.kind == kind) {
            counts.add(&event.outcome);
        }
        counts
    }
    fn add(&mut self, outcome: &Outcome) {
        match outcome {
            Outcome::Success => self.success += 1,
            Outcome::Failure => self.failure += 1,
            Outcome::Unknown => self.unknown += 1,
            Outcome::Assisted => self.assisted += 1,
            Outcome::Interrupted => self.interrupted += 1,
            Outcome::Invalid => self.invalid += 1,
        }
    }
    fn rates(&self) -> (Option<f64>, Option<f64>) {
        let decided = self.success + self.failure;
        let total = decided + self.unknown + self.assisted + self.interrupted + self.invalid;
        let ratio = |n: usize| (n != 0).then(|| 100.0 * self.success as f64 / n as f64);
        (ratio(decided), ratio(total))
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Score {
    source_key: String,
    version: u32,
    split: Split,
    dataset: Vec<Row>,
    correct: usize,
    wrong: usize,
    unknown: usize,
}

impl Score {
    fn scoped_to(&self, key: &str) -> bool {
        valid_key(key) && self.source_key == key && !self.dataset.is_empty()
            && self.dataset.iter().all(|r| r.source_key == key && r.split == self.split)
    }
}

fn score(key: &str, model: &Model, rows: &[Row], split: Split,
         cancel: &AtomicBool, progress: &AtomicUsize) -> Option<Score> {
    if !valid_key(key) || game_id(&model.source_key) != game_id(key) || split == Split::Train { return None; }
    // OpenAI-Codex_SourceCode03: Shared models require held-out input from this exact source.
    let dataset: Vec<_> = rows.iter().filter(|r| r.source_key == key && r.split == split).cloned().collect();
    // Reject segment or exact-feature leakage against this model, including older versions.
    let mut combined = model.training.clone();
    combined.extend(dataset.iter().cloned());
    if combined.len() > MAX_ROWS || !valid_rows(&combined) || dataset.is_empty() { return None; }
    let mut result = Score { source_key: key.into(), version: model.version, split, dataset,
        correct: 0, wrong: 0, unknown: 0 };
    for row in &result.dataset {
        if cancel.load(Ordering::Relaxed) { return None; }
        match model.predict(row.x, row.y) {
            Some(a) if (a - row.action).abs() <= 0.25 => result.correct += 1,
            Some(_) => result.wrong += 1,
            None => result.unknown += 1,
        }
        progress.fetch_add(1, Ordering::Relaxed);
    }
    Some(result)
}

// OpenAI-Codex_SourceCode03: User-authored knowledge is versioned separately.
#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
enum KnowledgeStatus { #[default] Draft, Reviewed, Retired }

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Knowledge {
    source_key: String,
    revision: usize,
    parent: Option<usize>,
    title: String,
    reference: String,
    content: String,
    status: KnowledgeStatus,
    updated_ms: u64,
}

impl Knowledge {
    fn valid(&self) -> bool {
        valid_key(&self.source_key) && valid_label(&self.title, 80)
            && valid_label(&self.reference, 120) && !self.content.trim().is_empty()
            && self.content.len() <= 2048
            && self.content.chars().all(|c| !c.is_control() || c == '\n' || c == '\r' || c == '\t')
    }
}

#[derive(Clone, Debug, Default)]
struct KnowledgeDraft {
    title: String,
    reference: String,
    content: String,
    status: KnowledgeStatus,
    parent: Option<usize>,
}

impl From<&Knowledge> for KnowledgeDraft {
    fn from(k: &Knowledge) -> Self {
        Self { title: k.title.clone(), reference: k.reference.clone(), content: k.content.clone(),
            status: k.status.clone(), parent: Some(k.revision) }
    }
}

// Corrections change the dataset only. Existing model versions remain immutable.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Correction {
    source_key: String,
    at_ms: u64,
    version: Option<u32>,
    before: Row,
    after: Row,
}

impl Correction {
    fn valid(&self) -> bool {
        let mut expected = self.before.clone();
        expected.action = self.after.action;
        valid_key(&self.source_key) && self.before.valid() && self.after.valid()
            && self.before != self.after && expected == self.after
    }
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct SourceSelection {
    #[serde(default)]
    goal: String,
    #[serde(default)]
    rules: Rules,
    active: Option<u32>,
    previous_active: Option<u32>,
    locked_version: Option<u32>,
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Session {
    goal: String,
    rules: Rules,
    rows: Vec<Row>,
    models: Vec<Model>,
    active: Option<u32>,
    previous_active: Option<u32>,
    #[serde(default)]
    locked_version: Option<u32>,
    history: Vec<TaskRecord>,
    scores: Vec<Score>,
    events: Vec<Event>,
    #[serde(default)]
    knowledge: Vec<Knowledge>,
    #[serde(default)]
    corrections: Vec<Correction>,
    #[serde(default)]
    checkpoint: CheckpointPolicy,
    #[serde(default)]
    selections: BTreeMap<String, SourceSelection>,
}

impl Session {
    fn belongs_to(&self, key: &str) -> bool {
        let Some(game) = game_id(key) else { return false };
        self.rows.iter().all(|r| game_id(&r.source_key) == Some(game))
            && self.selections.keys().all(|source| game_id(source) == Some(game))
            && self.models.iter().all(|m| game_id(&m.source_key) == Some(game)
                && m.training.iter().all(|r| game_id(&r.source_key) == Some(game)))
            && self.scores.iter().all(|s| game_id(&s.source_key) == Some(game)
                && s.dataset.iter().all(|r| game_id(&r.source_key) == Some(game)))
            && self.events.iter().all(|e| game_id(&e.source_key) == Some(game))
            && self.history.iter().all(|h| game_id(&h.source_key) == Some(game))
            && self.knowledge.iter().all(|k| game_id(&k.source_key) == Some(game))
            && self.corrections.iter().all(|c| game_id(&c.source_key) == Some(game)
                && game_id(&c.before.source_key) == Some(game) && game_id(&c.after.source_key) == Some(game))
    }
    fn mark(&mut self, id: u64, status: TaskStatus, version: Option<u32>) {
        if let Some(record) = self.history.iter_mut().find(|r| r.id == id) {
            record.status = status;
            if version.is_some() { record.version = version; }
        }
    }
    fn model(&self, version: u32) -> Option<&Model> {
        self.models.iter().find(|m| m.version == version)
    }
    fn selection(&self, key: &str) -> SourceSelection {
        // Legacy active versions lack an adoption source. Preserve the old lock conservatively.
        self.selections.get(key).cloned().unwrap_or(SourceSelection {
            locked_version: self.locked_version, ..SourceSelection::default()
        })
    }
    fn selection_mut(&mut self, key: &str) -> Option<&mut SourceSelection> {
        if !valid_key(key) || (!self.selections.contains_key(key) && self.selections.len() >= MAX_SOURCES) {
            return None;
        }
        let initial = self.selection(key);
        Some(self.selections.entry(key.into()).or_insert(initial))
    }
    fn valid(&self) -> bool {
        let legacy_config = valid_label(&self.goal, 160) && self.rules.valid();
        let empty_legacy = self.goal.is_empty() && self.rules == Rules::default();
        let configured = self.selections.values().any(|s| valid_label(&s.goal, 160) && s.rules.valid());
        let draft_label = |s: &str, limit: usize| s.len() <= limit && !s.chars().any(char::is_control);
        self.checkpoint.valid() && (legacy_config || empty_legacy) && (legacy_config || configured)
            && valid_rows(&self.rows) && self.models.len() <= MAX_VERSIONS
            && self.events.len() <= MAX_EVENTS && self.scores.len() <= MAX_SCORES
            && self.selections.len() <= MAX_SOURCES && self.selections.iter().all(|(key, selection)|
                valid_key(key) && draft_label(&selection.goal, 160)
                    && draft_label(&selection.rules.success, 160) && draft_label(&selection.rules.failure, 160)
                    && draft_label(&selection.rules.limits, 160) && draft_label(&selection.rules.timeout_ms, 12)
                    && draft_label(&selection.rules.retries, 10)
                    && [selection.active, selection.previous_active, selection.locked_version]
                    .into_iter().flatten().all(|v| self.model(v).is_some()))
            && self.models.iter().enumerate().all(|(i, m)| {
                m.version == i as u32 + 1 && m.training.iter().all(|r| r.split == Split::Train)
                    && Model::fit(&m.source_key, m.version, &m.goal, &m.rules, &m.training).is_some()
            })
            && self.active.map_or(true, |v| self.model(v).is_some())
            && self.previous_active.map_or(true, |v| self.model(v).is_some())
            && self.locked_version.map_or(true, |v| self.model(v).is_some())
            && self.history.len() <= 200 && self.history.iter().all(|h|
                valid_key(&h.source_key) && h.id > 0 && h.priority <= 3
                && h.version.map_or(true, |v| self.model(v).is_some()))
            && self.scores.iter().all(|s| self.model(s.version).is_some()
                && s.split != Split::Train && valid_rows(&s.dataset)
                && s.correct.checked_add(s.wrong).and_then(|n| n.checked_add(s.unknown))
                    .is_some_and(|n| n <= MAX_ROWS && n == s.dataset.len())
                && s.dataset.iter().all(|r| r.split == s.split))
            && self.events.iter().all(|e| self.model(e.version).is_some_and(|m| e.valid_for(m)))
            && self.corrections.len() <= 200 && self.corrections.iter().all(|c|
                c.valid() && c.version.map_or(true, |v| self.model(v).is_some()))
            && self.knowledge.len() <= 128 && self.knowledge.iter().enumerate().all(|(i, k)|
                k.revision == i + 1 && k.parent.map_or(true, |p| p > 0 && p < k.revision) && k.valid())
    }
}

fn valid_kind(s: &str) -> bool {
    matches!(s, "Quick" | "Full" | "Skill" | "Regression" | "Generalisation" | "Stress" | "A/B" | "Custom")
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
enum TaskKind { Train, Validate, Test }

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
enum TaskStatus { Queued, Running, Paused, Completed, Cancelled, Failed, Interrupted }

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct TaskRecord {
    id: u64,
    source_key: String,
    priority: usize,
    kind: TaskKind,
    status: TaskStatus,
    version: Option<u32>,
}

#[derive(Clone)]
struct Task {
    id: u64,
    priority: usize,
    kind: TaskKind,
    goal: String,
    rules: Rules,
    rows: Vec<Row>,
    version: Option<u32>,
}

enum Completion { Trained(Model), Scored(Score), Failed }

struct Running {
    task: Task,
    cancel: Arc<AtomicBool>,
    progress: Arc<AtomicUsize>,
    reply: mpsc::Receiver<Completion>,
}

impl Running {
    fn cancel(&self) { self.cancel.store(true, Ordering::Relaxed); }
}

#[derive(Default)]
struct Work {
    running: Option<Running>,
    data: Session,
    last_saved: Session,
    knowledge_dirty: bool,
    queue: Vec<Task>,
    paused: bool,
    next_id: u64,
    selected: u32,
    baseline: u32,
    notice: String,
    snapshot: u32,
    draft: Option<String>,
    segment: String,
    split: usize,
    priority: usize,
    environment: String,
    scenario: String,
    kind: usize,
    outcome: usize,
    elapsed: String,
    violation: bool,
    timeout: bool,
    test_unlocked: bool,
    confirm: String,
    capture: bool,
    x: String,
    y: String,
    action: String,
    knowledge_draft: KnowledgeDraft,
    knowledge_index: usize,
    replay_segment: usize,
    replay_position: usize,
    replay_rows: Vec<Row>,
    prediction: Option<f64>,
    prediction_checked: bool,
    verified: Vec<(String, u32, Split)>,
    history_page: usize,
    observation_page: usize,
    correction_action: String,
    checkpoint_last_tick: Option<std::time::Instant>,
    checkpoint_elapsed: std::time::Duration,
    checkpoint_baseline: Session,
    checkpoint_job: Option<CheckpointJob>,
    checkpoint_selection: Option<(u8, u64)>,
    checkpoint_preview: Option<CheckpointSummary>,
    checkpoint_minutes_draft: String,
}

// Checkpoint settings are local to a game and are included in manual snapshots.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct CheckpointPolicy {
    enabled: bool,
    minutes: u32,
}

impl Default for CheckpointPolicy {
    fn default() -> Self { Self { enabled: true, minutes: 10 } }
}

impl CheckpointPolicy {
    fn valid(&self) -> bool { (1..=1440).contains(&self.minutes) }
}

struct CheckpointJob {
    abandoned: bool,
    cancel: Arc<AtomicBool>,
    reply: mpsc::Receiver<Result<CheckpointReply, &'static str>>,
    data: Option<Session>,
}

#[derive(Clone)]
struct CheckpointSummary {
    source_key: String,
    slot: u8,
    sequence: u64,
    created_ms: u64,
    locked: bool,
    rows: usize,
    models: usize,
    tasks: usize,
}

impl From<&Checkpoint> for CheckpointSummary {
    fn from(item: &Checkpoint) -> Self {
        Self { source_key: item.game_key.clone(), slot: item.slot, sequence: item.sequence, created_ms: item.created_ms,
            locked: item.locked, rows: item.data.rows.len(), models: item.data.models.len(),
            tasks: item.data.history.len() }
    }
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Envelope { schema: u32, game_key: String, revision: u32, data: Session }

// Only fixed application directories are used. Existing links and reparse
// points are rejected. Revisions are created exclusively and never overwritten.
fn storage_dir() -> Result<PathBuf, &'static str> {
    #[cfg(target_os = "windows")]
    let base = PathBuf::from(std::env::var_os("LOCALAPPDATA").ok_or("Storage unavailable")?);
    #[cfg(target_os = "linux")]
    let base = match std::env::var_os("XDG_CONFIG_HOME").filter(|v| !v.is_empty()) {
        Some(v) => PathBuf::from(v),
        None => PathBuf::from(std::env::var_os("HOME").ok_or("Storage unavailable")?).join(".config"),
    };
    #[cfg(not(any(target_os = "windows", target_os = "linux")))]
    return Err("Unsupported platform");
    #[cfg(any(target_os = "windows", target_os = "linux"))]
    {
        if !base.is_absolute() || base.components().any(|p| matches!(p, Component::ParentDir | Component::CurDir)) {
            return Err("Invalid storage location");
        }
        #[cfg(target_os = "windows")]
        {
            use std::path::Prefix;
            use std::os::windows::ffi::OsStrExt;
            if !matches!(base.components().next(), Some(Component::Prefix(p)) if matches!(p.kind(), Prefix::Disk(_))) {
                return Err("Local storage required");
            }
            #[link(name = "kernel32")]
            unsafe extern "system" { fn GetDriveTypeW(root: *const u16) -> u32; }
            let root: Vec<u16> = base.ancestors().last().ok_or("Invalid storage location")?
                .as_os_str().encode_wide().chain(Some(0)).collect();
            if unsafe { GetDriveTypeW(root.as_ptr()) } != 3 { return Err("Local storage required"); }
        }
        #[cfg(target_os = "linux")]
        require_local_mount(&base)?;
        let dir = base.join("ShadowPlayer").join("evaluation-v3");
        for path in dir.ancestors().collect::<Vec<_>>().into_iter().rev() {
            match std::fs::symlink_metadata(path) {
                Ok(m) if safe_metadata(&m) && m.is_dir() => (),
                Ok(_) => return Err("Unsafe storage location"),
                Err(e) if e.kind() == std::io::ErrorKind::NotFound => {
                    #[cfg(target_os = "linux")]
                    {
                        use std::os::unix::fs::DirBuilderExt;
                        std::fs::DirBuilder::new().mode(0o700).create(path).map_err(|_| "Cannot create storage")?;
                    }
                    #[cfg(not(target_os = "linux"))]
                    std::fs::create_dir(path).map_err(|_| "Cannot create storage")?;
                    let m = std::fs::symlink_metadata(path).map_err(|_| "Cannot inspect storage")?;
                    if !safe_metadata(&m) || !m.is_dir() { return Err("Unsafe storage location"); }
                }
                Err(_) => return Err("Cannot inspect storage"),
            }
        }
        #[cfg(target_os = "linux")]
        {
            require_local_mount(&dir)?;
            if !private_linux_metadata(&std::fs::symlink_metadata(&dir).map_err(|_| "Cannot inspect storage")?) {
                return Err("Private storage required");
            }
        }
        Ok(dir)
    }
}

fn safe_metadata(m: &std::fs::Metadata) -> bool {
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::fs::MetadataExt;
        if m.file_attributes() & 0x400 != 0 { return false; }
    }
    !m.file_type().is_symlink()
}

#[cfg(target_os = "linux")]
fn private_linux_metadata(meta: &std::fs::Metadata) -> bool {
    use std::os::unix::fs::MetadataExt;
    unsafe extern "C" { fn geteuid() -> u32; }
    meta.uid() == unsafe { geteuid() } && meta.mode() & 0o077 == 0
}

#[cfg(target_os = "linux")]
fn require_local_mount(path: &Path) -> Result<(), &'static str> {
    let table = std::fs::read_to_string("/proc/self/mountinfo").map_err(|_| "Cannot verify storage")?;
    let mut best = None;
    for line in table.lines() {
        let (left, right) = line.split_once(" - ").ok_or("Cannot verify storage")?;
        let fields: Vec<_> = left.split_whitespace().collect();
        let tail: Vec<_> = right.split_whitespace().collect();
        if fields.len() < 6 || tail.len() < 2 { return Err("Cannot verify storage"); }
        let mount = fields[4].replace("\\040", " ").replace("\\011", "\t")
            .replace("\\012", "\n").replace("\\134", "\\");
        let mount = Path::new(&mount);
        let depth = mount.components().count();
        if path.starts_with(mount) && best.map_or(true, |(d, _, _)| depth > d) {
            best = Some((depth, tail[0], tail[1]));
        }
    }
    let (_, fs, source) = best.ok_or("Cannot verify storage")?;
    let block = ["btrfs", "exfat", "ext2", "ext3", "ext4", "f2fs", "ntfs", "ntfs3", "vfat", "xfs"];
    if (block.contains(&fs) && source.starts_with("/dev/"))
        || (["overlay", "ramfs", "rootfs", "tmpfs"].contains(&fs) && source == fs) { Ok(()) }
    else { Err("Local storage required") }
}

fn prefix(key: &str) -> Result<String, &'static str> {
    if !valid_key(key) { return Err("Select a confirmed game"); }
    Ok(game_id(key).ok_or("Select a confirmed game")?.to_owned() + "-")
}

fn revisions(dir: &Path, key: &str) -> Result<Vec<u32>, &'static str> {
    let prefix = prefix(key)?;
    let mut found = Vec::new();
    for (i, item) in std::fs::read_dir(dir).map_err(|_| "Cannot list storage")?.enumerate() {
        if i >= 4096 { return Err("Storage directory limit reached"); }
        let item = item.map_err(|_| "Cannot list storage")?;
        let name = item.file_name().to_string_lossy().into_owned();
        if let Some(n) = name.strip_prefix(&prefix).and_then(|s| s.strip_suffix(".json")) {
            if n.len() == 6 && n.bytes().all(|b| b.is_ascii_digit()) {
                found.push(n.parse::<u32>().map_err(|_| "Invalid revision")?);
            }
        }
    }
    found.sort_unstable();
    Ok(found)
}

fn snapshot_path(dir: &Path, key: &str, revision: u32) -> Result<PathBuf, &'static str> {
    Ok(dir.join(format!("{}{revision:06}.json", prefix(key)?)))
}

fn save(key: &str, data: &Session) -> Result<u32, &'static str> {
    use std::io::Write;
    let selection = data.selection(key);
    if !valid_label(&selection.goal, 160) || !selection.rules.valid() || !data.valid() || !data.belongs_to(key) {
        return Err("Set a valid goal and dataset first");
    }
    let dir = storage_dir()?;
    let revision = revisions(&dir, key)?.last().copied().unwrap_or(0)
        .checked_add(1).filter(|v| *v <= 999999).ok_or("Revision limit reached")?;
    let envelope = Envelope { schema: 1, game_key: key.into(), revision, data: data.clone() };
    let bytes = serde_json::to_vec(&envelope).map_err(|_| "Cannot encode snapshot")?;
    if bytes.len() as u64 > MAX_BYTES { return Err("Snapshot exceeds size limit"); }
    let mut options = std::fs::OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    let mut file = options.open(snapshot_path(&dir, key, revision)?).map_err(|_| "Cannot create new snapshot")?;
    file.write_all(&bytes).and_then(|_| file.sync_all()).map_err(|_| "Snapshot write failed; previous revisions are retained")?;
    drop(file);
    load(key, Some(revision)).map_err(|_| "Snapshot verification failed; previous revisions are retained")?;
    Ok(revision)
}

fn load(key: &str, revision: Option<u32>) -> Result<Envelope, &'static str> {
    use std::io::Read;
    let dir = storage_dir()?;
    let available = revisions(&dir, key)?;
    let revision = revision.or_else(|| available.last().copied()).ok_or("No saved snapshots")?;
    if !available.contains(&revision) { return Err("Snapshot not found"); }
    let path = snapshot_path(&dir, key, revision)?;
    let meta = std::fs::symlink_metadata(&path).map_err(|_| "Cannot inspect snapshot")?;
    if !safe_metadata(&meta) || !meta.is_file() || meta.len() > MAX_BYTES {
        return Err("Unsafe snapshot");
    }
    #[cfg(target_os = "linux")]
    if !private_linux_metadata(&meta) { return Err("Unsafe snapshot"); }
    let file = std::fs::File::open(path).map_err(|_| "Cannot open snapshot")?;
    let mut bytes = Vec::new();
    file.take(MAX_BYTES + 1).read_to_end(&mut bytes).map_err(|_| "Cannot read snapshot")?;
    if bytes.len() as u64 > MAX_BYTES { return Err("Snapshot exceeds size limit"); }
    let envelope: Envelope = serde_json::from_slice(&bytes).map_err(|_| "Invalid snapshot")?;
    if envelope.schema != 1 || game_id(&envelope.game_key) != game_id(key) || envelope.revision != revision || !envelope.data.valid() || !envelope.data.belongs_to(key) {
        return Err("Snapshot does not match this game or schema");
    }
    Ok(envelope)
}

// Automatic checkpoints use an isolated, bounded namespace. Manual snapshots
// are never rotated or removed by this feature.
const CHECKPOINT_SLOTS: u8 = 6;
const CHECKPOINT_ROLLING: usize = 3;
const CHECKPOINT_LOCKED: usize = 3;

// Bound allocation while serializing, including on an unexpectedly large
// workspace. The limit is enforced before each append.
fn encode_checkpoint(item: &Checkpoint) -> Result<Vec<u8>, &'static str> {
    use std::io::Write;
    struct Limited { bytes: Vec<u8>, exceeded: bool }
    impl Write for Limited {
        fn write(&mut self, data: &[u8]) -> std::io::Result<usize> {
            if data.len() > (MAX_BYTES as usize).saturating_sub(self.bytes.len()) {
                self.exceeded = true;
                return Err(std::io::Error::new(std::io::ErrorKind::InvalidData, "size limit"));
            }
            self.bytes.extend_from_slice(data);
            Ok(data.len())
        }
        fn flush(&mut self) -> std::io::Result<()> { Ok(()) }
    }
    let mut output = Limited { bytes: Vec::new(), exceeded: false };
    if serde_json::to_writer(&mut output, item).is_err() {
        return Err(if output.exceeded { "Checkpoint exceeds size limit" } else { "Cannot encode checkpoint" });
    }
    Ok(output.bytes)
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Checkpoint {
    format: String,
    game_key: String,
    slot: u8,
    sequence: u64,
    created_ms: u64,
    locked: bool,
    data: Session,
}

impl Checkpoint {
    fn valid_for(&self, key: &str, slot: u8) -> bool {
        self.format == "shadowplayer-evaluation-checkpoint-v1"
            && self.slot == slot && slot < CHECKPOINT_SLOTS && self.sequence > 0
            && valid_key(&self.game_key) && game_id(&self.game_key) == game_id(key)
            && self.data.valid() && self.data.belongs_to(key)
    }
}

fn checkpoint_dir() -> Result<PathBuf, &'static str> {
    let dir = storage_dir()?.join("checkpoints-v1");
    match std::fs::symlink_metadata(&dir) {
        Ok(m) if safe_metadata(&m) && m.is_dir() => (),
        Ok(_) => return Err("Unsafe checkpoint directory"),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => {
            #[cfg(target_os = "linux")]
            {
                use std::os::unix::fs::DirBuilderExt;
                std::fs::DirBuilder::new().mode(0o700).create(&dir)
                    .map_err(|_| "Cannot create checkpoint directory")?;
            }
            #[cfg(not(target_os = "linux"))]
            std::fs::create_dir(&dir).map_err(|_| "Cannot create checkpoint directory")?;
        }
        Err(_) => return Err("Unsafe checkpoint directory"),
    }
    let meta = std::fs::symlink_metadata(&dir).map_err(|_| "Unsafe checkpoint directory")?;
    if !safe_metadata(&meta) || !meta.is_dir() { return Err("Unsafe checkpoint directory"); }
    #[cfg(target_os = "linux")]
    {
        require_local_mount(&dir)?;
        if !private_linux_metadata(&meta) { return Err("Private storage required"); }
    }
    Ok(dir)
}

fn checkpoint_path(dir: &Path, key: &str, slot: u8) -> Result<PathBuf, &'static str> {
    if slot >= CHECKPOINT_SLOTS { return Err("Invalid checkpoint slot"); }
    Ok(dir.join(format!("{}slot-{slot}.json", prefix(key)?)))
}

fn read_checkpoint(path: &Path, key: &str, slot: u8) -> Result<Checkpoint, &'static str> {
    use std::io::Read;
    let meta = std::fs::symlink_metadata(path).map_err(|_| "Cannot inspect checkpoint")?;
    if !safe_metadata(&meta) || !meta.is_file() || meta.len() > MAX_BYTES {
        return Err("Invalid checkpoint");
    }
    #[cfg(target_os = "linux")]
    if !private_linux_metadata(&meta) { return Err("Invalid checkpoint"); }
    let file = std::fs::File::open(path).map_err(|_| "Cannot open checkpoint")?;
    let mut bytes = Vec::new();
    file.take(MAX_BYTES + 1).read_to_end(&mut bytes).map_err(|_| "Cannot read checkpoint")?;
    if bytes.len() as u64 > MAX_BYTES { return Err("Invalid checkpoint"); }
    let item: Checkpoint = serde_json::from_slice(&bytes).map_err(|_| "Invalid checkpoint")?;
    if !item.valid_for(key, slot) { return Err("Invalid checkpoint"); }
    Ok(item)
}

// Invalid occupied slots are preserved and never selected for replacement.
fn scan_checkpoints(dir: &Path, key: &str) -> Result<(Vec<Checkpoint>, [bool; 6]), &'static str> {
    let mut valid = Vec::new();
    let mut occupied = [false; 6];
    for slot in 0..CHECKPOINT_SLOTS {
        let path = checkpoint_path(dir, key, slot)?;
        match std::fs::symlink_metadata(&path) {
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => (),
            _ => {
                occupied[slot as usize] = true;
                if let Ok(item) = read_checkpoint(&path, key, slot) { valid.push(item); }
            }
        }
    }
    valid.sort_by_key(|item| item.sequence);
    Ok((valid, occupied))
}

fn checkpoint_target(items: &[Checkpoint], occupied: &[bool; 6]) -> Option<u8> {
    let unlocked: Vec<_> = items.iter().filter(|item| !item.locked).collect();
    if unlocked.len() >= CHECKPOINT_ROLLING {
        return unlocked.iter().min_by_key(|item| item.sequence).map(|item| item.slot);
    }
    (0..CHECKPOINT_SLOTS).find(|slot| !occupied[*slot as usize])
}

struct CreatedFile { path: PathBuf, remove: bool }

impl Drop for CreatedFile {
    fn drop(&mut self) {
        if self.remove { let _ = std::fs::remove_file(&self.path); }
    }
}

fn create_private_file(path: &Path) -> Result<std::fs::File, &'static str> {
    let mut options = std::fs::OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    options.open(path).map_err(|_| "Checkpoint writer or staging file already exists")
}

// The OS releases the lock when the process exits. The marker prevents an
// unrelated existing file from being used as the lock.
fn checkpoint_lock(dir: &Path, key: &str) -> Result<std::fs::File, &'static str> {
    use std::io::{Read, Write};
    const MARKER: &[u8] = b"ShadowPlayer evaluation checkpoint lock v1\n";
    let path = dir.join(format!("{}writer.lock", prefix(key)?));
    let (mut file, created) = match create_private_file(&path) {
        Ok(file) => (file, true),
        Err(_) => {
            let meta = std::fs::symlink_metadata(&path).map_err(|_| "Cannot inspect checkpoint lock")?;
            if !safe_metadata(&meta) || !meta.is_file() || meta.len() > 64 { return Err("Invalid checkpoint lock"); }
            #[cfg(target_os = "linux")]
            if !private_linux_metadata(&meta) { return Err("Invalid checkpoint lock"); }
            (std::fs::OpenOptions::new().read(true).write(true).open(&path)
                .map_err(|_| "Cannot open checkpoint lock")?, false)
        }
    };
    if created {
        file.write_all(MARKER).and_then(|_| file.sync_all()).map_err(|_| "Invalid checkpoint lock")?;
    }
    file.try_lock().map_err(|_| "Checkpoint writer is busy")?;
    if !created {
        let mut bytes = Vec::new();
        (&mut file).take(65).read_to_end(&mut bytes).map_err(|_| "Invalid checkpoint lock")?;
        if bytes != MARKER { return Err("Invalid checkpoint lock"); }
    }
    Ok(file)
}

// Abandoned staging files are preserved. Three fixed staging slots allow
// subsequent writes after an interrupted process without unbounded files.
fn create_checkpoint_stage(dir: &Path, base: &str) -> Result<(PathBuf, std::fs::File), &'static str> {
    for n in 0..3 {
        let path = dir.join(format!("{base}stage-{n}.json"));
        match create_private_file(&path) {
            Ok(file) => return Ok((path, file)),
            Err(_) if std::fs::symlink_metadata(&path).is_ok() => continue,
            Err(e) => return Err(e),
        }
    }
    Err("Checkpoint staging slots are occupied")
}

fn checkpoint_write(key: &str, data: &Session, cancel: &AtomicBool) -> Result<(), &'static str> {
    use std::io::Write;
    if !data.valid() || !data.belongs_to(key) { return Err("Set a valid goal and dataset first"); }
    let dir = checkpoint_dir()?;
    let base = prefix(key)?;
    let _lock = checkpoint_lock(&dir, key)?;
    if cancel.load(Ordering::Relaxed) { return Err("Checkpoint cancelled"); }
    let (items, occupied) = scan_checkpoints(&dir, key)?;
    if items.last().is_some_and(|item| item.data == *data) { return Ok(()); }
    let slot = checkpoint_target(&items, &occupied).ok_or("No safe checkpoint slot available")?;
    let sequence = items.iter().map(|item| item.sequence).max().unwrap_or(0)
        .checked_add(1).ok_or("Checkpoint sequence limit reached")?;
    let created_ms = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)
        .ok().and_then(|d| u64::try_from(d.as_millis()).ok()).ok_or("Invalid checkpoint time")?;
    let item = Checkpoint { format: "shadowplayer-evaluation-checkpoint-v1".into(), game_key: key.into(),
        slot, sequence, created_ms, locked: false, data: data.clone() };
    let bytes = encode_checkpoint(&item)?;
    let (stage_path, mut file) = create_checkpoint_stage(&dir, &base)?;
    let mut stage = CreatedFile { path: stage_path.clone(), remove: true };
    let written = file.write_all(&bytes).and_then(|_| file.sync_all());
    drop(file);
    written.map_err(|_| "Checkpoint write failed")?;
    let verified = read_checkpoint(&stage_path, key, slot)?;
    if verified != item { return Err("Checkpoint verification failed"); }
    if cancel.load(Ordering::Relaxed) { return Err("Checkpoint cancelled"); }
    let target = checkpoint_path(&dir, key, slot)?;
    std::fs::rename(&stage_path, target).map_err(|_| "Checkpoint commit failed")?;
    stage.remove = false;
    #[cfg(target_os = "linux")]
    std::fs::File::open(&dir).and_then(|f| f.sync_all()).map_err(|_| "Checkpoint commit durability unverified")?;
    prune_checkpoints(&dir, key, cancel)?;
    Ok(())
}

// Only verified files in the checkpoint namespace may be removed. Cleanup
// follows a successful commit, and locked entries are always excluded.
fn prune_checkpoints(dir: &Path, key: &str, cancel: &AtomicBool) -> Result<(), &'static str> {
    let (items, _) = scan_checkpoints(dir, key)?;
    let unlocked: Vec<_> = items.iter().filter(|item| !item.locked).collect();
    let excess = unlocked.len().saturating_sub(CHECKPOINT_ROLLING);
    for item in unlocked.into_iter().take(excess) {
        if cancel.load(Ordering::Relaxed) { break; }
        let path = checkpoint_path(dir, key, item.slot)?;
        let current = read_checkpoint(&path, key, item.slot)?;
        if current.sequence != item.sequence || current.locked { return Err("Checkpoint changed; review it again"); }
        std::fs::remove_file(path).map_err(|_| "Checkpoint cleanup failed")?;
    }
    Ok(())
}

// Lock changes use the same verified staging protocol and retention rules.
fn checkpoint_set_lock(key: &str, slot: u8, sequence: u64, cancel: &AtomicBool) -> Result<(), &'static str> {
    use std::io::Write;
    let dir = checkpoint_dir()?;
    let base = prefix(key)?;
    let _lock = checkpoint_lock(&dir, key)?;
    let (items, _) = scan_checkpoints(&dir, key)?;
    let mut item = items.iter().find(|i| i.slot == slot && i.sequence == sequence)
        .cloned().ok_or("Checkpoint changed; review it again")?;
    if !item.locked && items.iter().filter(|i| i.locked).count() >= CHECKPOINT_LOCKED {
        return Err("Locked checkpoint limit reached");
    }
    item.locked = !item.locked;
    let bytes = encode_checkpoint(&item)?;
    let (stage_path, mut file) = create_checkpoint_stage(&dir, &base)?;
    let mut stage = CreatedFile { path: stage_path.clone(), remove: true };
    let written = file.write_all(&bytes).and_then(|_| file.sync_all());
    drop(file);
    written.map_err(|_| "Checkpoint write failed")?;
    if read_checkpoint(&stage_path, key, slot)? != item { return Err("Checkpoint verification failed"); }
    if cancel.load(Ordering::Relaxed) { return Err("Checkpoint cancelled"); }
    std::fs::rename(&stage_path, checkpoint_path(&dir, key, slot)?).map_err(|_| "Checkpoint commit failed")?;
    stage.remove = false;
    #[cfg(target_os = "linux")]
    std::fs::File::open(&dir).and_then(|f| f.sync_all()).map_err(|_| "Checkpoint commit durability unverified")?;
    prune_checkpoints(&dir, key, cancel)?;
    Ok(())
}


#[derive(Clone, Copy)]
enum CheckpointAction { Save, ToggleLock(u8, u64), Browse, Restore(u8, u64, bool) }

enum CheckpointReply {
    Saved,
    LockChanged,
    Listed(Vec<CheckpointSummary>, bool),
    Restored(Checkpoint),
}

fn start_checkpoint_job(work: &mut Work, key: &str, action: CheckpointAction) -> Result<(), &'static str> {
    if work.checkpoint_job.is_some() { return Err("Checkpoint writer is busy"); }
    let data = matches!(action, CheckpointAction::Save | CheckpointAction::Restore(..)).then(|| work.data.clone());
    let input = data.clone();
    let source = key.to_owned();
    let cancel = Arc::new(AtomicBool::new(false));
    let worker_cancel = cancel.clone();
    let (tx, reply) = mpsc::channel();
    std::thread::Builder::new().name("shadowplayer-evaluation-checkpoint".into()).spawn(move || {
        let result = match action {
            CheckpointAction::Save => checkpoint_write(&source, input.as_ref().expect("checkpoint data"), &worker_cancel)
                .map(|_| CheckpointReply::Saved),
            CheckpointAction::ToggleLock(slot, sequence) => checkpoint_set_lock(&source, slot, sequence, &worker_cancel)
                .map(|_| CheckpointReply::LockChanged),
            CheckpointAction::Restore(slot, sequence, locked) => {
                let result = checkpoint_dir().and_then(|dir| checkpoint_path(&dir, &source, slot))
                    .and_then(|path| read_checkpoint(&path, &source, slot));
                match result {
                    Ok(item) if item.sequence == sequence && item.locked == locked && !worker_cancel.load(Ordering::Relaxed) =>
                        Ok(CheckpointReply::Restored(item)),
                    Ok(_) => Err("Checkpoint changed; review it again"),
                    Err(e) => Err(e),
                }
            }
            CheckpointAction::Browse => checkpoint_dir().and_then(|dir| scan_checkpoints(&dir, &source)).map(|(items, occupied)| {
                let invalid = occupied.iter().filter(|v| **v).count() > items.len();
                CheckpointReply::Listed(items.iter().map(CheckpointSummary::from).collect(), invalid)
            }),
        };
        let _ = tx.send(result);
    }).map_err(|_| "Cannot start checkpoint writer")?;
    work.checkpoint_job = Some(CheckpointJob { abandoned: false, cancel, reply, data });
    Ok(())
}

// Time counts only while the evaluation page receives permitted polls. A long
// gap resets the tick anchor, so time away from the page is never accumulated.
fn poll_checkpoint(work: &mut Work, key: &str) -> bool {
    // Inline confirmations also revoke pending recovery and restart the timer.
    if !work.confirm.is_empty() {
        work.checkpoint_last_tick = None;
        work.checkpoint_elapsed = std::time::Duration::ZERO;
        if let Some(job) = work.checkpoint_job.as_mut() {
            job.abandoned = true;
            job.cancel.store(true, Ordering::Relaxed);
        }
    }
    let now = std::time::Instant::now();
    if let Some(job) = work.checkpoint_job.as_ref() {
        match job.reply.try_recv() {
            Ok(result) => {
                let job = work.checkpoint_job.take().expect("checkpoint job");
                if job.abandoned {
                    if matches!(&result, Ok(CheckpointReply::Saved)) {
                        if let Some(data) = job.data { work.checkpoint_baseline = data; }
                    }
                    work.notice = "Checkpoint operation cancelled; review again".into();
                    return true;
                }
                match result {
                    Ok(CheckpointReply::Saved) => {
                        if let Some(data) = job.data { work.checkpoint_baseline = data; }
                        work.notice = "Automatic checkpoint saved".into();
                    }
                    Ok(CheckpointReply::LockChanged) => {
                        work.checkpoint_preview = None; work.checkpoint_selection = None;
                        work.notice = "Checkpoint lock updated; review the list again".into();
                    }
                    Ok(CheckpointReply::Restored(item)) => {
                        if job.data.as_ref().is_some_and(|expected| *expected == work.data)
                            && work.running.is_none() && !work.capture && work.draft.is_none() && !work.knowledge_dirty
                            && work.checkpoint_minutes_draft.is_empty() {
                            work.data = item.data;
                            for record in &mut work.data.history {
                                if matches!(record.status, TaskStatus::Queued | TaskStatus::Running | TaskStatus::Paused) {
                                    record.status = TaskStatus::Interrupted;
                                }
                            }
                            work.queue.clear(); work.paused = true; work.test_unlocked = false;
                            work.confirm.clear();
                            work.checkpoint_selection = None; work.checkpoint_preview = None;
                            work.knowledge_draft = KnowledgeDraft::default(); work.knowledge_dirty = false;
                            work.replay_rows.clear(); work.replay_position = 0; work.replay_segment = 0;
                            work.verified.clear(); work.prediction_checked = false;
                            work.selected = work.data.models.last().map_or(0, |m| m.version);
                            work.baseline = work.data.selection(key).active.unwrap_or(0);
                            work.next_id = work.data.history.iter().map(|r| r.id).max().unwrap_or(0);
                            work.history_page = 0; work.observation_page = 0;
                            work.checkpoint_baseline = work.data.clone();
                            work.checkpoint_elapsed = std::time::Duration::ZERO;
                            work.checkpoint_last_tick = None;
                            work.notice = "Checkpoint restored locally; tasks remain stopped".into();
                        } else { work.notice = "Workspace changed; review checkpoint again".into(); }
                    }
                    Ok(CheckpointReply::Listed(items, invalid)) => {
                        let next = work.checkpoint_selection.and_then(|(_, seq)|
                            items.iter().rev().find(|i| i.sequence < seq)).or_else(|| items.last());
                        work.checkpoint_selection = next.map(|i| (i.slot, i.sequence));
                        work.checkpoint_preview = next.cloned();
                        work.notice = if invalid { "Invalid checkpoint slots were preserved".into() }
                            else if items.is_empty() { "No valid automatic checkpoints".into() } else { String::new() };
                    }
                    Err(e) => work.notice = e.into(),
                }
                return true;
            }
            Err(mpsc::TryRecvError::Disconnected) => {
                work.checkpoint_job = None;
                work.notice = "Checkpoint writer stopped".into();
                return true;
            }
            Err(mpsc::TryRecvError::Empty) => return false,
        }
    }
    if !work.data.checkpoint.enabled || !work.confirm.is_empty() {
        work.checkpoint_last_tick = None;
        work.checkpoint_elapsed = std::time::Duration::ZERO;
        return false;
    }
    if let Some(last) = work.checkpoint_last_tick.replace(now) {
        let delta = now.saturating_duration_since(last);
        if delta <= std::time::Duration::from_secs(3) {
            work.checkpoint_elapsed = work.checkpoint_elapsed.saturating_add(delta.min(std::time::Duration::from_secs(1)));
        }
    }
    let interval = std::time::Duration::from_secs(u64::from(work.data.checkpoint.minutes) * 60);
    if work.checkpoint_elapsed < interval || work.running.is_some() || work.capture
        || work.draft.is_some() || work.knowledge_dirty || !work.checkpoint_minutes_draft.is_empty() { return false; }
    work.checkpoint_elapsed = std::time::Duration::ZERO;
    if work.data == work.checkpoint_baseline || !work.data.valid() || !work.data.belongs_to(key) { return false; }
    if let Err(e) = start_checkpoint_job(work, key, CheckpointAction::Save) {
        work.notice = e.into();
    }
    true
}

// OpenAI-Codex_SourceCode03: The shell owns game selection and global emergency state.
#[derive(Default)]
pub(crate) struct EvaluationController {
    key: String,
    sessions: BTreeMap<String, Work>,
}

fn rate_text(rate: Option<f64>) -> String {
    rate.map_or_else(|| "—".into(), |v| format!("{v:.1}%"))
}

fn ui_text(lang: i32, en: &str, zh: &str) -> String {
    if matches!(lang, 5 | 6) {
        return super::v3_preferences::v3_lang_evaluation::lookup(en)
            .map_or_else(|| en.into(), |(ja, ko)| if lang == 5 { ja.into() } else { ko.into() });
    }
    if matches!(lang, 2..=4) { zh.into() } else { en.into() }
}

fn notice_text(lang: i32, value: &str) -> String {
    if let Some(count) = value.strip_prefix("Near cross-partition pairs: ") {
        let label = ui_text(lang, "Near cross-partition pairs: ", "跨組近似樣本配對：");
        return format!("{label}{count}");
    }
    let zh = match value {
        "Select a confirmed game" => "請先確認遊戲",
        "Set a valid goal and dataset first" => "請先設定有效目標與資料集",
        "Dataset is invalid or contains overlapping partitions" => "資料無效或分組重疊",
        "Training needs 12 samples with different actions" => "訓練需要至少 12 筆且操作值須有差異",
        "Select a model and a nonempty held-out partition" => "請選擇模型與非空白保留資料集",
        "Queue is paused" => "佇列已暫停",
        "Queue is empty" => "佇列為空",
        "Task queued" => "工作已排入佇列",
        "Task completed" => "工作已完成",
        "Queue paused" => "佇列已暫停",
        "Queue resumed" => "佇列已恢復，請手動執行下一項",
        "Stopped; queued tasks cancelled" => "已停止並取消待辦工作",
        "New snapshot saved" => "已保存新快照",
        "Snapshot loaded into the current session" => "已將快照載入目前工作階段",
        "Confirm replacement by repeating the action" => "請再次執行該操作以確認取代",
        "Apply or discard the dataset draft first" => "請先套用或捨棄資料草稿",
        "Dataset draft discarded" => "已捨棄資料草稿",
        "Manual sample entry started" => "已開始手動輸入樣本",
        "Manual sample entry stopped" => "已停止手動輸入樣本",
        "Sample added" => "已新增樣本",
        "Correction recorded; model unchanged" => "已記錄修正，現有模型未變更",
        "Correction requires a unique current sample and a different action" => "修正需要唯一的現有樣本及不同的操作值",
        "No dataset draft to apply" => "沒有待套用的資料草稿",
        "Select a model and valid coordinates" => "請選擇模型並輸入有效座標",
        "New knowledge draft" => "已建立知識草稿",
        "Save or discard the knowledge draft first" => "請先保存或捨棄知識草稿",
        "Knowledge revision saved locally" => "已在本機保存知識版本",
        "Knowledge entry is incomplete or full" => "知識資料不完整或已達上限",
        "Practice has no verified game binding; enter samples manually" => "練習資料沒有可信遊戲綁定，請手動輸入樣本",
        "Private storage required" => "需要私人本機儲存位置",
        "Unlock test data by repeating the action" => "請再次執行以解鎖測試資料",
        "Test data is locked" => "測試資料已鎖定",
        "Test data unlocked for one edit" => "測試資料已解鎖，可編輯一次",
        "Test data locked" => "測試資料已鎖定",
        "Skill version locked" => "技能版本已鎖定",
        "Unlock skill by repeating the action" => "請再次執行以解除技能鎖定",
        "Skill version unlocked" => "技能版本已解鎖",
        "Use a new segment and apply the dataset draft first" => "請先套用資料草稿並使用新片段名稱",
        "Stop manual sample entry first" => "請先停止手動輸入樣本",
        "Task cancelled" => "工作已取消",
        "Task history is full" => "工作歷史已滿",
        "Previous version selected locally" => "已在本機選回上一版本",
        "Task running" => "工作執行中",
        "A task is already running" => "已有工作執行中",
        "Cannot start local task" => "無法啟動本機工作",
        "Dataset applied" => "已套用資料集",
        "Practice rows imported into the selected partition" => "已將練習資料匯入所選分組",
        "Observation recorded" => "已記錄觀察結果",
        "Invalid observation" => "觀察結果無效，請核對版本、耗時、逾時及人工接管",
        "Candidate selected locally" => "已在本機選用候選模型",
        "Select comparable test scores first" => "請先選擇可比較的測試結果",
        "Candidate does not meet adoption conditions" => "候選模型未符合採用條件",
        "No model available" => "沒有可用模型",
        "Version limit reached" => "已達版本上限",
        "Queue limit reached" => "已達佇列上限",
        "Source selection limit reached" => "已達來源選擇上限",
        "Evaluation source or score limit is invalid" => "評估來源無效或已達結果數量上限",
        "No saved snapshots" => "沒有已保存的快照",
        "Snapshot not found" => "找不到快照",
        _ => return ui_text(lang, value, value),
    };
    ui_text(lang, value, zh)
}

impl EvaluationController {
    // The shell can use this before exit or an explicit data replacement.
    pub(crate) fn has_unsaved(&self) -> bool {
        self.sessions.values().any(|w| w.data != w.last_saved || w.draft.is_some() || w.knowledge_dirty || !w.checkpoint_minutes_draft.is_empty())
    }

    pub(crate) fn sync(&mut self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        let key = desk.get_game_key().to_string();
        let key = if valid_key(&key) && !desk.get_emergency() && desk.get_consented() { key } else { String::new() };
        if key != self.key {
            if let Some(old) = self.sessions.get_mut(game_id(&self.key).unwrap_or_default()) {
                old.capture = false;
                old.cancel_all();
                old.checkpoint_selection = None; old.checkpoint_preview = None;
                old.verified.clear();
                old.paused = true;
                old.notice = "Stopped; queued tasks cancelled".into();
                old.confirm.clear();
            }
            self.key = key;
            if !self.key.is_empty() {
                let work = self.sessions.entry(game_id(&self.key).unwrap_or_default().to_owned()).or_default();
                work.baseline = work.data.selection(&self.key).active.unwrap_or(0);
                work.replay_rows.clear(); work.replay_position = 0; work.replay_segment = 0;
            }
        }
        self.publish(ui);
    }

    pub(crate) fn stop(&mut self, ui: &DeskWindow) {
        if let Some(work) = self.sessions.get_mut(game_id(&self.key).unwrap_or_default()) {
            work.capture = false;
            work.cancel_all();
            work.verified.clear();
            work.paused = true;
            work.confirm.clear();
            work.notice = "Stopped; queued tasks cancelled".into();
        }
        self.key.clear();
        self.publish(ui);
    }

    fn publish(&self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        let view = ui.global::<EvaluationState>();
        let lang = match desk.get_locale_preview() {
            5 => 5, 6 => 6, _ => desk.get_lang(),
        };
        let enabled = !self.key.is_empty() && !desk.get_emergency() && desk.get_consented()
            && desk.get_game_key().as_str() == self.key;
        view.set_enabled(enabled);
        view.set_game(if enabled { desk.get_game_name() } else { SharedString::default() });
        let Some(work) = self.sessions.get(game_id(&self.key).unwrap_or_default()).filter(|_| enabled) else {
            view.set_goal("".into());
            view.set_success_rule("".into());
            view.set_failure_rule("".into());
            view.set_limits_rule("".into());
            view.set_timeout_rule("".into());
            view.set_retry_rule("".into());
            view.set_segment("".into());
            view.set_x("".into());
            view.set_y("".into());
            view.set_action_value("".into());
            view.set_environment("".into());
            view.set_scenario("".into());
            view.set_elapsed("".into());
            view.set_history("".into());
            view.set_observations("".into());
            view.set_capture(false);
            view.set_violation(false);
            view.set_timed_out(false);
            view.set_test_unlocked(false);
            view.set_skill_locked(false);
            view.set_revision_label("—".into());
            view.set_knowledge_title("".into());
            view.set_knowledge_reference("".into());
            view.set_knowledge_content("".into());
            view.set_knowledge_status("".into());
            view.set_knowledge_revision("".into());
            view.set_replay_text("".into());
            view.set_prediction("".into());
            view.set_checkpoint_enabled(false);
            view.set_checkpoint_working(false);
            view.set_checkpoint_minutes("".into());
            view.set_checkpoint_preview("".into());
            view.set_correction_action("".into());
            view.set_correction_history("".into());
            view.set_rows_text("".into());
            view.set_summary(ui_text(lang, "Confirm a game in the library to continue.", "請先在遊戲庫確認遊戲。").into());
            view.set_running(false);
            view.set_progress("".into());
            view.set_results("".into());
            view.set_queue("".into());
            view.set_notice("".into());
            view.set_version_label("—".into());
            view.set_baseline_label("—".into());
            return;
        };
        let selection = work.data.selection(&self.key);
        view.set_capture(work.capture);
        view.set_checkpoint_enabled(work.data.checkpoint.enabled);
        view.set_checkpoint_working(work.checkpoint_job.is_some());
        view.set_checkpoint_minutes(if work.checkpoint_minutes_draft.is_empty() {
            work.data.checkpoint.minutes.to_string()
        } else { work.checkpoint_minutes_draft.clone() }.into());
        let checkpoint_summary = work.checkpoint_preview.as_ref().map_or_else(
            || ui_text(lang, "No checkpoint selected", "尚未選擇檢查點"), |c|
            format!("#{} · {} · {} · {} {} · {} {} / {} {} / {} {} · {} {}",
                c.sequence, c.source_key, if c.locked { ui_text(lang, "Locked", "已鎖定") } else { ui_text(lang, "Unlocked", "未鎖定") },
                ui_text(lang, "UTC Unix ms", "UTC Unix 毫秒"), c.created_ms,
                c.rows, ui_text(lang, "samples", "樣本"), c.models, ui_text(lang, "models", "模型"),
                c.tasks, ui_text(lang, "tasks", "工作"), ui_text(lang, "slot", "位置"), c.slot));
        view.set_checkpoint_preview(checkpoint_summary.into());
        view.set_test_unlocked(work.test_unlocked);
        view.set_skill_locked(selection.locked_version.is_some());
        view.set_x(work.x.clone().into());
        view.set_y(work.y.clone().into());
        view.set_action_value(work.action.clone().into());
        view.set_running(work.running.is_some());
        view.set_progress(work.running.as_ref().filter(|r| !matches!(r.task.kind, TaskKind::Train))
            .map_or_else(String::new, |r| r.progress.load(Ordering::Relaxed).to_string()).into());
        view.set_goal(selection.goal.clone().into());
        view.set_success_rule(selection.rules.success.clone().into());
        view.set_failure_rule(selection.rules.failure.clone().into());
        view.set_limits_rule(selection.rules.limits.clone().into());
        view.set_timeout_rule(selection.rules.timeout_ms.clone().into());
        view.set_retry_rule(selection.rules.retries.clone().into());
        // Draft input remains separate from the applied dataset.
        view.set_rows_text(work.draft.clone().unwrap_or_else(||
            serde_json::to_string(&work.data.rows).unwrap_or_default()).into());
        view.set_segment(work.segment.clone().into());
        view.set_split(work.split as i32);
        view.set_priority(work.priority as i32);
        view.set_environment(work.environment.clone().into());
        view.set_scenario(work.scenario.clone().into());
        view.set_kind(work.kind as i32);
        view.set_outcome(work.outcome as i32);
        view.set_elapsed(work.elapsed.clone().into());
        view.set_violation(work.violation);
        view.set_timed_out(work.timeout);
        view.set_notice(notice_text(lang, &work.notice).into());
        let counts = |split| work.data.rows.iter().filter(|r| r.source_key == self.key && r.split == split).count();
        let summary = format!("{}\n{} / {} / {}\n{}",
            ui_text(lang, "Training / validation / test samples", "訓練／驗證／測試樣本"),
            counts(Split::Train), counts(Split::Validation), counts(Split::Test),
            ui_text(lang, "Active version", "現用版本"));
        view.set_summary(format!("{} {}", summary, selection.active.map_or_else(|| "—".into(), |v| v.to_string())).into());
        view.set_revision_label(if work.snapshot == 0 { "—".into() } else { work.snapshot.to_string().into() });
        view.set_version_label(if work.selected == 0 { "—".into() } else { work.selected.to_string().into() });
        view.set_baseline_label(if work.baseline == 0 { "—".into() } else { work.baseline.to_string().into() });
        let mut lines = Vec::new();
        for s in work.data.scores.iter().filter(|s| s.version == work.selected && s.scoped_to(&self.key)) {
            let n = s.correct + s.wrong + s.unknown;
            let accuracy = (n > 0).then(|| 100.0 * s.correct as f64 / n as f64);
            let split = if s.split == Split::Validation { ui_text(lang, "Validation", "驗證") } else { ui_text(lang, "Test", "測試") };
            lines.push(format!("{split} · {} {} / {} {} / {} {} · {}",
                s.correct, ui_text(lang, "correct", "正確"), s.wrong, ui_text(lang, "wrong", "錯誤"),
                s.unknown, ui_text(lang, "unknown", "未知"), rate_text(accuracy)));
            if !work.is_verified(&self.key, s.version, s.split) {
                lines.push(ui_text(lang, "Historical result · rerun to verify locally", "歷史結果，請重新執行以在本機驗證"));
            }
        }
        let counts = Counts::for_events(&work.data.events, &self.key, work.selected,
            &work.environment, &work.scenario, KINDS[work.kind]);
        let (decided, all) = counts.rates();
        lines.push(format!("{} {} / {} {} / {} {} / {} {} / {} {} / {} {}",
            ui_text(lang, "Success", "成功"), counts.success, ui_text(lang, "Failure", "失敗"), counts.failure,
            ui_text(lang, "Unknown", "未知"), counts.unknown, ui_text(lang, "Assisted", "人工協助"), counts.assisted,
            ui_text(lang, "Interrupted", "中斷"), counts.interrupted, ui_text(lang, "Invalid", "無效"), counts.invalid));
        lines.push(format!("{} {} · {} {}", ui_text(lang, "Decidable autonomy", "可判定自主成功率"), rate_text(decided),
            ui_text(lang, "All attempts", "全部測試自主完成比例"), rate_text(all)));
        let attempts = counts.success + counts.failure + counts.unknown + counts.assisted + counts.interrupted + counts.invalid;
        if attempts < 20 {
            lines.push(ui_text(lang, "Not rated · fewer than 20 recorded attempts", "尚未評級，記錄不足 20 次"));
        }
        if attempts >= 20 {
            let grade = if counts.success * 100 >= attempts * 95 { "S" }
                else if counts.success * 100 >= attempts * 85 { "A" }
                else if counts.success * 100 >= attempts * 75 { "B" }
                else if counts.success * 100 >= attempts * 60 { "C" }
                else if counts.success * 100 >= attempts * 40 { "D" } else { "E" };
            lines.push(format!("{} {grade}", ui_text(lang, "Manual observation grade", "手動觀察分級")));
        }
        let manual_gate = attempts >= 20 && counts.success * 5 >= attempts * 4
            && !work.data.events.iter().any(|e| e.source_key == self.key && e.version == work.selected && e.limit_violation);
        lines.push(if manual_gate {
            ui_text(lang, "Manual 20/80% threshold met; independent acceptance unverified", "手動記錄達 20 次及 80% 門檻，獨立驗收未驗證")
        } else {
            ui_text(lang, "Manual 20/80% threshold not met", "手動記錄未達 20 次及 80% 門檻")
        });
        if let Some(locked) = selection.locked_version {
            lines.push(format!("{} {locked}", ui_text(lang, "Locked skill version", "已鎖定技能版本")));
        }
        if let Some((a, b)) = work.comparable(&self.key) {
            let delta = (a.correct as i64) - (b.correct as i64);
            lines.push(format!("{} {delta:+}", ui_text(lang, "Test correct-count change", "測試正確筆數變化")));
        } else {
            lines.push(ui_text(lang, "No comparable test scores", "沒有可比較的測試結果"));
        }
        view.set_results(lines.join("\n").into());
        let mut queue = if work.paused { ui_text(lang, "Paused", "已暫停") } else { ui_text(lang, "Waiting for explicit execution", "等待手動執行") };
        let mut tasks: Vec<_> = work.queue.iter().collect();
        tasks.sort_by_key(|t| (std::cmp::Reverse(t.priority), t.id));
        for t in tasks {
            queue.push_str(&format!("\n#{} · {} · {}", t.id, t.priority, match t.kind {
                TaskKind::Train => ui_text(lang, "Train", "訓練"),
                TaskKind::Validate => ui_text(lang, "Validate", "驗證"),
                TaskKind::Test => ui_text(lang, "Test", "測試"),
            }));
        }
        view.set_queue(queue.into());
        let mut history = Vec::new();
        for h in work.data.history.iter().rev().skip(work.history_page * 30).take(30) {
            history.push(format!("#{} · {} · {} · {} · {}",
                h.id, priority_text(lang, h.priority), task_text(lang, h.kind), status_text(lang, h.status), h.source_key));
        }
        view.set_history(format!("{} {}\n{}", ui_text(lang, "Page", "頁"), work.history_page + 1, history.join("\n")).into());
        let mut observations = Vec::new();
        for e in work.data.events.iter().rev().filter(|e| e.version == work.selected).skip(work.observation_page * 30).take(30) {
            observations.push(format!("{} · {} · {} · {} · {} · {} ms{}",
                e.source_key, e.environment, e.scenario, e.kind, outcome_text(lang, &e.outcome), e.elapsed_ms,
                if e.timeout { ui_text(lang, " · timeout", " · 逾時") } else { String::new() }));
        }
        view.set_observations(format!("{} {}\n{}", ui_text(lang, "Page", "頁"), work.observation_page + 1, observations.join("\n")).into());
        view.set_knowledge_title(work.knowledge_draft.title.clone().into());
        view.set_knowledge_reference(work.knowledge_draft.reference.clone().into());
        view.set_knowledge_content(work.knowledge_draft.content.clone().into());
        view.set_knowledge_status(match work.knowledge_draft.status {
            KnowledgeStatus::Draft => ui_text(lang, "Draft", "草稿"),
            KnowledgeStatus::Reviewed => ui_text(lang, "Reviewed", "已審閱"),
            KnowledgeStatus::Retired => ui_text(lang, "Retired", "已停用"),
        }.into());
        view.set_knowledge_revision(work.knowledge_draft.parent.map_or_else(
            || ui_text(lang, "New entry", "新項目"), |n| format!("#{n}")).into());
        let replay = work.replay_rows.get(work.replay_position).map_or_else(
            || ui_text(lang, "No demonstration samples selected", "尚未選擇示範樣本"), |r|
            format!("{} · {} · {:?} · {}/{} · X {} · Y {} · {} {}",
                r.source_key, r.segment, r.split, work.replay_position + 1, work.replay_rows.len(),
                r.x, r.y, ui_text(lang, "action", "操作"), r.action));
        view.set_replay_text(replay.into());
        view.set_correction_action(work.correction_action.clone().into());
        let corrections: Vec<_> = work.data.corrections.iter().rev().take(20).map(|c|
            format!("{} · {} ms · {} → {} · {}", c.source_key, c.at_ms, c.before.action, c.after.action, c.before.segment)
        ).collect();
        view.set_correction_history(corrections.join("\n").into());
        view.set_prediction(if work.prediction_checked {
            work.prediction.map_or_else(|| ui_text(lang, "No confident prediction", "沒有可信預測"), |v| format!("{v:.3}"))
        } else { ui_text(lang, "Not evaluated", "尚未評估") }.into());
    }

    pub(crate) fn handle(&mut self, ui: &DeskWindow, op: &str, value: &str) {
        let desk = ui.global::<Desk>();
        let current = desk.get_game_key().to_string();
        if current != self.key || desk.get_emergency() || !desk.get_consented() { self.sync(ui); }
        if self.key.is_empty() { return; }
        let key = self.key.clone();
        let work = self.sessions.get_mut(game_id(&key).expect("validated game key")).expect("active game session");
        if matches!(op, "eval-goal" | "eval-rows" | "eval-segment" | "eval-environment" | "eval-scenario" | "eval-elapsed" | "eval-x" | "eval-y" | "eval-action-value" | "eval-success-rule" | "eval-failure-rule" | "eval-limits-rule" | "eval-timeout-rule" | "eval-retry-rule") { work.confirm.clear(); }
        match op {
            "eval-success-rule" | "eval-failure-rule" | "eval-limits-rule" | "eval-timeout-rule" | "eval-retry-rule" | "eval-goal" => {
                let limit = match op { "eval-timeout-rule" => 12, "eval-retry-rule" => 10, _ => 160 };
                if value.len() <= limit && !value.chars().any(char::is_control) {
                    if let Some(selection) = work.data.selection_mut(&key) {
                        match op {
                            "eval-success-rule" => selection.rules.success = value.into(),
                            "eval-failure-rule" => selection.rules.failure = value.into(),
                            "eval-limits-rule" => selection.rules.limits = value.into(),
                            "eval-timeout-rule" => selection.rules.timeout_ms = value.into(),
                            "eval-retry-rule" => selection.rules.retries = value.into(),
                            _ => selection.goal = value.into(),
                        }
                    } else { work.notice = "Source selection limit reached".into(); }
                }
                return;
            }
            "eval-correction-action" => { if value.len() <= 32 { work.correction_action = value.into(); } return; }
            "eval-checkpoint-minutes" => {
                if value.len() <= 4 { work.checkpoint_minutes_draft = value.into(); work.confirm.clear(); }
                return;
            }
            "eval-knowledge-title" => { if value.len() <= 80 { work.knowledge_draft.title = value.into(); work.knowledge_dirty = true; work.confirm.clear(); } return; }
            "eval-knowledge-reference" => { if value.len() <= 120 { work.knowledge_draft.reference = value.into(); work.knowledge_dirty = true; work.confirm.clear(); } return; }
            "eval-knowledge-content" => { if value.len() <= 2048 { work.knowledge_draft.content = value.into(); work.knowledge_dirty = true; work.confirm.clear(); } return; }
            "eval-rows" => { if !work.capture && value.len() <= 512 * 1024 { work.draft = Some(value.into()); } return; }
            "eval-segment" => { if !work.capture && value.len() <= 80 { work.segment = value.into(); } return; }
            "eval-x" => { if value.len() <= 32 { work.x = value.into(); work.prediction_checked = false; } return; }
            "eval-y" => { if value.len() <= 32 { work.y = value.into(); work.prediction_checked = false; } return; }
            "eval-action-value" => { if value.len() <= 32 { work.action = value.into(); } return; }
            "eval-environment" => { if value.len() <= 80 { work.environment = value.into(); } return; }
            "eval-scenario" => { if value.len() <= 80 { work.scenario = value.into(); } return; }
            "eval-elapsed" => { if value.len() <= 12 { work.elapsed = value.into(); } return; }
            _ => (),
        }
        let checkpoint_changed = op == "eval-poll" && desk.get_page() == 9 && !desk.get_busy()
            && !desk.get_confirming() && desk.get_transfer_review().is_empty() && poll_checkpoint(work, &key);
        let previous_confirm = work.confirm.clone();
        if op != "eval-poll" { work.confirm.clear(); }
        match op {
            "eval-checkpoint-reset" => {
                if let Some(job) = work.checkpoint_job.as_mut() {
                    job.abandoned = true;
                    job.cancel.store(true, Ordering::Relaxed);
                }
                work.checkpoint_preview = None; work.checkpoint_selection = None;
                work.checkpoint_last_tick = None;
                work.checkpoint_elapsed = std::time::Duration::ZERO;
            }
            "eval-checkpoint-toggle" => {
                work.data.checkpoint.enabled = !work.data.checkpoint.enabled;
                if !work.data.checkpoint.enabled {
                    if let Some(job) = work.checkpoint_job.as_ref().filter(|j| j.data.is_some()) {
                        job.cancel.store(true, Ordering::Relaxed);
                    }
                }
                work.checkpoint_last_tick = None;
                work.checkpoint_elapsed = std::time::Duration::ZERO;
                work.notice = "Checkpoint policy updated; save a snapshot to retain it".into();
            }
            "eval-checkpoint-apply" => {
                if let Ok(minutes) = work.checkpoint_minutes_draft.parse::<u32>() {
                    if (1..=1440).contains(&minutes) {
                        work.data.checkpoint.minutes = minutes;
                        work.checkpoint_minutes_draft.clear();
                        work.checkpoint_last_tick = None;
                        work.checkpoint_elapsed = std::time::Duration::ZERO;
                        work.notice = "Checkpoint policy updated; save a snapshot to retain it".into();
                    } else { work.notice = "Checkpoint interval must be 1 to 1440 minutes".into(); }
                } else { work.notice = "Checkpoint interval must be 1 to 1440 minutes".into(); }
            }
            "eval-checkpoint-browse" => {
                if let Err(e) = start_checkpoint_job(work, &key, CheckpointAction::Browse) { work.notice = e.into(); }
                else { work.notice = "Checkpoint reader started".into(); }
            }
            "eval-checkpoint-lock" | "eval-checkpoint-restore" if work.checkpoint_preview.is_none() => {
                work.notice = "Select a checkpoint to review first".into();
            }
            "eval-checkpoint-lock" | "eval-checkpoint-restore" if work.running.is_some() || work.capture
                || work.checkpoint_job.is_some() || work.draft.is_some() || work.knowledge_dirty
                || !work.checkpoint_minutes_draft.is_empty() => {
                work.notice = "Stop current work before changing checkpoints".into();
            }
            "eval-checkpoint-lock" | "eval-checkpoint-restore" if previous_confirm != op => {
                work.confirm = op.into();
                work.notice = "Confirm replacement by repeating the action".into();
            }
            "eval-checkpoint-lock" | "eval-checkpoint-restore" => {
                if let Some(summary) = work.checkpoint_preview.clone() {
                    if op == "eval-checkpoint-lock" {
                        if let Err(e) = start_checkpoint_job(work, &key, CheckpointAction::ToggleLock(summary.slot, summary.sequence)) {
                            work.notice = e.into();
                        } else { work.notice = "Checkpoint writer started".into(); }
                    } else if let Err(e) = start_checkpoint_job(work, &key, CheckpointAction::Restore(summary.slot, summary.sequence, summary.locked)) {
                        work.notice = e.into();
                    } else { work.notice = "Checkpoint reader started".into(); }
                }
            }
            "eval-history-page" => {
                let pages = work.data.history.len().div_ceil(30).max(1);
                work.history_page = (work.history_page + 1) % pages;
            }
            "eval-observation-page" => {
                let count = work.data.events.iter().filter(|e| e.version == work.selected).count();
                work.observation_page = (work.observation_page + 1) % count.div_ceil(30).max(1);
            }
            "eval-predict" => {
                let coordinates = (work.x.parse::<f64>(), work.y.parse::<f64>());
                work.prediction_checked = false;
                work.prediction = None;
                if let (Ok(x), Ok(y)) = coordinates {
                    if x.is_finite() && y.is_finite() && x.abs() <= 1e6 && y.abs() <= 1e6 {
                        if let Some(model) = work.data.model(work.selected) {
                            work.prediction = model.predict(x, y);
                            work.prediction_checked = true;
                        }
                    }
                }
                if !work.prediction_checked { work.notice = "Select a model and valid coordinates".into(); }
            }
            "eval-overlap" => {
                let count = near_overlap(&work.data.rows);
                work.notice = format!("Near cross-partition pairs: {count}");
            }
            "eval-knowledge-new" | "eval-knowledge-next" if work.knowledge_dirty && previous_confirm != op => {
                work.confirm = op.into();
                work.notice = "Confirm replacement by repeating the action".into();
            }
            "eval-knowledge-new" => {
                work.knowledge_dirty = false;
                work.knowledge_draft = KnowledgeDraft::default();
                work.notice = "New knowledge draft".into();
            }
            "eval-knowledge-next" => {
                if !work.data.knowledge.is_empty() {
                    work.knowledge_index = if work.knowledge_draft.parent.is_none() { 0 }
                        else { (work.knowledge_index + 1) % work.data.knowledge.len() };
                    work.knowledge_draft = KnowledgeDraft::from(&work.data.knowledge[work.knowledge_index]);
                    work.knowledge_dirty = false;
                }
            }
            "eval-knowledge-status" => {
                work.knowledge_dirty = true;
                work.knowledge_draft.status = match work.knowledge_draft.status {
                    KnowledgeStatus::Draft => KnowledgeStatus::Reviewed,
                    KnowledgeStatus::Reviewed => KnowledgeStatus::Retired,
                    KnowledgeStatus::Retired => KnowledgeStatus::Draft,
                };
            }
            "eval-knowledge-save" => {
                let time = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)
                    .ok().and_then(|d| u64::try_from(d.as_millis()).ok());
                let d = &work.knowledge_draft;
                let entry = Knowledge { source_key: key.clone(), revision: work.data.knowledge.len() + 1,
                    parent: d.parent, title: d.title.clone(), reference: d.reference.clone(),
                    content: d.content.clone(), status: d.status.clone(), updated_ms: time.unwrap_or(0) };
                if time.is_some() && work.data.knowledge.len() < 128 && entry.valid() {
                    work.data.knowledge.push(entry);
                    work.knowledge_index = work.data.knowledge.len() - 1;
                    work.knowledge_draft = KnowledgeDraft::from(&work.data.knowledge[work.knowledge_index]);
                    work.knowledge_dirty = false;
                    work.notice = "Knowledge revision saved locally".into();
                } else { work.notice = "Knowledge entry is incomplete or full".into(); }
            }
            "eval-replay-select" => {
                let mut groups: Vec<(&str, &str, Split)> = Vec::new();
                for r in work.data.rows.iter().filter(|r| r.source_key == key) {
                    let group = (r.source_key.as_str(), r.segment.as_str(), r.split);
                    if !groups.contains(&group) { groups.push(group); }
                }
                if !groups.is_empty() {
                    work.replay_segment = if work.replay_rows.is_empty() { 0 }
                        else { (work.replay_segment + 1) % groups.len() };
                    let group = groups[work.replay_segment];
                    work.replay_rows = work.data.rows.iter().filter(|r|
                        r.source_key == key && (r.source_key.as_str(), r.segment.as_str(), r.split) == group).cloned().collect();
                } else { work.replay_rows.clear(); }
                work.replay_position = 0;
            }
            "eval-correct" => {
                let before = work.replay_rows.get(work.replay_position).filter(|r| r.source_key == key).cloned();
                let action = work.correction_action.parse::<f64>().ok()
                    .filter(|v| v.is_finite() && (-1.0..=1.0).contains(v));
                let time = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)
                    .ok().and_then(|d| u64::try_from(d.as_millis()).ok());
                if let (Some(before), Some(action), Some(at_ms)) = (before, action, time) {
                    let matches: Vec<_> = work.data.rows.iter().enumerate()
                        .filter(|(_, row)| **row == before).map(|(i, _)| i).collect();
                    if before.split == Split::Test && !work.test_unlocked {
                        work.notice = "Test data is locked".into();
                    } else if matches.len() == 1 && work.data.corrections.len() < 200 && before.action != action {
                        let mut after = before.clone();
                        after.action = action;
                        let correction = Correction { source_key: key.clone(), at_ms,
                            version: (work.selected != 0).then_some(work.selected), before, after: after.clone() };
                        if correction.valid() {
                            work.data.rows[matches[0]] = after.clone();
                            work.data.corrections.push(correction);
                            work.replay_rows[work.replay_position] = after;
                            work.verified.clear(); work.test_unlocked = false;
                            work.notice = "Correction recorded; model unchanged".into();
                        }
                    } else { work.notice = "Correction requires a unique current sample and a different action".into(); }
                } else { work.notice = "Correction requires a unique current sample and a different action".into(); }
            }
            "eval-replay-next" => {
                if !work.replay_rows.is_empty() {
                    work.replay_position = (work.replay_position + 1) % work.replay_rows.len();
                }
            }
            "eval-replay-previous" => {
                if !work.replay_rows.is_empty() {
                    work.replay_position = (work.replay_position + work.replay_rows.len() - 1) % work.replay_rows.len();
                }
            }
            "eval-test-lock" if work.capture => { work.notice = "Stop manual sample entry first".into(); }
            "eval-test-lock" => {
                if work.test_unlocked {
                    work.test_unlocked = false;
                    work.notice = "Test data locked".into();
                } else if previous_confirm != op {
                    work.confirm = op.into();
                    work.notice = "Unlock test data by repeating the action".into();
                } else {
                    work.test_unlocked = true;
                    work.notice = "Test data unlocked for one edit".into();
                }
            }
            "eval-skill-lock" => {
                if work.data.selection(&key).locked_version.is_some() {
                    if previous_confirm != op {
                        work.confirm = op.into();
                        work.notice = "Unlock skill by repeating the action".into();
                    } else if let Some(selection) = work.data.selection_mut(&key) {
                        selection.locked_version = None;
                        work.notice = "Skill version unlocked".into();
                    }
                } else if work.data.model(work.selected).is_some() {
                    let version = work.selected;
                    if let Some(selection) = work.data.selection_mut(&key) {
                        selection.locked_version = Some(version);
                        work.notice = "Skill version locked".into();
                    } else { work.notice = "Source selection limit reached".into(); }
                } else { work.notice = "No model available".into(); }
            }
            "eval-split" if !work.capture => work.split = (work.split + 1) % 3,
            "eval-capture-start" => {
                if work.split == 2 && !work.test_unlocked && work.data.rows.iter().any(|r| r.source_key == key && r.split == Split::Test) {
                    work.notice = "Test data is locked".into();
                } else if work.draft.is_none() && valid_label(&work.segment, 80)
                    && !work.data.rows.iter().any(|r| r.source_key == key && r.segment == work.segment) {
                    work.capture = true;
                    work.notice = "Manual sample entry started".into();
                } else { work.notice = "Use a new segment and apply the dataset draft first".into(); }
            }
            "eval-capture-add" => {
                let values = (work.x.parse::<f64>(), work.y.parse::<f64>(), work.action.parse::<f64>());
                if let (true, Ok(x), Ok(y), Ok(action)) = (work.capture, values.0, values.1, values.2) {
                    let mut rows = work.data.rows.clone();
                    rows.push(Row { source_key: key.clone(), segment: work.segment.clone(),
                        split: [Split::Train, Split::Validation, Split::Test][work.split], x, y, action });
                    if valid_rows(&rows) {
                        work.data.rows = rows;
                        work.verified.clear(); work.replay_rows.clear();
                        work.notice = "Sample added".into();
                    } else { work.notice = "Dataset is invalid or contains overlapping partitions".into(); }
                } else { work.notice = "Dataset is invalid or contains overlapping partitions".into(); }
            }
            "eval-capture-stop" => {
                work.capture = false;
                work.test_unlocked = false;
                work.notice = "Manual sample entry stopped".into();
            }
            "eval-priority" => work.priority = (work.priority + 1) % 4,
            "eval-kind" => work.kind = (work.kind + 1) % KINDS.len(),
            "eval-outcome" => work.outcome = (work.outcome + 1) % 6,
            "eval-violation" => work.violation = !work.violation,
            "eval-timeout" => work.timeout = !work.timeout,
            "eval-revision" => {
                match storage_dir().and_then(|d| revisions(&d, &key)) {
                    Ok(list) if !list.is_empty() => {
                        work.snapshot = list.iter().copied().find(|n| *n > work.snapshot).unwrap_or(list[0]);
                    }
                    Ok(_) => work.notice = "No saved snapshots".into(),
                    Err(e) => work.notice = e.into(),
                }
            }
            "eval-version" => { work.selected = next_version(&work.data, work.selected); work.prediction_checked = false; work.observation_page = 0; }
            "eval-baseline" => work.baseline = next_version(&work.data, work.baseline),
            "eval-apply" if work.draft.is_none() => { work.notice = "No dataset draft to apply".into(); }
            "eval-apply" if work.capture => { work.notice = "Stop manual sample entry first".into(); }
            "eval-apply" => {
                let parsed = serde_json::from_str::<Vec<Row>>(work.draft.as_deref().unwrap_or("[]")).map(|mut rows| {
                    for row in &mut rows { if row.source_key.is_empty() { row.source_key = key.clone(); } }
                    rows
                });
                match parsed {
                    Ok(rows) if !work.test_unlocked && work.data.rows.iter().any(|r| r.source_key == key && r.split == Split::Test)
                        && !same_source_test_rows(&key, &work.data.rows, &rows) => {
                        work.notice = "Test data is locked".into();
                    }
                    Ok(rows) if valid_rows(&rows) && rows.iter().all(|r| game_id(&r.source_key) == game_id(&key)
                        && (r.source_key == key || work.data.rows.contains(r)))
                        && work.data.rows.iter().filter(|r| r.source_key != key).eq(rows.iter().filter(|r| r.source_key != key)) => {
                        if !work.data.rows.is_empty() && work.data.rows != rows && previous_confirm != op {
                            work.confirm = op.into();
                            work.notice = "Confirm replacement by repeating the action".into();
                        } else {
                            work.data.rows = rows;
                            work.verified.clear(); work.replay_rows.clear();
                            work.test_unlocked = false;
                            work.draft = None;
                            work.notice = "Dataset applied".into();
                        }
                    }
                    _ => work.notice = "Dataset is invalid or contains overlapping partitions".into(),
                }
            }
            "eval-import-practice" => {
                work.notice = "Practice has no verified game binding; enter samples manually".into();
            }
            "eval-discard" => { work.draft = None; work.notice = "Dataset draft discarded".into(); }
            "eval-train" | "eval-validate" | "eval-test" if work.capture => {
                work.notice = "Stop manual sample entry first".into();
            }
            "eval-train" | "eval-validate" | "eval-test" if work.draft.is_some() => {
                work.notice = "Apply or discard the dataset draft first".into();
            }
            "eval-train" | "eval-validate" | "eval-test" => {
                let kind = match op { "eval-train" => TaskKind::Train, "eval-validate" => TaskKind::Validate, _ => TaskKind::Test };
                let source_rows: Vec<_> = work.data.rows.iter().filter(|r| r.source_key == key).cloned().collect();
                let selection = work.data.selection(&key);
                let eligible = match kind {
                    TaskKind::Train => Model::fit(&key, 1, &selection.goal, &selection.rules, &source_rows).is_some(),
                    TaskKind::Validate | TaskKind::Test => work.data.model(work.selected).is_some()
                        && work.data.rows.iter().any(|r| r.source_key == key && r.split == if matches!(kind, TaskKind::Validate) { Split::Validation } else { Split::Test }),
                };
                if work.queue.len() >= 32 { work.notice = "Queue limit reached".into(); }
                else if !eligible {
                    work.notice = if matches!(kind, TaskKind::Train) { "Training needs 12 samples with different actions" }
                        else { "Select a model and a nonempty held-out partition" }.into();
                } else {
                    if work.data.history.len() >= 200 {
                        if let Some(i) = work.data.history.iter().position(|h| matches!(h.status,
                            TaskStatus::Completed | TaskStatus::Cancelled | TaskStatus::Failed | TaskStatus::Interrupted)) {
                            work.data.history.remove(i);
                        } else { work.notice = "Task history is full".into(); self.publish(ui); return; }
                    }
                    work.next_id = work.next_id.saturating_add(1);
                    work.data.history.push(TaskRecord { id: work.next_id, source_key: key.clone(),
                        priority: work.priority, kind, status: TaskStatus::Queued,
                        version: if matches!(kind, TaskKind::Train) { None } else { Some(work.selected) } });
                    work.queue.push(Task { id: work.next_id, priority: work.priority, kind,
                        goal: selection.goal, rules: selection.rules, rows: source_rows,
                        version: if matches!(kind, TaskKind::Train) { None } else { Some(work.selected) } });
                    work.notice = "Task queued".into();
                }
            }
            "eval-pause" => {
                work.paused = !work.paused;
                if work.paused {
                    if let Some(r) = work.running.take() {
                        r.cancel();
                        work.data.mark(r.task.id, TaskStatus::Paused, None);
                        work.queue.push(r.task);
                    }
                }
                work.notice = if work.paused { "Queue paused" } else { "Queue resumed" }.into();
            }
            "eval-run" => {
                if work.paused { work.notice = "Queue is paused".into(); }
                else if work.running.is_some() { work.notice = "A task is already running".into(); }
                else if work.queue.is_empty() { work.notice = "Queue is empty".into(); }
                else {
                    let index = (0..work.queue.len()).min_by_key(|&i| (std::cmp::Reverse(work.queue[i].priority), work.queue[i].id)).unwrap();
                    let task = work.queue.remove(index);
                    if matches!(task.kind, TaskKind::Train) && work.data.models.len() >= MAX_VERSIONS {
                        work.data.mark(task.id, TaskStatus::Failed, None);
                        work.notice = "Version limit reached".into();
                    } else {
                        let model = task.version.and_then(|v| work.data.model(v)).cloned();
                        let version = work.data.models.len() as u32 + 1;
                        let job = task.clone();
                        let source = key.clone();
                        let cancel = Arc::new(AtomicBool::new(false));
                        let progress = Arc::new(AtomicUsize::new(0));
                        let worker_cancel = cancel.clone();
                        let worker_progress = progress.clone();
                        let (tx, rx) = mpsc::channel();
                        let spawn = std::thread::Builder::new().name("shadowplayer-local-evaluation".into()).spawn(move || {
                            let result = if worker_cancel.load(Ordering::Relaxed) { Completion::Failed } else {
                                match job.kind {
                                    TaskKind::Train => Model::fit(&source, version, &job.goal, &job.rules, &job.rows)
                                        .map_or(Completion::Failed, Completion::Trained),
                                    TaskKind::Validate | TaskKind::Test => {
                                        let split = if matches!(job.kind, TaskKind::Validate) { Split::Validation } else { Split::Test };
                                        model.as_ref().and_then(|m| score(&source, m, &job.rows, split, &worker_cancel, &worker_progress))
                                            .map_or(Completion::Failed, Completion::Scored)
                                    }
                                }
                            };
                            let _ = tx.send(result);
                        });
                        if spawn.is_ok() {
                            work.data.mark(task.id, TaskStatus::Running, None);
                            work.running = Some(Running { task, cancel, progress, reply: rx });
                            work.notice = "Task running".into();
                        } else { work.data.mark(task.id, TaskStatus::Failed, None); work.notice = "Cannot start local task".into(); }
                    }
                }
            }
            "eval-poll" => {
                let Some(running) = work.running.as_ref() else {
                    if checkpoint_changed { self.publish(ui); }
                    return;
                };
                let result = match running.reply.try_recv() {
                    Ok(result) => result,
                    Err(mpsc::TryRecvError::Empty) => {
                        if !matches!(running.task.kind, TaskKind::Train) {
                            ui.global::<EvaluationState>().set_progress(running.progress.load(Ordering::Relaxed).to_string().into());
                        }
                        if checkpoint_changed { self.publish(ui); }
                        return;
                    }
                    Err(mpsc::TryRecvError::Disconnected) => Completion::Failed,
                };
                let task_id = running.task.id;
                work.running = None;
                match result {
                    Completion::Trained(model) => {
                        work.data.mark(task_id, TaskStatus::Completed, Some(model.version));
                        work.selected = model.version;
                        work.prediction_checked = false; work.observation_page = 0;
                        work.data.models.push(model);
                        work.notice = "Task completed".into();
                    }
                    Completion::Scored(result) => {
                        let exists = work.data.scores.iter().any(|s| s.source_key == result.source_key
                            && s.version == result.version && s.split == result.split);
                        if !result.scoped_to(&key) || (!exists && work.data.scores.len() >= MAX_SCORES) {
                            work.data.mark(task_id, TaskStatus::Failed, None);
                            work.notice = "Evaluation source or score limit is invalid".into();
                            self.publish(ui);
                            return;
                        }
                        if work.data.rows.iter().filter(|r| r.source_key == key && r.split == result.split).eq(result.dataset.iter()) {
                            work.verified.retain(|(source, v, split)| !(source == &key && *v == result.version && *split == result.split));
                            work.verified.push((key.clone(), result.version, result.split));
                        }
                        work.data.mark(task_id, TaskStatus::Completed, Some(result.version));
                        work.data.scores.retain(|s| !(s.source_key == result.source_key && s.version == result.version && s.split == result.split));
                        work.data.scores.push(result);
                        work.notice = "Task completed".into();
                    }
                    Completion::Failed => {
                        work.data.mark(task_id, TaskStatus::Failed, None);
                        work.notice = "Dataset is invalid or contains overlapping partitions".into();
                    }
                }
            }
            "eval-cancel" => {
                if let Some(r) = work.running.take() {
                    r.cancel(); work.data.mark(r.task.id, TaskStatus::Cancelled, None);
                } else if let Some(i) = (0..work.queue.len()).min_by_key(|&i|
                    (std::cmp::Reverse(work.queue[i].priority), work.queue[i].id)) {
                    let task = work.queue.remove(i);
                    work.data.mark(task.id, TaskStatus::Cancelled, None);
                }
                work.notice = "Task cancelled".into();
            }
            "eval-stop" => {
                work.capture = false;
                work.cancel_all(); work.paused = true;
                work.notice = "Stopped; queued tasks cancelled".into();
            }
            "eval-save" if work.checkpoint_job.is_some() => { work.notice = "Checkpoint writer is busy".into(); }
            "eval-save" if work.knowledge_dirty => { work.notice = "Save or discard the knowledge draft first".into(); }
            "eval-save" if work.capture => { work.notice = "Stop manual sample entry first".into(); }
            "eval-save" if work.draft.is_some() => { work.notice = "Apply or discard the dataset draft first".into(); }
            "eval-save" if work.running.is_some() => { work.notice = "A task is already running".into(); }
            "eval-save" => match save(&key, &work.data) {
                Ok(rev) => {
                    work.snapshot = rev; work.last_saved = work.data.clone();
                    work.checkpoint_baseline = work.data.clone();
                    work.notice = "New snapshot saved".into();
                }
                Err(e) => work.notice = e.into(),
            },
            "eval-load" if work.checkpoint_job.is_some() => { work.notice = "Checkpoint writer is busy".into(); }
            "eval-load" if work.capture => { work.notice = "Stop manual sample entry first".into(); }
            "eval-load" if work.running.is_some() => { work.notice = "A task is already running".into(); }
            "eval-load" => {
                if previous_confirm != op && (work.knowledge_dirty || work.draft.is_some() || work.data != Session::default()) {
                    work.confirm = op.into(); work.notice = "Confirm replacement by repeating the action".into();
                } else {
                    match load(&key, (work.snapshot != 0).then_some(work.snapshot)) {
                        Ok(snapshot) => {
                            work.data = snapshot.data; work.snapshot = snapshot.revision;
                            for record in &mut work.data.history {
                                if matches!(record.status, TaskStatus::Queued | TaskStatus::Running | TaskStatus::Paused) {
                                    record.status = TaskStatus::Interrupted;
                                }
                            }
                            work.next_id = work.data.history.iter().map(|r| r.id).max().unwrap_or(0);
                            work.selected = work.data.models.last().map_or(0, |m| m.version);
                            work.baseline = work.data.selection(&key).active.unwrap_or(0);
                            work.queue.clear(); work.paused = true; work.draft = None; work.test_unlocked = false;
                            work.last_saved = work.data.clone(); work.knowledge_dirty = false;
                            work.checkpoint_baseline = work.data.clone();
                            work.checkpoint_elapsed = std::time::Duration::ZERO;
                            work.checkpoint_last_tick = None;
                            work.checkpoint_minutes_draft.clear();
                            work.knowledge_draft = KnowledgeDraft::default(); work.knowledge_index = 0;
                            work.replay_rows.clear(); work.replay_position = 0; work.replay_segment = 0;
                            work.verified.clear(); work.prediction_checked = false;
                            work.history_page = 0; work.observation_page = 0;
                            work.notice = "Snapshot loaded into the current session".into();
                        }
                        Err(e) => work.notice = e.into(),
                    }
                }
            }
            "eval-record" => {
                let elapsed = work.elapsed.parse::<u64>().ok().filter(|v| *v <= 86_400_000);
                if work.data.events.len() < MAX_EVENTS && work.data.model(work.selected).is_some()
                    && valid_label(&work.environment, 80) && valid_label(&work.scenario, 80) && elapsed.is_some() {
                    let event = Event { source_key: key.clone(), version: work.selected, environment: work.environment.clone(),
                        scenario: work.scenario.clone(), kind: KINDS[work.kind].into(),
                        outcome: OUTCOMES[work.outcome].clone(), elapsed_ms: elapsed.unwrap(), limit_violation: work.violation,
                        timeout: work.timeout };
                    if work.data.model(work.selected).is_some_and(|m| event.valid_for(m)) {
                        work.data.events.push(event);
                        work.observation_page = 0;
                        work.notice = "Observation recorded".into();
                    } else { work.notice = "Invalid observation".into(); }
                } else { work.notice = "Invalid observation".into(); }
            }
            "eval-rollback" => {
                if let Some(previous) = work.data.selection(&key).previous_active {
                    if previous_confirm != op {
                        work.confirm = op.into(); work.notice = "Confirm replacement by repeating the action".into();
                    } else if work.data.model(previous).is_some() {
                        if let Some(selection) = work.data.selection_mut(&key) {
                            let current = selection.active.replace(previous);
                            selection.previous_active = current;
                            work.selected = previous;
                            work.prediction_checked = false; work.observation_page = 0;
                            work.notice = "Previous version selected locally".into();
                        }
                    }
                } else { work.notice = "No model available".into(); }
            }
            "eval-adopt" => {
                let selection = work.data.selection(&key);
                let enough = work.scoped_score(&key, work.selected, Split::Test).is_some()
                    && work.scoped_score(&key, work.selected, Split::Validation).is_some()
                    && !work.data.events.iter().any(|e| e.source_key == key && e.version == work.selected && e.limit_violation);
                let fresh = work.is_verified(&key, work.selected, Split::Validation)
                    && work.is_verified(&key, work.selected, Split::Test)
                    && work.data.model(work.selected).is_some_and(|m| m.goal == selection.goal && m.rules == selection.rules);
                let comparable = selection.active.map_or(true, |active| {
                    work.is_verified(&key, active, Split::Test) && work.comparable_versions(&key, work.selected, active).is_some_and(|(a,b)| a.correct >= b.correct && a.unknown <= b.unknown)
                });
                let locked_ok = selection.locked_version.map_or(true, |locked| {
                    work.is_verified(&key, locked, Split::Test) && work.comparable_versions(&key, work.selected, locked)
                        .is_some_and(|(candidate, baseline)| candidate.correct >= baseline.correct
                            && candidate.unknown <= baseline.unknown)
                });
                if enough && fresh && comparable && locked_ok && work.data.model(work.selected).is_some() {
                    let version = work.selected;
                    if let Some(selection) = work.data.selection_mut(&key) {
                        if selection.active != Some(version) {
                            selection.previous_active = selection.active;
                            selection.active = Some(version);
                        }
                        work.notice = "Candidate selected locally".into();
                    } else { work.notice = "Source selection limit reached".into(); }
                } else { work.notice = "Candidate does not meet adoption conditions".into(); }
            }
            _ => (),
        }
        self.publish(ui);
    }
}

const KINDS: [&str; 8] = ["Quick", "Full", "Skill", "Regression", "Generalisation", "Stress", "A/B", "Custom"];
const OUTCOMES: [Outcome; 6] = [Outcome::Success, Outcome::Failure, Outcome::Unknown,
    Outcome::Assisted, Outcome::Interrupted, Outcome::Invalid];

// Test data is locked after initial creation and after each explicit edit.
// Compare normalized feature distances across partitions. This is a review
// signal and cannot establish whether adjacent game frames are independent.
fn near_overlap(rows: &[Row]) -> usize {
    if rows.is_empty() { return 0; }
    let span = |f: fn(&Row) -> f64| {
        let lo = rows.iter().map(f).fold(f64::INFINITY, f64::min);
        let hi = rows.iter().map(f).fold(f64::NEG_INFINITY, f64::max);
        (hi - lo).max(1e-9)
    };
    let (sx, sy) = (span(|r| r.x), span(|r| r.y));
    let mut count = 0;
    for (i, a) in rows.iter().enumerate() {
        for b in &rows[i + 1..] {
            if a.split != b.split && ((a.x - b.x) / sx).hypot((a.y - b.y) / sy) <= 0.01 {
                count += 1;
            }
        }
    }
    count
}

fn same_source_test_rows(key: &str, a: &[Row], b: &[Row]) -> bool {
    let matches = |r: &&Row| r.source_key == key && r.split == Split::Test;
    a.iter().filter(matches).eq(b.iter().filter(matches))
}

// Keep history labels separate from stored enum names.
fn priority_text(lang: i32, priority: usize) -> String {
    let (en, zh) = match priority { 0 => ("Low", "低"), 1 => ("Normal", "中"),
        2 => ("High", "高"), _ => ("Immediate", "立即") };
    ui_text(lang, en, zh)
}
fn task_text(lang: i32, kind: TaskKind) -> String {
    let (en, zh) = match kind { TaskKind::Train => ("Train", "訓練"),
        TaskKind::Validate => ("Validate", "驗證"), TaskKind::Test => ("Test", "測試") };
    ui_text(lang, en, zh)
}
fn status_text(lang: i32, status: TaskStatus) -> String {
    let (en, zh) = match status { TaskStatus::Queued => ("Queued", "排隊中"),
        TaskStatus::Running => ("Running", "執行中"), TaskStatus::Paused => ("Paused", "已暫停"),
        TaskStatus::Completed => ("Completed", "已完成"), TaskStatus::Cancelled => ("Cancelled", "已取消"),
        TaskStatus::Failed => ("Failed", "失敗"), TaskStatus::Interrupted => ("Interrupted", "已中斷") };
    ui_text(lang, en, zh)
}
fn outcome_text(lang: i32, outcome: &Outcome) -> String {
    let (en, zh) = match outcome { Outcome::Success => ("Success", "成功"),
        Outcome::Failure => ("Failure", "失敗"), Outcome::Unknown => ("Unknown", "未知"),
        Outcome::Assisted => ("Assisted", "人工協助"), Outcome::Interrupted => ("Interrupted", "中斷"),
        Outcome::Invalid => ("Invalid", "無效") };
    ui_text(lang, en, zh)
}

fn next_version(data: &Session, current: u32) -> u32 {
    data.models.iter().find(|m| m.version > current).or_else(|| data.models.first()).map_or(0, |m| m.version)
}

impl Work {
    fn cancel_all(&mut self) {
        if let Some(r) = self.running.take() {
            r.cancel(); self.data.mark(r.task.id, TaskStatus::Cancelled, None);
        }
        for task in self.queue.drain(..) { self.data.mark(task.id, TaskStatus::Cancelled, None); }
        self.capture = false;
        self.test_unlocked = false;
        if let Some(job) = self.checkpoint_job.take() { job.cancel.store(true, Ordering::Relaxed); }
        self.checkpoint_last_tick = None;
        self.checkpoint_elapsed = std::time::Duration::ZERO;
        self.checkpoint_selection = None;
        self.checkpoint_preview = None;
    }
    fn scoped_score(&self, key: &str, version: u32, split: Split) -> Option<&Score> {
        self.data.scores.iter().find(|s| s.version == version && s.split == split && s.scoped_to(key))
    }
    fn is_verified(&self, key: &str, version: u32, split: Split) -> bool {
        self.verified.iter().any(|(source, v, s)| source == key && *v == version && *s == split)
            && self.scoped_score(key, version, split).is_some()
    }
    fn comparable_versions(&self, key: &str, a: u32, b: u32) -> Option<(&Score, &Score)> {
        let (a, b) = (self.scoped_score(key, a, Split::Test)?, self.scoped_score(key, b, Split::Test)?);
        (a.dataset == b.dataset && a.correct + a.wrong + a.unknown > 0
            && self.data.model(a.version)?.goal == self.data.model(b.version)?.goal
            && self.data.model(a.version)?.rules == self.data.model(b.version)?.rules).then_some((a, b))
    }
    fn comparable(&self, key: &str) -> Option<(&Score, &Score)> {
        if self.selected == self.baseline { return None; }
        self.comparable_versions(key, self.selected, self.baseline)
    }
}


// OpenAI-Codex_SourceCode03: These tests do not use files, network or game input.
#[cfg(test)]
mod tests {
    use super::*;

    const KEY: &str = "g1.0123456789abcdef0123456789abcdef.s1";
    const OTHER_SOURCE: &str = "g1.0123456789abcdef0123456789abcdef.s2";
    const OTHER_GAME: &str = "g1.1123456789abcdef0123456789abcdef.s1";

    fn rules() -> Rules {
        Rules { success: "Reach target".into(), failure: "Miss target".into(),
            limits: "No manual intervention".into(), timeout_ms: "1000".into(), retries: "0".into() }
    }

    fn row(i: usize, split: Split) -> Row {
        Row { source_key: KEY.into(), segment: format!("{split:?}"), split,
            x: i as f64, y: 1.0, action: if i % 2 == 0 { -1.0 } else { 1.0 } }
    }

    #[test]
    fn keys_are_strict_and_game_scoped() {
        assert_eq!(game_id(KEY), game_id(OTHER_SOURCE));
        assert_ne!(game_id(KEY), game_id(OTHER_GAME));
        for key in ["", "g1.0123456789abcdef0123456789abcdef.s0",
            "g1.0123456789abcdef0123456789abcdef.s01",
            "g1.0123456789abcdef0123456789abcdef.s4294967296",
            "g1.0123456789ABCDEF0123456789abcdef.s1", "../game"] {
            assert!(!valid_key(key));
        }
    }

    #[test]
    fn partitions_reject_shared_segments_and_features() {
        let train = row(1, Split::Train);
        let mut test = row(2, Split::Test);
        assert!(valid_rows(&[train.clone(), test.clone()]));
        test.segment = train.segment.clone();
        assert!(!valid_rows(&[train.clone(), test.clone()]));
        test.segment = "held-out".into();
        test.x = train.x;
        assert!(!valid_rows(&[train, test]));
    }

    #[test]
    fn fit_and_evaluate_only_held_out_rows() {
        let mut rows: Vec<_> = (0..12).map(|i| row(i, Split::Train)).collect();
        let model = Model::fit(KEY, 1, "Goal", &rules(), &rows).unwrap();
        rows.push(row(20, Split::Test));
        let cancel = AtomicBool::new(false);
        let progress = AtomicUsize::new(0);
        let result = score(KEY, &model, &rows, Split::Test, &cancel, &progress).unwrap();
        assert_eq!(result.correct + result.wrong + result.unknown, 1);
        assert_eq!(progress.load(Ordering::Relaxed), 1);
        cancel.store(true, Ordering::Relaxed);
        assert!(score(KEY, &model, &rows, Split::Test, &cancel, &progress).is_none());
        let mut leaked = row(1, Split::Test);
        leaked.segment = "different".into();
        assert!(score(KEY, &model, &[leaked], Split::Test, &AtomicBool::new(false), &progress).is_none());
    }

    #[test]
    fn zero_denominators_and_assistance_are_not_success() {
        let mut counts = Counts::default();
        assert_eq!(counts.rates(), (None, None));
        counts.add(&Outcome::Assisted);
        counts.add(&Outcome::Unknown);
        assert_eq!(counts.rates(), (None, Some(0.0)));
        counts.add(&Outcome::Success);
        counts.add(&Outcome::Failure);
        counts.add(&Outcome::Interrupted);
        counts.add(&Outcome::Invalid);
        assert_eq!(counts.rates(), (Some(50.0), Some(100.0 / 6.0)));
    }

    #[test]
    fn timeout_cannot_be_recorded_as_autonomous_success() {
        let mut event = Event { source_key: KEY.into(), version: 1, environment: "Local".into(),
            scenario: "Held out".into(), kind: "Full".into(), outcome: Outcome::Success,
            elapsed_ms: 1000, limit_violation: false, timeout: true };
        assert!(!event.valid());
        event.outcome = Outcome::Assisted;
        assert!(!event.valid());
        event.outcome = Outcome::Interrupted;
        assert!(event.valid());
        event.outcome = Outcome::Unknown;
        assert!(event.valid());
    }

    #[test]
    fn timeout_rule_uses_the_recorded_model_version() {
        let training: Vec<_> = (0..12).map(|i| row(i, Split::Train)).collect();
        let model = Model::fit(KEY, 1, "Goal", &rules(), &training).unwrap();
        let mut event = Event { source_key: KEY.into(), version: 1, environment: "Local".into(),
            scenario: "Held out".into(), kind: "Full".into(), outcome: Outcome::Success,
            elapsed_ms: 999, limit_violation: false, timeout: false };
        assert!(event.valid_for(&model));
        event.elapsed_ms = 1000;
        assert!(!event.valid_for(&model));
        event.timeout = true;
        assert!(!event.valid_for(&model));
        event.outcome = Outcome::Failure;
        assert!(event.valid_for(&model));
        event.version = 2;
        assert!(!event.valid_for(&model));
    }

    #[test]
    fn nearby_samples_and_locked_test_rows_are_distinct_checks() {
        let train = row(0, Split::Train);
        let mut test = row(1, Split::Test);
        test.x = 0.005;
        let far = row(100, Split::Train);
        assert!(valid_rows(&[train.clone(), test.clone(), far.clone()]));
        assert_eq!(near_overlap(&[train.clone(), test.clone(), far]), 1);
        assert!(!same_source_test_rows(KEY, &[train.clone(), test.clone()], &[train]));
        assert!(same_source_test_rows(KEY, &[test.clone()], &[test]));
    }

    fn checkpoint_item(slot: u8, sequence: u64, locked: bool) -> Checkpoint {
        Checkpoint { format: "shadowplayer-evaluation-checkpoint-v1".into(), game_key: KEY.into(),
            slot, sequence, created_ms: 1, locked, data: Session::default() }
    }

    #[test]
    fn checkpoint_rotation_preserves_locked_and_invalid_slots() {
        let items = vec![checkpoint_item(0, 2, true), checkpoint_item(1, 3, false),
            checkpoint_item(2, 4, false), checkpoint_item(3, 5, false)];
        let occupied = [true, true, true, true, true, false];
        assert_eq!(checkpoint_target(&items, &occupied), Some(1));
        assert_eq!(checkpoint_target(&items[..2], &occupied), Some(5));
        assert_eq!(checkpoint_target(&items[..2], &[true; 6]), None);
    }

    #[test]
    fn checkpoint_encoding_and_confirmation_are_bounded() {
        let mut item = checkpoint_item(0, 1, false);
        item.data.goal = "x".repeat(MAX_BYTES as usize + 1);
        assert_eq!(encode_checkpoint(&item).unwrap_err(), "Checkpoint exceeds size limit");
        let mut work = Work::default();
        work.checkpoint_elapsed = std::time::Duration::from_secs(599);
        work.checkpoint_last_tick = Some(std::time::Instant::now());
        work.confirm = "eval-checkpoint-restore".into();
        assert!(!poll_checkpoint(&mut work, KEY));
        assert_eq!(work.checkpoint_elapsed, std::time::Duration::ZERO);
        assert!(work.checkpoint_last_tick.is_none() && work.checkpoint_job.is_none());
    }

    #[test]
    fn checkpoint_policy_and_game_scope_are_validated() {
        let mut policy = CheckpointPolicy::default();
        assert!(policy.enabled && policy.minutes == 10 && policy.valid());
        policy.minutes = 0;
        assert!(!policy.valid());
        policy.minutes = 1441;
        assert!(!policy.valid());
        let mut item = checkpoint_item(0, 1, false);
        item.data.goal = "Goal".into();
        item.data.rules = rules();
        assert!(item.valid_for(KEY, 0));
        assert!(item.valid_for(OTHER_SOURCE, 0));
        assert!(!item.valid_for(OTHER_GAME, 0));
        assert!(!item.valid_for(KEY, 1));
        item.format = "unrelated".into();
        assert!(!item.valid_for(KEY, 0));
    }

    #[test]
    fn corrections_preserve_sample_identity_and_model_versions() {
        let before = row(1, Split::Train);
        let mut after = before.clone();
        after.action = 0.5;
        let mut correction = Correction { source_key: KEY.into(), at_ms: 1, version: None,
            before: before.clone(), after };
        assert!(correction.valid());
        correction.after.x += 1.0;
        assert!(!correction.valid());
        correction.after = before;
        assert!(!correction.valid());
    }

    #[test]
    fn knowledge_revisions_require_provenance_and_game_scope() {
        let mut data = Session::default();
        data.goal = "Goal".into();
        data.rules = rules();
        data.knowledge.push(Knowledge { source_key: KEY.into(), revision: 1, parent: None,
            title: "Rule".into(), reference: "Manual".into(), content: "Observed rule".into(),
            status: KnowledgeStatus::Draft, updated_ms: 1 });
        assert!(data.valid());
        assert!(data.belongs_to(OTHER_SOURCE));
        assert!(!data.belongs_to(OTHER_GAME));
        data.knowledge[0].parent = Some(1);
        assert!(!data.valid());
    }

    #[test]
    fn snapshots_do_not_cross_games() {
        let mut data = Session::default();
        data.goal = "Goal".into();
        data.rules = rules();
        data.rows.push(row(1, Split::Train));
        assert!(data.belongs_to(KEY));
        assert!(data.belongs_to(OTHER_SOURCE));
        assert!(!data.belongs_to(OTHER_GAME));
    }

    #[test]
    fn evaluation_and_adoption_require_the_exact_source() {
        let mut rows: Vec<_> = (0..12).map(|i| row(i, Split::Train)).collect();
        let model = Model::fit(KEY, 1, "Goal", &rules(), &rows).unwrap();
        rows.push(row(20, Split::Test));
        let cancel = AtomicBool::new(false);
        let progress = AtomicUsize::new(0);
        assert!(score(OTHER_SOURCE, &model, &rows, Split::Test, &cancel, &progress).is_none());
        let mut other = row(21, Split::Test);
        other.source_key = OTHER_SOURCE.into();
        rows.push(other.clone());
        assert!(score(OTHER_GAME, &model, &rows, Split::Test, &cancel, &progress).is_none());
        let a = score(KEY, &model, &rows, Split::Test, &cancel, &progress).unwrap();
        let b = score(OTHER_SOURCE, &model, &rows, Split::Test, &cancel, &progress).unwrap();
        assert_eq!(a.dataset.len(), 1);
        assert_eq!(b.dataset, vec![other.clone()]);
        let mut mixed = a.clone();
        mixed.dataset.push(other);
        assert!(!mixed.scoped_to(KEY));
        let mut work = Work::default();
        work.data.scores.push(a);
        work.verified.push((KEY.into(), 1, Split::Test));
        assert!(work.is_verified(KEY, 1, Split::Test));
        assert!(!work.is_verified(OTHER_SOURCE, 1, Split::Test));
        work.data.selection_mut(KEY).unwrap().active = Some(1);
        assert_eq!(work.data.selection(KEY).active, Some(1));
        assert_eq!(work.data.selection(OTHER_SOURCE).active, None);
        assert!(same_source_test_rows(KEY, &rows, &rows[..rows.len() - 1]));
        assert!(!same_source_test_rows(OTHER_SOURCE, &rows, &rows[..rows.len() - 1]));
    }

    #[test]
    fn observation_denominators_exclude_other_sources() {
        let event = Event { source_key: KEY.into(), version: 1, environment: "Local".into(),
            scenario: "Start".into(), kind: "Test".into(), outcome: Outcome::Success,
            elapsed_ms: 1, limit_violation: false, timeout: false };
        let mut other = event.clone();
        other.source_key = OTHER_SOURCE.into();
        other.outcome = Outcome::Failure;
        let mut assisted = event.clone();
        assisted.outcome = Outcome::Assisted;
        let counts = Counts::for_events(&[event, other, assisted], KEY, 1, "Local", "Start", "Test");
        assert_eq!(counts.rates(), (Some(100.0), Some(50.0)));
    }

    #[test]
    fn source_configuration_survives_round_trip_without_implicit_adoption() {
        let mut data = Session::default();
        let selection = data.selection_mut(KEY).unwrap();
        selection.goal = "Goal A".into();
        selection.rules = rules();
        assert!(data.valid() && data.belongs_to(KEY));
        let saved = serde_json::to_string(&data).unwrap();
        let restored: Session = serde_json::from_str(&saved).unwrap();
        assert!(restored.valid() && restored.belongs_to(OTHER_SOURCE));
        assert_eq!(restored.selection(KEY).goal, "Goal A");
        assert!(restored.selection(OTHER_SOURCE).goal.is_empty());
        assert_eq!(restored.selection(OTHER_SOURCE).active, None);
        let mut legacy = Session::default();
        legacy.goal = "Legacy goal".into();
        legacy.rules = rules();
        assert!(legacy.valid());
        assert!(legacy.selection(KEY).goal.is_empty());
    }

    #[test]
    fn restored_checkpoint_revokes_transient_authority() {
        let mut work = Work::default();
        work.test_unlocked = true;
        work.verified.push((KEY.into(), 1, Split::Test));
        let item = checkpoint_item(0, 1, false);
        work.checkpoint_preview = Some(CheckpointSummary::from(&item));
        work.checkpoint_selection = Some((0, 1));
        let (tx, reply) = mpsc::channel();
        work.checkpoint_job = Some(CheckpointJob { abandoned: false, cancel: Arc::new(AtomicBool::new(false)),
            reply, data: Some(work.data.clone()) });
        assert!(tx.send(Ok(CheckpointReply::Restored(item))).is_ok());
        assert!(poll_checkpoint(&mut work, KEY));
        assert!(!work.test_unlocked && work.paused && work.verified.is_empty() && work.confirm.is_empty());
        assert!(work.checkpoint_selection.is_none() && work.checkpoint_preview.is_none());
    }
}
