//! OpenAI-Codex_KnowledgeLocaleAI
//! OpenAI-Codex_BindingsHostAD
//! OpenAI-Codex_KnowledgeLanguageAC
//! Local game knowledge presentation and request coordination.
//! OpenAI-Codex_StudioRust56
//! OpenAI-Codex_SourceCode03
//! OpenAI-Codex_RestoreHostY
//! OpenAI-Codex_SourceCode01
// OpenAI-Codex_DraftLanguageZ
//! OpenAI-Codex_KnowledgeLanguageAA
// OpenAI-Codex_GameStartGate
// OpenAI-Codex_BindingBridgeAF
// OpenAI-Codex_DraftGuardAH
//! OpenAI-Codex_CopyViewAK
//! OpenAI-Codex_SuspendedLocaleAL
//! OpenAI-Codex_BindingWireAS
//! OpenAI-Codex_main_regression

use crate::{worker::Worker, Desk, DeskWindow, KnowledgeField, KnowledgeGame, KnowledgeRow, Studio};
use serde::Deserialize;
use serde_json::{json, Value};
use slint::{ComponentHandle, Model};
use std::collections::{BTreeMap, BTreeSet};
use std::rc::Rc;

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct Game {
    id: String,
    title: String,
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct Row {
    id: String,
    title: String,
    detail: String,
    origin: String,
    version: String,
    cost: String,
    effect: String,
    trigger: String,
    profile: String,
    combination: String,
    duration: String,
    device: String,
    conflict_id: String,
    conflict_text: String,
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct Field {
    id: String,
    label: String,
    kind: String,
    value: String,
    mandatory: bool,
    readonly: bool,
    type_label: String,
    help: String,
    error: String,
    choices: Vec<String>,
}

// Display keys are fixed schema identifiers, never user text.
#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct DisplayField {
    label: String,
    type_label: String,
    help: String,
    choices: Vec<String>,
    selected: String,
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct DisplayRow {
    origin: String,
    detail_key: String,
    value: String,
    // OpenAI-Codex_BindingWireAS: Missing is legacy; explicit null is invalid.
    #[serde(default, deserialize_with = "binding_texts")]
    binding_texts: Option<[String; 5]>,
}

fn binding_strings_valid(texts: &[String; 5]) -> bool {
    texts.iter().all(|text| !text.is_empty() && text.len() <= 4096 && !text.contains('\0'))
}

fn binding_texts<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<[String; 5]>, D::Error> {
    let texts = <[String; 5]>::deserialize(d)?;
    if !binding_strings_valid(&texts) {
        return Err(serde::de::Error::custom("invalid binding texts"));
    }
    Ok(Some(texts))
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct DisplaySchema {
    fields: BTreeMap<String, DisplayField>,
    rows: BTreeMap<String, DisplayRow>,
    texts: BTreeMap<String, Vec<String>>,
}

// Only the selected profile's stored bindings are projected here.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct BindingConflict {
    id: String,
    title: String,
    step: u32,
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct UiCopy {
    language: String,
    notice: [String; 5],
    steps: Vec<StepCopy>,
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct StepCopy {
    id: String,
    title: [String; 5],
    // An explicit null is required for user-authored subjects.
    #[serde(deserialize_with = "copy_detail")]
    detail: Option<[String; 5]>,
}

fn copy_detail<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<[String; 5]>, D::Error> {
    Option::<[String; 5]>::deserialize(d)
}

fn copy_object<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<UiCopy>, D::Error> {
    UiCopy::deserialize(d).map(Some)
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct Snapshot {
    games: Vec<Game>,
    game_id: String,
    section: i32,
    view: i32,
    rows: Vec<Row>,
    selected_id: String,
    fields: Vec<Field>,
    query: String,
    filter: i32,
    page: i32,
    more: bool,
    editing: bool,
    dirty: bool,
    can_save: bool,
    can_delete: bool,
    busy: bool,
    transfer_path: String,
    steps: Vec<Row>,
    selected_step: String,
    reviewing: bool,
    review_id: String,
    review_title: String,
    review_lines: Vec<String>,
    can_confirm: bool,
    notice: String,
    // Older empty fixtures have no binding projection. Missing data cannot enable New.
    #[serde(default)]
    binding_profile_name: String,
    #[serde(default)]
    binding_conflicts: Vec<BindingConflict>,
    #[serde(default)]
    display: Option<DisplaySchema>,
    #[serde(default, deserialize_with = "copy_object")]
    ui_copy: Option<UiCopy>,
}

fn game_id(s: &str) -> bool {
    s.len() == 32 && s.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn item_id(s: &str) -> bool {
    !s.is_empty() && s.len() <= 64 && s.as_bytes()[0].is_ascii_alphanumeric()
        && s.bytes().all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'.' | b'-'))
}

// Binding controls are portable labels. No device is opened by this module.
#[derive(Clone, Debug, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct BindingControl {
    source: String,
    code: String,
    slot: Value,
}

#[derive(Clone, Debug, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct BindingStroke {
    duration_ms: u32,
    controls: Vec<BindingControl>,
}

fn decimal(s: &str, max: u32) -> Option<u32> {
    let n = s.parse::<u32>().ok()?;
    (n <= max && n.to_string() == s).then_some(n)
}

fn binding_control_valid(c: &BindingControl) -> bool {
    let code = c.code.as_str();
    match c.source.as_str() {
        "keyboard" => c.slot.is_null() && (
            (code.len() == 1 && code.bytes().all(|b| b.is_ascii_uppercase() || b.is_ascii_digit()))
            || code.strip_prefix('F').and_then(|n| decimal(n, 24)).is_some_and(|n| n >= 1)
            || matches!(code, "Shift" | "Control" | "Alt" | "Meta" | "Space" | "Enter" |
                "Escape" | "Tab" | "Backspace" | "Delete" | "Insert" | "Home" | "End" |
                "PageUp" | "PageDown" | "Left" | "Right" | "Up" | "Down")),
        "mouse" => c.slot.is_null() && matches!(code, "left" | "right" | "middle" |
            "x1" | "x2" | "wheel_up" | "wheel_down"),
        "controller" => c.slot.as_u64().is_some_and(|n| n <= 15) && (
            matches!(code, "a" | "b" | "x" | "y" | "left_bumper" | "right_bumper" |
                "left_trigger" | "right_trigger" | "start" | "back" | "left_stick" |
                "right_stick" | "dpad_up" | "dpad_down" | "dpad_left" | "dpad_right")
            || ["left_x", "left_y", "right_x", "right_y"].iter().any(|axis|
                code == format!("{axis}_negative") || code == format!("{axis}_positive"))),
        _ => false,
    }
}

fn binding_control(source: &str, code: &str, slot: &str) -> Option<BindingControl> {
    let slot = if source == "controller" { json!(decimal(slot, 15)?) }
        else if slot == "-" { Value::Null } else { return None };
    let control = BindingControl { source: source.into(), code: code.into(), slot };
    binding_control_valid(&control).then_some(control)
}

fn binding_strokes(text: &str) -> Option<Vec<BindingStroke>> {
    if text.is_empty() { return Some(Vec::new()); }
    if text.len() > 65536 { return None; }
    let strokes: Vec<BindingStroke> = serde_json::from_str(text).ok()?;
    if strokes.is_empty() || strokes.len() > 32 { return None; }
    for stroke in &strokes {
        if !(1..=60000).contains(&stroke.duration_ms) || !(1..=8).contains(&stroke.controls.len()) {
            return None;
        }
        for (i, control) in stroke.controls.iter().enumerate() {
            if !binding_control_valid(control) || stroke.controls[..i].contains(control) { return None; }
        }
    }
    Some(strokes)
}

fn binding_help(lang: i32, text: &str, fallback: &str) -> String {
    let Some(strokes) = binding_strokes(text) else { return fallback.into() };
    if strokes.is_empty() { return fallback.into(); }
    let keyboard = super::tr(lang, "Keyboard", "Keyboard", "鍵盤", "鍵盤", "键盘");
    let mouse = super::tr(lang, "Mouse", "Mouse", "滑鼠", "滑鼠", "鼠标");
    let controller = super::tr(lang, "Controller", "Controller", "控制器", "控制器", "控制器");
    let mut lines = vec![super::tr(lang, "Ordered steps (milliseconds)", "Ordered steps (milliseconds)",
        "依序步驟（毫秒）", "依序步驟（毫秒）", "顺序步骤（毫秒）").to_string()];
    for (index, stroke) in strokes.iter().enumerate() {
        let controls = stroke.controls.iter().map(|control| {
            let source = match control.source.as_str() {
                "keyboard" => &keyboard, "mouse" => &mouse, _ => &controller,
            };
            let slot = control.slot.as_u64().map_or_else(String::new, |n| format!(" [{}]", n + 1));
            format!("{source} {}{slot}", control.code)
        }).collect::<Vec<_>>().join(" + ");
        lines.push(format!("{}. {} ms · {controls}", index + 1, stroke.duration_ms));
    }
    lines.join("\n")
}

fn binding_index(text: &str, len: usize) -> Option<usize> {
    let n = decimal(text, 32)? as usize;
    if n == 0 { len.checked_sub(1) } else if n <= len { Some(n - 1) } else { None }
}

// Mirror the bounded draft operation so replies cannot replace unrelated strokes.
fn binding_step(text: &str, command: &str) -> Option<Vec<BindingStroke>> {
    if !command.is_ascii() || command.len() > 256 { return None; }
    let mut strokes = binding_strokes(text)?;
    let parts: Vec<_> = command.split('|').collect();
    match parts.as_slice() {
        ["append", source, code, slot, ms] if strokes.len() < 32 => {
            let duration_ms = decimal(ms, 60000)?;
            if duration_ms == 0 { return None; }
            strokes.push(BindingStroke { duration_ms, controls: vec![binding_control(source, code, slot)?] });
        }
        ["join", n, source, code, slot] => {
            let index = binding_index(n, strokes.len())?;
            let control = binding_control(source, code, slot)?;
            let controls = &mut strokes[index].controls;
            if controls.len() >= 8 || controls.contains(&control) { return None; }
            controls.push(control);
        }
        ["duration", n, ms] => {
            let index = binding_index(n, strokes.len())?;
            let duration = decimal(ms, 60000)?;
            if duration == 0 { return None; }
            strokes[index].duration_ms = duration;
        }
        ["drop-key", n] => {
            let index = binding_index(n, strokes.len())?;
            strokes[index].controls.pop()?;
            if strokes[index].controls.is_empty() { strokes.remove(index); }
        }
        ["drop-step", n] => {
            let index = binding_index(n, strokes.len())?;
            strokes.remove(index);
        }
        _ => return None,
    }
    Some(strokes)
}

fn filter_view(s: &Snapshot) -> bool {
    s.view == 0 && matches!(s.section, 0 | 1 | 2)
}

fn binding_scope(s: &Snapshot) -> bool {
    s.section == 1 && s.view == 0 && game_id(&s.game_id)
        && s.games.iter().filter(|g| g.id == s.game_id).count() == 1
}

fn binding_label(s: &str, limit: usize) -> bool {
    !s.trim().is_empty() && !s.contains('\0') && s.chars().count() <= limit
}

fn valid_binding_projection(s: &Snapshot) -> bool {
    if !binding_scope(s) {
        return s.binding_profile_name.is_empty() && s.binding_conflicts.is_empty();
    }
    if !s.binding_profile_name.is_empty() && !binding_label(&s.binding_profile_name, 80) {
        return false;
    }
    if s.binding_conflicts.len() > 255 { return false; }
    if s.binding_profile_name.is_empty() {
        return s.binding_conflicts.is_empty();
    }
    if !s.binding_conflicts.is_empty() && !game_id(&s.selected_id) { return false; }
    let mut ids = BTreeSet::new();
    for conflict in &s.binding_conflicts {
        if !game_id(&conflict.id) || conflict.id == s.selected_id
            || !binding_label(&conflict.title, 128) || !(1..=32).contains(&conflict.step)
            || !ids.insert(conflict.id.as_str())
            || s.rows.iter().any(|r| r.id == conflict.id && r.title != conflict.title)
        { return false; }
    }
    // The legacy row still identifies the first conflict for the selected binding.
    if let Some(selected) = s.rows.iter().find(|r| r.id == s.selected_id) {
        if selected.conflict_id.is_empty() {
            s.binding_conflicts.is_empty()
        } else {
            s.binding_conflicts.iter().any(|c| c.id == selected.conflict_id)
        }
    } else { true }
}

fn binding_projection_reply(old: Option<&Snapshot>, action: &str, value: &str, next: &Snapshot) -> bool {
    if next.binding_conflicts.is_empty() { return true; }
    let Some(old) = old else { return false };
    if !binding_scope(old) || !binding_scope(next) || old.game_id != next.game_id
    { return false; }
    // After a failed request, only an explicit row selection can establish the
    // projection again. The old, cleared profile cannot authorize a locate.
    if old.binding_profile_name.is_empty() {
        return action == "select" && next.selected_id == value && old.rows.iter().any(|r| r.id == value);
    }
    if old.binding_profile_name != next.binding_profile_name { return false; }
    match action {
        "select" => next.selected_id == value && old.rows.iter().any(|r| r.id == value),
        "locate" => next.selected_id == value && old.binding_conflicts.iter().any(|c| c.id == value),
        "edit" | "binding-step" | "refresh" | "search" | "filter" | "page" | "save"
        | "confirm" | "cancel-review" | "review-delete" => next.selected_id == old.selected_id,
        _ => false,
    }
}

// OpenAI-Codex_DraftGuardAH: Navigation must not replace a dirty editor.
// Editing, review decisions and language refresh have separate contracts.
fn draft_blocks_navigation(action: &str, dirty: bool) -> bool {
    dirty && matches!(action,
        "game" | "new-game" | "restore-game" | "section" | "search" | "filter" | "page"
        | "select" | "new" | "locate" | "fields" | "profiles" | "new-field"
        | "new-profile" | "copy-profile" | "edit-profile" | "use-profile"
        | "review-delete" | "review-delete-field" | "preview-import" | "review-export"
        | "review-restore" | "preview-restore-file")
}

fn binding_navigation(s: &Snapshot, action: &str, value: &str) -> bool {
    if s.section != 1 || s.view != 0 { return true; }
    if !binding_scope(s) { return !matches!(action, "new" | "locate"); }
    match action {
        "new" => value.is_empty() && !s.binding_profile_name.is_empty(),
        "locate" => !s.dirty && !s.reviewing && !s.selected_id.is_empty()
            && s.binding_conflicts.iter().any(|c| c.id == value),
        _ => true,
    }
}

fn binding_context(s: &Snapshot) -> Option<(&Field, &Field)> {
    if !game_id(&s.game_id) || s.games.iter().filter(|g| g.id == s.game_id).count() != 1
        || s.section != 1 || s.view != 0 || s.binding_profile_name.is_empty()
        || !s.editing || s.busy || s.reviewing || s.can_confirm
        || !s.review_id.is_empty() || s.fields.len() != 2
    { return None; }
    let action = s.fields.iter().find(|f| f.id == "binding-action" && f.kind == "text" && !f.readonly)?;
    let strokes = s.fields.iter().find(|f| f.id == "strokes" && f.kind == "multiline" && !f.readonly)?;
    Some((action, strokes))
}

fn binding_reply_allowed(old: &Snapshot, next: &Snapshot, edits: &BTreeMap<String, String>, command: &str) -> bool {
    let (Some((action, strokes)), Some((next_action, next_strokes))) =
        (binding_context(old), binding_context(next)) else { return false; };
    if old.game_id != next.game_id || old.selected_id != next.selected_id || !same_games(old, next)
        || next_action.value != *edits.get("binding-action").unwrap_or(&action.value)
        || edits.keys().any(|key| key != "binding-action" && key != "strokes")
    { return false; }
    let original = edits.get("strokes").unwrap_or(&strokes.value);
    let Some(expected) = binding_step(original, command) else { return false; };
    let Some(actual) = binding_strokes(&next_strokes.value) else { return false; };
    // A rejected operation retains the original draft and reports its notice.
    actual == expected || binding_strokes(original).is_some_and(|before| before == actual)
}

fn valid_edit(id: &str, value: &str) -> bool {
    item_id(id) && value.len() <= 65536 && !value.contains('\0')
}

const CHANGE_PAGE_SIZE: usize = 20;
const CHANGE_PAGE_LIMIT: i32 = 10_000;

fn change_number(s: &str) -> Option<u64> {
    let n = s.parse::<u64>().ok()?;
    (n > 0 && n <= i64::MAX as u64 && n.to_string() == s).then_some(n)
}

fn valid_changes(s: &Snapshot) -> bool {
    if s.view != 0 || s.game_id.is_empty()
        || !s.games.iter().any(|g| g.id == s.game_id)
        || s.page >= CHANGE_PAGE_LIMIT || s.steps.len() > CHANGE_PAGE_SIZE
        || (s.more && (s.steps.len() != CHANGE_PAGE_SIZE || s.page + 1 >= CHANGE_PAGE_LIMIT))
        || (s.page > 0 && s.steps.is_empty())
        || !s.rows.is_empty() || !s.fields.is_empty() || !s.selected_id.is_empty()
        || !s.selected_step.is_empty() || !s.transfer_path.is_empty()
        || !s.query.is_empty() || s.filter != 0
        || s.editing || s.dirty || s.can_save || s.can_delete || s.reviewing || s.can_confirm
        || !s.review_id.is_empty() || !s.review_title.is_empty() || !s.review_lines.is_empty()
    {
        return false;
    }
    let mut previous = None;
    for r in &s.steps {
        let Some(n) = change_number(&r.id) else { return false };
        if previous.is_some_and(|p| n >= p)
            || !r.title.strip_prefix(format!("#{n} · ").as_str()).is_some_and(|v| !v.is_empty())
            || r.detail.is_empty() || r.title.len() > 256 || r.detail.len() > 512
            || [&r.origin, &r.version, &r.cost, &r.effect, &r.trigger, &r.profile,
                &r.combination, &r.duration, &r.device, &r.conflict_id, &r.conflict_text]
                .iter().any(|v| !v.is_empty())
        {
            return false;
        }
        previous = Some(n);
    }
    true
}

// Audit sequence numbers are display identifiers, never restore targets.
// Starting a game must not discard an editor, a review or an uncommitted draft.
fn game_start_request(s: &Snapshot, value: &str, local_edits: bool) -> bool {
    let identity = if s.game_id.is_empty() {
        s.section != 5
    } else {
        game_id(&s.game_id) && s.games.iter().filter(|g| g.id == s.game_id).count() == 1
    };
    value.is_empty() && !local_edits && !s.busy && !s.editing && !s.dirty
        && !s.reviewing && !s.can_confirm && s.games.len() < 256 && identity
}


fn change_request(s: &Snapshot, action: &str, value: &str) -> bool {
    if action == "section" && value == "5" {
        return !s.game_id.is_empty() && !s.editing && !s.dirty && !s.reviewing
            && s.games.iter().any(|g| g.id == s.game_id);
    }
    if s.section != 5 { return false; }
    match action {
        "refresh" => value.is_empty(),
        "new-game" | "restore-game" => game_start_request(s, value, false),
        "game" => game_id(value) && s.games.iter().any(|g| g.id == value),
        "section" => matches!(value, "0" | "1" | "2" | "3" | "4"),
        "page" => {
            let Ok(n) = value.parse::<i32>() else { return false };
            n.to_string() == value && (0..CHANGE_PAGE_LIMIT).contains(&n)
                && (n == s.page - 1 || (n == s.page + 1 && s.more))
        }
        _ => false,
    }
}

fn change_reply_allowed(old: Option<&Snapshot>, action: &str, value: &str, next: &Snapshot) -> bool {
    let was_changes = old.is_some_and(|s| s.section == 5);
    if !was_changes && next.section != 5 && !(action == "section" && value == "5") {
        return true;
    }
    let Some(old) = old else { return false };
    if !change_request(old, action, value) { return false; }
    match action {
        "section" if value != "5" => next.section.to_string() == value && next.game_id == old.game_id,
        "game" => next.section == 0 && next.game_id == value,
        "new-game" | "restore-game" => game_start_reply(old, action, next),
        "section" => next.section == 5 && next.game_id == old.game_id && next.page == 0,
        "refresh" => {
            if next.section != 5 || next.game_id != old.game_id || !valid(old) || !valid(next) {
                return false;
            }
            // A changed audit may reset to the latest page. A retained page must
            // keep the exact sequence identities and pagination state.
            next.page == 0 || (old.page > 0 && next.page == old.page
                && !old.steps.is_empty() && next.more == old.more
                && old.steps.iter().map(|r| r.id.as_str())
                    .eq(next.steps.iter().map(|r| r.id.as_str())))
        }
        "page" if next.section == 5 && next.game_id == old.game_id => {
            let Ok(target) = value.parse::<i32>() else { return false };
            let first = |s: &Snapshot| s.steps.first().and_then(|r| change_number(&r.id));
            let last = |s: &Snapshot| s.steps.last().and_then(|r| change_number(&r.id));
            if next.page != target {
                // The service resets to the latest page when the audit head changes.
                return next.page == 0 && first(next).zip(first(old)).is_some_and(|(a, b)| a > b);
            }
            if target > old.page {
                first(next).zip(last(old)).is_some_and(|(a, b)| a < b)
            } else {
                last(next).zip(first(old)).is_some_and(|(a, b)| a > b)
            }
        }
        _ => false,
    }
}

fn copy_index(language: &str) -> Option<usize> {
    ["en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"].iter().position(|v| *v == language)
}

fn copy_texts(texts: &[String; 5]) -> bool {
    texts.iter().all(|v| !v.trim().is_empty() && v.len() <= 1024 && !v.chars().any(char::is_control))
}

// Copy is tied to the exact response and request language. Subjects remain in the original rows.
fn valid_copy(s: &Snapshot, requested: &str) -> bool {
    let Some(copy) = s.ui_copy.as_ref() else { return true };
    let Some(index) = copy_index(requested) else { return false };
    if copy.language != requested || !copy_texts(&copy.notice) || copy.notice[index] != s.notice
        || copy.steps.len() != s.steps.len() || copy.steps.len() > 100
    { return false; }
    let mut ids = BTreeSet::new();
    copy.steps.iter().zip(&s.steps).all(|(p, row)| {
        p.id == row.id && ids.insert(p.id.as_str()) && copy_texts(&p.title) && p.title[index] == row.title
            && match (&p.detail, s.section == 5) {
                (Some(detail), true) => copy_texts(detail) && detail[index] == row.detail,
                (None, false) => true,
                _ => false,
            }
    })
}

fn copy_steps(s: &Snapshot, language: &str) -> Vec<KnowledgeRow> {
    let index = copy_index(language);
    s.steps.iter().enumerate().map(|(i, r)| {
        let mut out = row(r);
        if let (Some(copy), Some(index)) = (s.ui_copy.as_ref(), index) {
            if let Some(p) = copy.steps.get(i).filter(|p| p.id == r.id) {
                out.title = p.title[index].as_str().into();
                if s.section == 5 {
                    if let Some(detail) = p.detail.as_ref() {
                        out.detail = detail[index].as_str().into();
                    }
                }
            }
        }
        out
    }).collect()
}

fn review_display_allowed(rendered: Option<&str>, current: &str, locked: bool) -> bool {
    !locked && rendered == Some(current)
}

fn display_key(key: &str) -> bool {
    matches!(key, "name" | "cost" | "value" | "effect" | "trigger" | "game-name"
        | "restore-path" | "field-key" | "field-label" | "field-kind" | "required"
        | "profile-name" | "binding-action" | "strokes" | "strokes-help"
        | "text" | "integer" | "number" | "boolean" | "yes" | "no" | "manual" | "active-profile")
}

fn choice_value(key: &str) -> &str {
    match key { "yes" => "true", "no" => "false", other => other }
}

// OpenAI-Codex_BindingWireAS: Accept only the selected stored binding's summary.
fn binding_texts_for<'a>(s: &Snapshot, r: &Row, p: &'a DisplayRow) -> Option<&'a [String; 5]> {
    let texts = p.binding_texts.as_ref()?;
    (binding_scope(s) && !s.reviewing && !s.busy && !s.binding_profile_name.is_empty()
        && game_id(&s.selected_id) && r.id == s.selected_id && r.profile == s.binding_profile_name
        && p.origin == "manual" && p.detail_key.is_empty() && p.value.is_empty()
        && !r.combination.is_empty() && r.detail == r.combination
        && binding_strings_valid(texts) && texts.iter().any(|text| text == &r.combination))
        .then_some(texts)
}

fn valid_display(s: &Snapshot) -> bool {
    let Some(d) = s.display.as_ref() else { return true };
    if s.reviewing || !game_id(&s.game_id) || d.fields.len() != s.fields.len()
        || d.rows.len() != s.rows.len() || d.texts.len() > 32 || !d.texts.iter().all(|(key, texts)|
            display_key(key) && texts.len() == 5
                && texts.iter().all(|text| text.len() <= 512 && !text.contains('\0')))
    { return false; }
    // Every optional projection must refer to exactly one visible row.
    if !d.rows.iter().all(|(id, p)| {
        if p.binding_texts.is_none() { return true; }
        let mut matching = s.rows.iter().filter(|r| &r.id == id);
        let Some(row) = matching.next() else { return false; };
        matching.next().is_none() && binding_texts_for(s, row, p).is_some()
    }) { return false; }
    let rows_ok = s.rows.iter().all(|r| d.rows.get(&r.id).is_some_and(|p| {
        let key_ok = match p.detail_key.as_str() {
            "record" => matches!(s.section, 0 | 2) && s.view == 0
                && ["cost", "value", "effect", "trigger"].iter().all(|k| d.texts.contains_key(*k)),
            "text" | "integer" | "number" | "boolean" => matches!(s.section, 0 | 2)
                && s.view == 1 && d.texts.contains_key(&p.detail_key),
            "active-profile" => s.section == 1 && s.view == 2 && d.texts.contains_key("active-profile"),
            "" => s.section == 1 && matches!(s.view, 0 | 2),
            _ => false,
        };
        p.origin == "manual" && d.texts.contains_key("manual") && key_ok
            && p.value.len() <= 128 && p.value.bytes().all(|b| b != 0)
            && (p.detail_key == "record" || p.value.is_empty())
    }));
    rows_ok && s.fields.iter().all(|f| d.fields.get(&f.id).is_some_and(|p| {
        let present = |key: &str| key.is_empty() || (display_key(key) && d.texts.contains_key(key));
        let label_ok = p.label.is_empty() || (p.label == f.id && matches!(p.label.as_str(),
            "name" | "cost" | "value" | "effect" | "trigger" | "game-name" | "restore-path"
            | "field-key" | "field-label" | "field-kind" | "required" | "profile-name"
            | "binding-action" | "strokes"));
        let type_ok = p.type_label.is_empty() || (!f.type_label.is_empty()
            && matches!(p.type_label.as_str(), "text" | "integer" | "number" | "boolean"));
        let help_ok = p.help.is_empty() || (p.help == "strokes-help" && f.id == "strokes"
            && s.section == 1 && s.view == 0);
        let choice_keys: Vec<&str> = p.choices.iter().map(String::as_str).collect();
        let choices_ok = if f.kind != "choice" { choice_keys.is_empty() }
            else if f.id == "field-kind" && s.view == 1 {
                choice_keys == ["text", "integer", "number", "boolean"]
            } else if f.id == "required" && s.view == 1 {
                choice_keys == ["yes", "no"]
            } else { choice_keys == ["yes", "no"] || choice_keys == ["", "yes", "no"] };
        let selected_ok = p.selected.is_empty()
            || p.choices.iter().any(|key| choice_value(key) == p.selected);
        label_ok && type_ok && help_ok && choices_ok && selected_ok
            && present(&p.label) && present(&p.type_label) && present(&p.help)
            && p.choices.len() == f.choices.len() && p.choices.iter().all(|key| present(key))
    }))
}

fn display_texts(d: &DisplaySchema, key: &str) -> Vec<String> {
    d.texts.get(key).cloned().unwrap_or_default()
}

// A choice retains its original wire value even when its caption changes.
fn field_display(s: &Snapshot, f: &Field, value: &str) -> (Vec<String>, Vec<String>, Vec<String>) {
    let Some(d) = s.display.as_ref() else { return Default::default() };
    let Some(p) = d.fields.get(&f.id) else { return Default::default() };
    let labels = display_texts(d, &p.label);
    let help = if p.help == "strokes-help" && s.section == 1 && s.view == 0 && f.id == "strokes" {
        (0..5).map(|lang| {
            let fallback = if value.is_empty() {
                super::tr(lang, "No steps", "No steps", "沒有步驟", "沒有步驟", "没有步骤")
            } else {
                super::tr(lang, "Check the stroke JSON.", "Check the stroke JSON.",
                    "請核對按鍵序列 JSON。", "請核對按鍵序列 JSON。", "请核对按键序列 JSON。")
            };
            binding_help(lang, value, fallback.as_str())
        }).collect()
    } else { display_texts(d, &p.help) };
    let choices = p.choices.iter().flat_map(|key| {
        if key.is_empty() { vec![String::new(); 5] } else { display_texts(d, key) }
    }).collect();
    (labels, help, choices)
}

fn valid(s: &Snapshot) -> bool {
    (s.game_id.is_empty() || game_id(&s.game_id))
        && (0..=5).contains(&s.section) && (0..=2).contains(&s.view)
        && (0..=1).contains(&s.filter) && (s.filter == 0 || filter_view(s)) && s.page >= 0 && !s.busy
        && s.games.len() <= 256 && s.games.iter().all(|g| game_id(&g.id))
        && valid_display(s)
        && valid_binding_projection(s)
        && s.rows.len() <= 100 && s.steps.len() <= 100 && s.fields.len() <= 100
        && s.rows.iter().all(|r| item_id(&r.id))
        && s.fields.iter().all(|f| item_id(&f.id) && f.choices.len() <= 16
            && matches!(f.kind.as_str(), "text" | "number" | "multiline" | "choice"))
        && (s.section != 5 || valid_changes(s))
        && (!s.reviewing || (!s.review_id.is_empty() && s.review_id.len() <= 128))
}

// Restore uses the ordinary game editor and its two explicit fields.
fn restore_fields(s: &Snapshot) -> Option<(&str, &str)> {
    if !s.game_id.is_empty() || s.section != 0 || s.view != 0 || !s.editing || !s.selected_id.is_empty()
        || s.fields.len() != 2 || s.can_delete { return None; }
    let name = s.fields.iter().find(|f| f.id == "game-name" && f.kind == "text" && !f.readonly)?;
    let path = s.fields.iter().find(|f| f.id == "restore-path" && f.kind == "text" && !f.readonly)?;
    Some((name.value.as_str(), path.value.as_str()))
}

fn same_games(a: &Snapshot, b: &Snapshot) -> bool {
    a.games.len() == b.games.len()
        && a.games.iter().zip(&b.games).all(|(x, y)| x.id == y.id && x.title == y.title)
}

fn new_game_name(s: &Snapshot) -> Option<&str> {
    if !s.game_id.is_empty() || s.section != 0 || s.view != 0 || !s.editing
        || !s.selected_id.is_empty() || s.fields.len() != 1 || s.can_delete { return None; }
    let f = &s.fields[0];
    (f.id == "game-name" && f.kind == "text" && !f.readonly).then_some(f.value.as_str())
}

fn game_start_reply(old: &Snapshot, action: &str, next: &Snapshot) -> bool {
    let editor = match action {
        "new-game" => new_game_name(next) == Some(""),
        "restore-game" => restore_fields(next) == Some(("", "")),
        _ => false,
    };
    editor && game_start_request(old, "", false)
        && same_games(old, next) && !next.dirty && !next.can_save && !next.reviewing
        && !next.can_confirm && next.review_id.is_empty() && next.review_lines.is_empty()
}

// The review uses ordered fixed labels. User values never select a label.
fn restore_preview_id(s: &Snapshot) -> Option<&str> {
    let (name, path) = restore_fields(s)?;
    if !s.reviewing || !s.can_confirm || !game_id(&s.review_id) || name.trim().is_empty()
        || path.is_empty() || s.review_lines.len() != 14 { return None; }
    let labels = [
        ["Original game ID", "Backup source", "Game name", "New game ID", "Backup SHA-256",
         "Manual records", "Manual fields", "Catalogue records", "Catalogue fields", "Binding profiles", "Bindings", "Record history steps"],
        ["Original game ID", "Backup source", "Game name", "New game ID", "Backup SHA-256",
         "Manual records", "Manual fields", "Catalogue records", "Catalogue fields", "Binding profiles", "Bindings", "Record history steps"],
        ["原遊戲識別碼", "備份來源", "遊戲名稱", "新遊戲識別碼", "備份 SHA-256",
         "手動資料", "手動欄位", "圖鑑項目", "圖鑑欄位", "按鍵配置", "按鍵項目", "資料歷史步驟"],
        ["原遊戲識別碼", "備份來源", "遊戲名稱", "新遊戲識別碼", "備份 SHA-256",
         "手動資料", "手動欄位", "圖鑑項目", "圖鑑欄位", "按鍵配置", "按鍵項目", "資料歷史步驟"],
        ["原游戏标识", "备份来源", "游戏名称", "新游戏标识", "备份 SHA-256",
         "手动数据", "手动字段", "图鉴条目", "图鉴字段", "按键配置", "按键项", "数据历史步骤"],
    ];
    let notes = [
        "Create a separate game. Workspace changes, training, permissions and video are not copied.",
        "Create a separate game. Workspace changes, training, permissions and video are not copied.",
        "建立獨立遊戲。不複製工作區變更、訓練、權限及影片。",
        "建立獨立遊戲。不複製工作區變更、訓練、權限及影片。",
        "创建独立游戏。不复制工作区更改、训练、权限和视频。",
    ];
    let scope = [
        "Manual knowledge only. Training, video and permissions are excluded.",
        "Manual knowledge only. Training, video and permissions are excluded.",
        "僅包含手動知識，不含訓練、影片及權限。",
        "僅包含手動知識，不含訓練、影片及權限。",
        "仅包含手动知识，不含训练、视频和权限。",
    ];
    for (language, words) in labels.into_iter().enumerate() {
        if s.review_lines[0] != notes[language] || s.review_lines[6] != scope[language] { continue; }
        let value = |index: usize| {
            let line = if index < 5 { index + 1 } else { index + 2 };
            s.review_lines[line].strip_prefix(words[index])?.strip_prefix(" · ")
        };
        let (Some(source), Some(source_path), Some(game_name), Some(new_id), Some(digest)) =
            (value(0), value(1), value(2), value(3), value(4)) else { continue };
        let counts = (5..12).all(|i| value(i).is_some_and(|n|
            !n.is_empty() && n.len() <= 10 && n.bytes().all(|b| b.is_ascii_digit())
                && (n == "0" || !n.starts_with('0'))));
        if game_id(source) && game_id(new_id) && source != new_id && source_path == path
            && game_name == name && digest.len() == 64
            && digest.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
            && counts && !s.games.iter().any(|g| g.id == new_id) {
            return Some(new_id);
        }
    }
    None
}
fn restore_preview(s: &Snapshot) -> bool { restore_preview_id(s).is_some() }

fn restore_request(s: &Snapshot, action: &str, value: &str, local_edits: bool) -> bool {
    if matches!(action, "new-game" | "restore-game") {
        return game_start_request(s, value, local_edits);
    }
    if restore_fields(s).is_none() { return true; }
    match action {
        "save" => value.is_empty() && s.can_save && !s.reviewing && !local_edits,
        "confirm" => !local_edits && restore_preview(s) && value == s.review_id,
        "cancel-review" => value.is_empty() && s.reviewing && !local_edits,
        "discard" => value.is_empty() && !s.reviewing,
        "refresh" => value.is_empty(),
        _ => !s.dirty && !s.reviewing && !local_edits,
    }
}

// Confirmed creation must add exactly the previewed identity and preserve existing games.
fn restore_reply_allowed(old: Option<&Snapshot>, action: &str, next: &Snapshot) -> bool {
    let Some(old) = old else { return !matches!(action, "new-game" | "restore-game") };
    if matches!(action, "new-game" | "restore-game") {
        return game_start_reply(old, action, next);
    }
    let Some((name, path)) = restore_fields(old) else { return true };
    let same = next.game_id == old.game_id && same_games(old, next);
    match action {
        "confirm" => {
            restore_preview(old) && next.section == 0 && next.view == 0
                && !next.editing && !next.dirty && !next.reviewing && !next.can_confirm
                && game_id(&next.game_id) && next.game_id != old.game_id
                && !old.games.iter().any(|g| g.id == next.game_id)
                && restore_preview_id(old) == Some(next.game_id.as_str())
                && next.games.len() == old.games.len() + 1
                && old.games.iter().all(|g| next.games.iter().any(|n| n.id == g.id && n.title == g.title))
                && next.games.iter().filter(|g| g.id == next.game_id && g.title == name).count() == 1
        }
        "save" => same && restore_fields(next) == Some((name, path))
            && (!next.reviewing || restore_preview(next)),
        "cancel-review" => same && restore_fields(next) == Some((name, path))
            && !next.reviewing && !next.can_confirm,
        "discard" => same && !next.editing && !next.reviewing && !next.dirty,
        "edit" => same && restore_fields(next).is_some() && !next.reviewing,
        "refresh" => same && restore_fields(next) == Some((name, path))
            && next.reviewing == old.reviewing && next.review_id == old.review_id,
        _ => !old.dirty && !old.reviewing,
    }
}

fn visible_suspended_game(suspended: bool, snapshot: Option<&Snapshot>, game: &str, visible: &str) -> bool {
    suspended && game_id(game) && visible == game && snapshot.is_some_and(|s| s.game_id == game)
}

// OpenAI-Codex_CopyViewAK: An empty selection is valid only in the same live context.
fn same_empty_game(suspended: bool, snapshot: Option<&Snapshot>, game: &str, visible: &str) -> bool {
    !suspended && game.is_empty() && visible.is_empty() && snapshot.is_some_and(|s| s.game_id.is_empty())
}

// Legacy snapshots retain their original notice when no copy is available.
// OpenAI-Codex_SuspendedLocaleAL: A paused view may project only the previously
// validated snapshot in the same visible context. It never grants a capability.
fn paused_view(s: &Snapshot, game: &str, visible: &str) -> bool {
    game == visible && s.game_id == game && (game_id(game)
        || (game.is_empty() && (new_game_name(s).is_some() || restore_fields(s).is_some())))
}

fn paused_hint(lang: i32) -> slint::SharedString {
    super::tr(lang, "Unavailable while paused", "Unavailable while paused",
        "暫停期間無法顯示", "暫停期間無法顯示", "暂停期间无法显示")
}

fn paused_hints() -> Vec<String> {
    (0..5).map(|lang| paused_hint(lang).to_string()).collect()
}

// Legacy rows have no structural translation keys. Never infer them from text.
fn paused_rows(s: &Snapshot, lang: i32) -> Vec<KnowledgeRow> {
    s.rows.iter().map(|r| {
        let mut out = display_row(r, s);
        let projected = s.display.as_ref().and_then(|d| d.rows.get(&r.id)).is_some();
        let binding = s.section == 1 && s.view == 0;
        if !projected && !r.origin.is_empty() {
            out.origin = paused_hint(lang).into();
            out.origin_texts = strings(&paused_hints());
        }
        if binding || (!projected && !r.detail.is_empty()) {
            out.detail = paused_hint(lang).into();
            out.detail_texts = strings(&paused_hints());
        }
        if binding {
            // The stroke summary and conflict controls are not a paused capability.
            out.combination = "".into();
            out.duration = "".into();
            out.device = "".into();
            out.conflict_id = "".into();
            out.conflict_text = "".into();
        }
        out
    }).collect()
}

fn paused_steps(s: &Snapshot, language: &str, lang: i32) -> Vec<KnowledgeRow> {
    if s.ui_copy.is_some() { return copy_steps(s, language); }
    s.steps.iter().map(|r| {
        let mut out = row(r);
        out.title = format!("{} {}", super::tr(lang, "Step", "Step", "步驟", "步驟", "步骤"), r.id).into();
        // Non-change step details are user subjects and remain untouched.
        if s.section == 5 { out.detail = paused_hint(lang).into(); }
        out
    }).collect()
}

// Field IDs are used only in their known editor contexts, never by matching labels.
fn paused_standard_field(s: &Snapshot, f: &Field) -> bool {
    if matches!(s.section, 0 | 2) && s.view == 0 && !s.game_id.is_empty() {
        matches!(f.id.as_str(), "name" | "cost" | "value" | "effect" | "trigger")
    } else {
        // Other editors use fixed schema labels, including unknown legacy fields.
        true
    }
}

fn hide_paused_view(ui: &DeskWindow) {
    let st = ui.global::<Studio>();
    st.set_k_games(model(Vec::<KnowledgeGame>::new()));
    st.set_k_rows(model(Vec::<KnowledgeRow>::new()));
    st.set_k_fields(model(Vec::<KnowledgeField>::new()));
    st.set_k_steps(model(Vec::<KnowledgeRow>::new()));
    st.set_k_binding_profile_name("".into());
    st.set_k_binding_conflicts(model(Vec::<KnowledgeRow>::new()));
    st.set_k_selected_id("".into());
    st.set_k_selected_step("".into());
    st.set_k_query("".into());
    st.set_k_transfer_path("".into());
    // Keep only the existing discard control available when the view is hidden.
    st.set_k_editing(true);
    st.set_k_busy(false);
    st.set_k_dirty(true);
    st.set_k_can_save(false);
    st.set_k_can_delete(false);
    st.set_k_reviewing(false);
    st.set_k_review_id("".into());
    st.set_k_review_title("".into());
    st.set_k_review_lines(strings(&[]));
    st.set_k_can_confirm(false);
    st.set_k_notice(super::text(ui.global::<Desk>().get_lang(), "draft"));
}
fn copy_notice<'a>(s: &'a Snapshot, language: &str) -> &'a str {
    s.ui_copy.as_ref().and_then(|copy| copy_index(language).map(|i| copy.notice[i].as_str()))
        .unwrap_or(s.notice.as_str())
}

// A stale translation is never inferred from the contents of a field.
fn stale_labels(rendered: Option<&str>, current: &str) -> bool {
    rendered.is_some_and(|previous| previous != current)
}

// A review token is exposed only with the matching translated snapshot.
fn review_button_id<'a>(s: &'a Snapshot, rendered: Option<&str>, current: &str, locked: bool) -> &'a str {
    if s.reviewing && s.can_confirm && !locked && rendered == Some(current) {
        s.review_id.as_str()
    } else {
        ""
    }
}

fn draft_language_notice(lang: i32) -> slint::SharedString {
    super::tr(lang,
        "Some labels may use the previous language. Copy draft entries before discarding and reopening Knowledge.",
        "Some labels may use the previous language. Copy draft entries before discarding and reopening Knowledge.",
        "部分標籤可能仍是原有語言。捨棄並重新開啟知識頁前，請先複製草稿內容。",
        "部分標籤可能仍是原有語言。捨棄並重新開啟知識頁前，請先複製草稿內容。",
        "部分标签可能仍是原有语言。放弃并重新打开知识页前，请先复制草稿内容。")
}

fn language(ui: &DeskWindow) -> &'static str {
    match ui.global::<Desk>().get_lang() {
        1 => "en-GB", 2 => "zh-HK", 3 => "zh-TW", 4 => "zh-CN", _ => "en-US",
    }
}

fn model<T: Clone + 'static>(items: Vec<T>) -> slint::ModelRc<T> {
    Rc::new(slint::VecModel::from(items)).into()
}

fn strings(items: &[String]) -> slint::ModelRc<slint::SharedString> {
    model(items.iter().map(|s| s.as_str().into()).collect())
}

fn conflict_row(c: &BindingConflict) -> KnowledgeRow {
    KnowledgeRow {
        id: c.id.as_str().into(), title: c.title.as_str().into(),
        detail: c.step.to_string().as_str().into(), origin: "".into(), version: "".into(),
        cost: "".into(), effect: "".into(), trigger: "".into(), profile: "".into(),
        combination: "".into(), duration: "".into(), device: "".into(),
        conflict_id: "".into(), conflict_text: "".into(),
        origin_texts: strings(&[]), detail_texts: strings(&[]),
    }
}

fn display_row(r: &Row, s: &Snapshot) -> KnowledgeRow {
    let mut out = row(r);
    let Some(d) = s.display.as_ref() else { return out };
    let Some(p) = d.rows.get(&r.id) else { return out };
    out.origin_texts = strings(&display_texts(d, &p.origin));
    if let Some(texts) = binding_texts_for(s, r, p) {
        out.detail_texts = strings(texts);
        // The selected row also renders combination separately. Avoid repeating
        // the old-language summary there; the original wire row remains intact.
        out.combination = "".into();
    } else if p.detail_key == "record" {
        let mut details = Vec::new();
        for lang in 0..5 {
            let mut parts = Vec::new();
            for (key, value) in [("cost", r.cost.as_str()), ("value", p.value.as_str()),
                ("effect", r.effect.as_str()), ("trigger", r.trigger.as_str())] {
                if !value.is_empty() {
                    if let Some(label) = d.texts.get(key).and_then(|texts| texts.get(lang)) {
                        parts.push(format!("{label}: {value}"));
                    }
                }
            }
            details.push(parts.join(" · "));
        }
        out.detail_texts = strings(&details);
    } else {
        out.detail_texts = strings(&display_texts(d, &p.detail_key));
    }
    out
}

fn row(r: &Row) -> KnowledgeRow {
    KnowledgeRow {
        id: r.id.as_str().into(), title: r.title.as_str().into(),
        detail: r.detail.as_str().into(), origin: r.origin.as_str().into(),
        version: r.version.as_str().into(), cost: r.cost.as_str().into(),
        effect: r.effect.as_str().into(), trigger: r.trigger.as_str().into(),
        profile: r.profile.as_str().into(), combination: r.combination.as_str().into(),
        duration: r.duration.as_str().into(), device: r.device.as_str().into(),
        conflict_id: r.conflict_id.as_str().into(), conflict_text: r.conflict_text.as_str().into(),
        origin_texts: strings(&[]), detail_texts: strings(&[]),
    }
}

struct Request {
    id: u64,
    language: &'static str,
    action: String,
    value: String,
    edits: BTreeMap<String, String>,
}

#[derive(Default)]
pub(super) struct KnowledgeHost {
    snapshot: Option<Snapshot>,
    pending: Option<Request>,
    edits: BTreeMap<String, String>,
    suspended: bool,
    language_pending: bool,
    review_language_locked: bool,
    language_edits_held: bool,
    rendered_language: Option<&'static str>,
    review_rearm: bool,
    edited_after_binding: BTreeSet<String>,
    failure: Option<bool>,
    retire_requested: bool,
}

impl KnowledgeHost {
    pub(super) fn busy(&self) -> bool { self.pending.is_some() || self.language_pending || self.review_rearm }

    pub(super) fn write_pending(&self) -> bool {
        self.pending.as_ref().is_some_and(|p| p.action == "confirm")
    }

    pub(super) fn dirty(&self) -> bool {
        !self.edits.is_empty() || self.snapshot.as_ref().is_some_and(|s| s.dirty || s.reviewing)
    }

    pub(super) fn game_id(&self) -> String {
        self.snapshot.as_ref().map_or_else(String::new, |s| s.game_id.clone())
    }

    // Some(true) means a submitted confirmation may have written data.
    pub(super) fn take_failure(&mut self) -> Option<bool> { self.failure.take() }

    pub(super) fn take_retire(&mut self) -> bool { std::mem::take(&mut self.retire_requested) }

    fn background_allowed(&self, draining: bool, worker_busy: bool) -> bool {
        !draining && !worker_busy && self.pending.is_none() && !self.suspended
    }

    fn clear_binding_projection(&mut self) {
        if let Some(s) = self.snapshot.as_mut() {
            s.binding_profile_name.clear();
            s.binding_conflicts.clear();
        }
    }

    fn submission_failed(&mut self) {
        self.clear_binding_projection();
        self.language_pending = false;
        if self.dirty() {
            // Retire the uncertain session before any further requests. Keep
            // the latest local edits available for copying or explicit discard.
            self.suspended = true;
            self.failure = Some(false);
        }
    }

    fn reply_failed(&mut self, write: bool) {
        self.clear_binding_projection();
        self.failure = Some(write);
        self.suspended = self.dirty() || write;
        self.language_pending = false;
    }

    fn review_id_for<'a>(&self, snapshot: &'a Snapshot, ui: &DeskWindow) -> &'a str {
        let locked = self.pending.is_some() || self.suspended || self.review_rearm
            || self.review_language_locked || !self.edits.is_empty();
        review_button_id(snapshot, self.rendered_language, language(ui), locked)
    }

    fn publish_review_controls(&self, ui: &DeskWindow) {
        let st = ui.global::<Studio>();
        let id = self.snapshot.as_ref().map_or("", |s| self.review_id_for(s, ui));
        // Clearing the exposed ID also rearms the Slint submitted-review latch.
        st.set_k_review_id(id.into());
        st.set_k_can_confirm(!id.is_empty());
    }

    fn notice_text(&self, ui: &DeskWindow, snapshot: &Snapshot) -> slint::SharedString {
        let lang = ui.global::<Desk>().get_lang();
        let base: slint::SharedString = if self.suspended {
            let draft = super::text(lang, "draft");
            // A review notice may instruct confirmation, so never expose it here.
            if !snapshot.reviewing && snapshot.ui_copy.is_some() {
                format!("{draft} {}", copy_notice(snapshot, language(ui))).into()
            } else { draft }
        } else { copy_notice(snapshot, language(ui)).into() };
        if self.suspended && snapshot.reviewing { base } else if snapshot.reviewing && self.review_language_locked {
            let guidance = super::tr(lang, "Language changed. Cancel this review and start it again to confirm.",
                "Language changed. Cancel this review and start it again to confirm.",
                "語言已更改。請取消此預覽，再重新預覽以確認。",
                "語言已變更。請取消此檢閱，再重新檢閱以確認。",
                "语言已更改。请取消此预览，再重新预览以确认。");
            format!("{base} {guidance}").into()
        } else if self.language_edits_held && !self.edits.is_empty() {
            let guidance = super::tr(lang, "Draft synchronization is paused. Edit a field to resume validation.",
                "Draft synchronization is paused. Edit a field to resume validation.",
                "草稿同步已暫停。請編輯一個欄位以繼續驗證。",
                "草稿同步已暫停。請編輯一個欄位以繼續驗證。",
                "草稿同步已暂停。请编辑一个字段以继续验证。");
            format!("{base} {guidance}").into()
        } else if self.suspended {
            // A suspended draft remains local until the existing recovery flow verifies it.
            base
        } else if snapshot.ui_copy.is_none() && stale_labels(self.rendered_language, language(ui)) {
            let guidance = if snapshot.display.is_some() {
                super::tr(lang, "Standard field labels follow the selected language. Draft values are unchanged.",
                    "Standard field labels follow the selected language. Draft values are unchanged.",
                    "標準欄位標籤會跟隨所選語言。草稿值保持不變。",
                    "標準欄位標籤會依所選語言顯示。草稿值保持不變。",
                    "标准字段标签会跟随所选语言。草稿值保持不变。")
            } else { draft_language_notice(lang) };
            format!("{base} {guidance}").into()
        } else { base }
    }

    pub(super) fn language_changed(&mut self) {
        // A language change never requests storage or rearms a review.
        self.language_pending = false;
        self.language_edits_held |= !self.edits.is_empty();
        self.review_language_locked |= self.pending.is_some()
            || self.snapshot.as_ref().is_some_and(|s| s.reviewing);
    }

    // Refresh only standard copy for the same visible game; never republish
    // user fields or review data on a language change.
    pub(super) fn refresh_language_notice(&self, ui: &DeskWindow, game: &str) {
        let st = ui.global::<Studio>();
        if self.suspended {
            let visible = st.get_k_game_id();
            if let Some(snapshot) = self.snapshot.as_ref()
                .filter(|s| paused_view(s, game, visible.as_str())) {
                st.set_k_notice(self.notice_text(ui, snapshot));
                st.set_k_steps(model(paused_steps(snapshot, language(ui), ui.global::<Desk>().get_lang())));
                // Update only display-only errors in place; preserve field values and the model.
                let fields = st.get_k_fields();
                for i in 0..fields.row_count() {
                    if let Some(mut field) = fields.row_data(i) {
                        if snapshot.fields.iter().any(|f| f.id == field.id.as_str() && !f.error.is_empty()) {
                            field.error = paused_hint(ui.global::<Desk>().get_lang());
                            fields.set_row_data(i, field);
                        }
                    }
                }
                st.set_k_review_id("".into());
                st.set_k_can_confirm(false);
                st.set_k_review_title("".into());
                st.set_k_review_lines(strings(&[]));
            } else {
                hide_paused_view(ui);
            }
            return;
        }
        if visible_suspended_game(true, self.snapshot.as_ref(), game, st.get_k_game_id().as_str()) {
            if let Some(snapshot) = self.snapshot.as_ref() {
                st.set_k_notice(self.notice_text(ui, snapshot));
                if !self.suspended && snapshot.ui_copy.is_some() {
                    st.set_k_steps(model(copy_steps(snapshot, language(ui))));
                }
            }
            if !review_display_allowed(self.rendered_language, language(ui),
                self.review_language_locked || self.suspended) {
                st.set_k_review_title("".into());
                st.set_k_review_lines(strings(&[]));
                st.set_k_review_id("".into());
                st.set_k_can_confirm(false);
            }
        } else {
            st.set_k_review_id("".into());
            st.set_k_can_confirm(false);
            st.set_k_review_title("".into());
            st.set_k_review_lines(strings(&[]));
            if same_empty_game(self.suspended, self.snapshot.as_ref(), game, st.get_k_game_id().as_str()) {
                // Empty-game drafts and reviews still have a verified presentation context.
                if let Some(snapshot) = self.snapshot.as_ref() {
                    st.set_k_notice(self.notice_text(ui, snapshot));
                }
            } else if self.dirty() || self.suspended {
                // An unverified draft remains local and unarmed.
                st.set_k_notice(draft_language_notice(ui.global::<Desk>().get_lang()));
            }
        }
    }

    fn publish(&self, ui: &DeskWindow) {
        let st = ui.global::<Studio>();
        if self.suspended && self.snapshot.as_ref().is_none_or(|s| {
            let visible = st.get_k_game_id();
            !paused_view(s, visible.as_str(), visible.as_str())
        }) {
            hide_paused_view(ui);
            return;
        }
        let Some(s) = self.snapshot.as_ref() else {
            st.set_k_games(model(Vec::<KnowledgeGame>::new()));
            st.set_k_game_id("".into());
            st.set_k_rows(model(Vec::<KnowledgeRow>::new()));
            st.set_k_binding_profile_name("".into());
            st.set_k_binding_conflicts(model(Vec::<KnowledgeRow>::new()));
            st.set_k_fields(model(Vec::<KnowledgeField>::new()));
            st.set_k_steps(model(Vec::<KnowledgeRow>::new()));
            st.set_k_view(0);
            st.set_k_section(0);
            st.set_k_selected_id("".into());
            st.set_k_selected_step("".into());
            st.set_k_reviewing(false);
            st.set_k_review_id("".into());
            st.set_k_review_lines(strings(&[]));
            st.set_k_review_title("".into());
            st.set_k_editing(false);
            st.set_k_dirty(false);
            st.set_k_can_save(false);
            st.set_k_can_delete(false);
            st.set_k_can_confirm(false);
            st.set_k_busy(false);
            st.set_k_query("".into());
            st.set_k_filter(0);
            st.set_k_page(0);
            st.set_k_more(false);
            st.set_k_transfer_path("".into());
            st.set_k_notice("".into());
            return;
        };
        st.set_k_games(model(s.games.iter().map(|g| KnowledgeGame {
            id: g.id.as_str().into(), title: g.title.as_str().into(),
        }).collect()));
        st.set_k_game_id(s.game_id.as_str().into());
        st.set_k_section(s.section);
        st.set_k_view(s.view);
        st.set_k_rows(model(if self.suspended {
            paused_rows(s, ui.global::<Desk>().get_lang())
        } else { s.rows.iter().map(|r| display_row(r, s)).collect() }));
        // Do not expose a previous selection while a request is in flight or suspended.
        let show_bindings = binding_scope(s) && !self.suspended && self.pending.is_none()
            && st.get_k_game_id().as_str() == s.game_id;
        st.set_k_binding_profile_name(if show_bindings { s.binding_profile_name.as_str().into() } else { "".into() });
        st.set_k_binding_conflicts(model(if show_bindings {
            s.binding_conflicts.iter().map(conflict_row).collect()
        } else { Vec::new() }));
        st.set_k_selected_id(s.selected_id.as_str().into());
        st.set_k_fields(model(s.fields.iter().map(|f| {
            let value = self.edits.get(&f.id).unwrap_or(&f.value);
            let (mut labels, mut help, mut choices) = field_display(s, f, value);
            let projected = s.display.as_ref().and_then(|d| d.fields.get(&f.id));
            let mut type_texts = projected.and_then(|p| s.display.as_ref().map(|d|
                display_texts(d, &p.type_label))).unwrap_or_default();
            if self.suspended && projected.is_none() {
                if paused_standard_field(s, f) { labels = paused_hints(); }
                if !f.type_label.is_empty() { type_texts = paused_hints(); }
                if !f.help.is_empty() { help = paused_hints(); }
                choices = f.choices.iter().flat_map(|_| paused_hints()).collect();
            }
            // Captions may be projected while paused, but wire choices stay hidden.
            let choice_values: Vec<String> = if self.suspended { Vec::new() }
                else { projected.map_or_else(Vec::new, |p|
                    p.choices.iter().map(|key| choice_value(key).to_string()).collect()) };
            let selected = if self.suspended { "" } else { projected.map_or("", |p| {
                if choice_values.iter().any(|v| v == value) { value.as_str() } else { p.selected.as_str() }
            }) };
            KnowledgeField {
            id: f.id.as_str().into(), label: f.label.as_str().into(), kind: f.kind.as_str().into(),
            label_texts: strings(&labels), type_texts: strings(&type_texts),
            help_texts: strings(&help), choice_texts: strings(&choices),
            choice_values: strings(&choice_values), selected_choice: selected.into(),
            value: self.edits.get(&f.id).unwrap_or(&f.value).as_str().into(),
            mandatory: f.mandatory, readonly: f.readonly || self.suspended,
            type_label: if self.suspended && !f.type_label.is_empty() {
                paused_hint(ui.global::<Desk>().get_lang())
            } else { f.type_label.as_str().into() },
            help: if self.suspended && !help.is_empty() {
                paused_hint(ui.global::<Desk>().get_lang())
            } else if s.section == 1 && s.view == 0 && f.id == "strokes" {
                binding_help(ui.global::<Desk>().get_lang(), self.edits.get(&f.id).unwrap_or(&f.value), &f.help).into()
            } else { f.help.as_str().into() },
            error: if self.suspended && !f.error.is_empty() { paused_hint(ui.global::<Desk>().get_lang()) }
                else { f.error.as_str().into() },
            choices: strings(&f.choices),
        }}).collect()));
        st.set_k_query(s.query.as_str().into());
        st.set_k_filter(s.filter);
        st.set_k_page(s.page);
        st.set_k_more(s.more);
        st.set_k_editing(s.editing);
        st.set_k_dirty(self.dirty() || self.suspended);
        let locked = self.pending.is_some() || self.suspended || !self.edits.is_empty();
        // A held draft can be explicitly submitted for review after a language switch.
        let held_save = self.language_edits_held && s.editing && !s.reviewing
            && self.pending.is_none() && !self.suspended;
        st.set_k_can_save(s.can_save && (!locked || held_save));
        st.set_k_can_delete(s.can_delete && !locked);
        st.set_k_busy(self.pending.is_some());
        st.set_k_transfer_path(s.transfer_path.as_str().into());
        st.set_k_steps(model(if self.suspended {
            paused_steps(s, language(ui), ui.global::<Desk>().get_lang())
        } else { copy_steps(s, language(ui)) }));
        st.set_k_selected_step(s.selected_step.as_str().into());
        st.set_k_reviewing(s.reviewing && !self.suspended);
        self.publish_review_controls(ui);
        let show_review = review_display_allowed(self.rendered_language, language(ui),
            self.review_language_locked || self.suspended);
        st.set_k_review_title(if show_review { s.review_title.as_str().into() } else { "".into() });
        st.set_k_review_lines(if show_review { strings(&s.review_lines) } else { strings(&[]) });

        st.set_k_notice(self.notice_text(ui, s));
    }

    fn submit(&mut self, ui: &DeskWindow, worker: &mut Worker, action: &str, value: &str) -> bool {
        if self.pending.is_some() || worker.busy() || self.language_edits_held { return false; }
        let st = ui.global::<Studio>();
        let params = json!({
            "action": action, "value": value, "edits": self.edits,
            "query": st.get_k_query().as_str(), "filter": st.get_k_filter(),
            "language": language(ui), "display_schema": 1, "copy_schema": 1,
        });
        match worker.submit("workspace_knowledge", params) {
            Ok(id) => {
                if action == "binding-step" { self.edited_after_binding.clear(); }
                self.pending = Some(Request {
                    id, language: language(ui), action: action.into(), value: value.into(), edits: self.edits.clone(),
                });
                self.language_pending = false;
                self.publish(ui);
                true
            }
            Err(_) => {
                self.submission_failed();
                self.publish(ui);
                super::notice(ui, if self.suspended { "draft" } else { "failed" });
                false
            }
        }
    }

    pub(super) fn activate(&mut self, ui: &DeskWindow, worker: &mut Worker, game: &str) {
        if self.suspended && self.game_id() == game {
            self.publish(ui);
        } else if self.suspended {
            hide_paused_view(ui);
            super::notice(ui, "draft");
        } else {
            let action = if game.is_empty() { "refresh" } else { "game" };
            let _ = self.submit(ui, worker, action, game);
        }
    }

    pub(super) fn handle(&mut self, ui: &DeskWindow, worker: &mut Worker, op: &str, value: &str) -> bool {
        if let Some(id) = op.strip_prefix("field-") {
            let valid_field = self.snapshot.as_ref().is_some_and(|s| s.editing
                && (!(s.section == 1 && matches!(id, "binding-action" | "strokes"))
                    || (!s.reviewing && self.pending.as_ref().is_none_or(|p| matches!(p.action.as_str(), "edit" | "binding-step"))))
                && (restore_fields(s).is_none() || (!s.reviewing
                    && self.pending.as_ref().is_none_or(|p| p.action == "edit")))
                && s.fields.iter().any(|f| f.id == id && !f.readonly));
            if !self.suspended && valid_field && valid_edit(id, value) {
                if self.pending.as_ref().is_some_and(|p| p.action == "binding-step") {
                    self.edited_after_binding.insert(id.into());
                }
                self.language_edits_held = false; // A new explicit edit resumes synchronization.
                self.edits.insert(id.into(), value.into());
                if self.pending.is_none() && !worker.busy() {
                    let _ = self.submit(ui, worker, "edit", "");
                } else {
                    self.publish(ui);
                }
            } else { super::notice(ui, "failed"); }
            return true;
        }
        let Some(action) = op.strip_prefix("knowledge-") else { return false };
        if !matches!(action, "refresh" | "game" | "new-game" | "restore-game" | "section" | "search" | "filter"
            | "page" | "select" | "new" | "save" | "discard" | "review-delete" | "locate"
            | "preview-import" | "review-export" | "select-step" | "review-restore" | "confirm"
            | "cancel-review" | "fields" | "new-field" | "review-delete-field" | "profiles" | "binding-step"
            | "new-profile" | "copy-profile" | "edit-profile" | "use-profile" | "preview-restore-file") {
            super::notice(ui, "failed");
            return true;
        }
        if self.suspended && action == "discard" && value.is_empty() && !worker.busy()
            && self.pending.is_none()
        {
            // Discard only after the user's explicit action. Retire the old
            // session locally rather than sending anything to a revoked worker.
            self.discard_local(ui);
            self.retire_requested = true;
            return true;
        }
        if action == "confirm" {
            let allowed = self.snapshot.as_ref().is_some_and(|s| {
                let id = self.review_id_for(s, ui);
                !id.is_empty() && id == value && restore_request(s, action, value, !self.edits.is_empty())
            });
            if !allowed || worker.busy() {
                // A rejected click may already have set Slint's submitted-review.
                // Hide the ID until a later tick before exposing the same token again.
                if !self.suspended && self.snapshot.as_ref().is_some_and(|s| s.reviewing && s.review_id == value) {
                    self.review_rearm = true;
                    self.publish(ui);
                }
                super::notice(ui, if self.suspended { "draft" } else { "busy" });
                return true;
            }
        }
        if !self.suspended && draft_blocks_navigation(action, self.dirty()) {
            // Restore any controls changed before the callback without losing the editor.
            self.publish(ui);
            let reviewing = self.snapshot.as_ref().is_some_and(|s| s.reviewing);
            super::notice(ui, if reviewing { "busy" } else { "" });
            return true;
        }
        if self.suspended || self.pending.is_some() || worker.busy() {
            super::notice(ui, if self.suspended { "draft" } else { "busy" });
            return true;
        }
        if action == "binding-step" {
            let allowed = self.snapshot.as_ref().is_some_and(|s| {
                let st = ui.global::<Studio>();
                let Some((_, strokes)) = binding_context(s) else { return false };
                (self.rendered_language == Some(language(ui)) || s.display.is_some())
                    && !self.language_pending && !self.review_rearm
                    && st.get_k_game_id().as_str() == s.game_id
                    && self.edits.keys().all(|k| k == "binding-action" || k == "strokes")
                    && binding_step(self.edits.get("strokes").unwrap_or(&strokes.value), value).is_some()
            });
            if !allowed {
                self.publish(ui);
                super::notice(ui, "failed");
                return true;
            }
        }
        if (action == "filter" && (!matches!(value, "0" | "1")
            || !self.snapshot.as_ref().is_some_and(filter_view)))
            || (matches!(action, "new-game" | "restore-game") && self.snapshot.is_none())
            || self.snapshot.as_ref().is_some_and(|s| !restore_request(s, action, value, !self.edits.is_empty()))
        {
            super::notice(ui, "failed");
            return true;
        }
        if self.snapshot.as_ref().is_some_and(|s| !binding_navigation(s, action, value)
            || (binding_scope(s) && matches!(action, "new" | "locate")
                && ui.global::<Studio>().get_k_game_id().as_str() != s.game_id))
        {
            super::notice(ui, "failed");
            return true;
        }
        let in_changes = self.snapshot.as_ref().is_some_and(|s| s.section == 5);
        if in_changes || (action == "section" && value == "5") {
            if self.dirty() || !self.snapshot.as_ref().is_some_and(|s| change_request(s, action, value)) {
                super::notice(ui, "failed");
                return true;
            }
        }
        // Only a new user action can release a language-held draft.
        self.language_edits_held = false;
        let _ = self.submit(ui, worker, action, value);
        true
    }

    pub(super) fn tick(&mut self, ui: &DeskWindow, worker: &mut Worker, draining: bool) {
        if self.review_rearm && self.pending.is_none() && !worker.busy() {
            self.review_rearm = false;
            self.publish_review_controls(ui);
        }
        if let Some(request) = self.pending.as_ref() {
            let id = request.id;
            let Some(reply) = worker.poll() else { return };
            let request = self.pending.take().expect("pending knowledge request");
            let decoded = if reply.id == id && reply.frame_rgb.is_none() {
                reply.result.ok().and_then(|v| serde_json::from_value::<Snapshot>(v).ok())
                    .filter(|s| valid(s) && valid_copy(s, request.language))
            } else { None };
            let decoded = decoded.filter(|next| {
                if !binding_projection_reply(self.snapshot.as_ref(), &request.action, &request.value, next) {
                    return false;
                }
                if request.action == "filter" && !self.snapshot.as_ref().is_some_and(|old|
                    filter_view(old) && next.section == old.section && next.view == old.view
                        && next.game_id == old.game_id && next.filter.to_string() == request.value && next.page == 0)
                { return false; }
                if request.action == "binding-step" && !self.snapshot.as_ref()
                    .is_some_and(|old| binding_reply_allowed(old, next, &request.edits, &request.value))
                { return false; }
                if !change_reply_allowed(self.snapshot.as_ref(), &request.action, &request.value, next)
                    || !restore_reply_allowed(self.snapshot.as_ref(), &request.action, next) { return false; }
                if matches!(request.action.as_str(), "new-game" | "restore-game") {
                    return request.value.is_empty() && self.snapshot.as_ref()
                        .is_some_and(|old| game_start_reply(old, &request.action, next));
                }
                let previous = self.game_id();
                if request.action == "game" {
                    next.game_id == request.value
                } else if request.action == "confirm" {
                    previous.is_empty() || !next.game_id.is_empty()
                } else {
                    previous.is_empty() || next.game_id == previous
                }
            });
            let Some(next) = decoded else {
                let write = request.action == "confirm";
                self.reply_failed(write);
                super::notice(ui, if write { "write-unknown" } else { "failed" });
                self.publish(ui);
                return;
            };
            // An edit arriving during a submitted confirmation cannot be attached
            // to the newly selected editor. Keep it for explicit review.
            let changed_after = self.edits.iter().any(|(k, v)| request.edits.get(k) != Some(v));
            if changed_after && !matches!(request.action.as_str(), "edit" | "binding-step") {
                self.suspended = true;
                self.language_pending = false;
                super::notice(ui, "draft");
                self.publish(ui);
                return;
            }
            for (key, value) in request.edits {
                if !(request.action == "binding-step" && self.edited_after_binding.contains(&key))
                    && self.edits.get(&key) == Some(&value) { self.edits.remove(&key); }
            }
            // A reply may have been produced before the most recent language change.
            if request.action == "binding-step" { self.edited_after_binding.clear(); }
            self.rendered_language = Some(request.language);
            if self.edits.is_empty() { self.language_edits_held = false; }
            self.language_pending = false;
            if !next.reviewing { self.review_language_locked = false; }
            else if request.language != language(ui) { self.review_language_locked = true; }
            self.snapshot = Some(next);
            self.publish(ui);
        }
        if self.background_allowed(draining, worker.busy()) {
            if !self.edits.is_empty() && !self.language_edits_held {
                let _ = self.submit(ui, worker, "edit", "");
            }
        }
    }

    pub(super) fn discard_local(&mut self, ui: &DeskWindow) {
        self.snapshot = None;
        self.rendered_language = None;
        self.edited_after_binding.clear();
        self.review_rearm = false;
        self.review_language_locked = false;
        self.language_edits_held = false;
        self.pending = None;
        self.edits.clear();
        self.suspended = false;
        self.language_pending = false;
        self.publish(ui);
    }

    // A revoked session cannot safely submit its old draft. Keep the local
    // text available for copying until the user explicitly discards it.
    pub(super) fn suspend(&mut self, ui: &DeskWindow) {
        self.clear_binding_projection();
        self.edited_after_binding.clear();
        self.review_rearm = false;
        self.language_pending = false;
        self.pending = None;
        if self.dirty() {
            self.suspended = true;
        } else {
            self.snapshot = None;
            self.edits.clear();
            self.suspended = false;
        }
        self.publish(ui);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn binding_texts_are_strictly_scoped_and_keep_wire_values() {
        use slint::Model;
        let mut s = binding_projection_fixture();
        s.rows[0].profile = "Profile 是".into();
        s.binding_profile_name = "Profile 是".into();
        s.rows[0].title = "Keyboard 是".into();
        s.rows[0].detail = "Keyboard A".into();
        s.rows[0].combination = "Keyboard A".into();
        s.display = Some(serde_json::from_value(json!({
            "fields": {}, "rows": {}, "texts": {"manual":["Manual","Manual","手動","手動","手动"]}
        })).unwrap());
        let selected = s.selected_id.clone();
        let other = s.rows[1].id.clone();
        let legacy = json!({"origin":"manual", "detail_key":"", "value":""});
        let texts = json!(["Keyboard A", "Keyboard A", "鍵盤 A", "鍵盤 A", "键盘 A"]);
        let mut projected = legacy.clone();
        projected["binding_texts"] = texts.clone();
        {
            let rows = &mut s.display.as_mut().unwrap().rows;
            rows.insert(selected.clone(), serde_json::from_value(projected.clone()).unwrap());
            rows.insert(other.clone(), serde_json::from_value(legacy.clone()).unwrap());
        }
        assert!(valid_display(&s));
        let row = display_row(&s.rows[0], &s);
        assert_eq!(row.title.as_str(), "Keyboard 是");
        assert_eq!(row.profile.as_str(), "Profile 是");
        for (i, expected) in ["Keyboard A", "Keyboard A", "鍵盤 A", "鍵盤 A", "键盘 A"].iter().enumerate() {
            assert_eq!(row.detail_texts.row_data(i).unwrap().as_str(), *expected);
        }
        assert_eq!(s.rows[0].detail, "Keyboard A");
        assert_eq!(s.rows[0].combination, "Keyboard A");
        assert!(paused_rows(&s, 4)[0].detail_texts.row_data(4).unwrap().as_str() != "键盘 A");

        let mut bad = s.clone();
        bad.selected_id = other.clone();
        assert!(!valid_display(&bad));
        bad = s.clone();
        bad.rows[0].profile = "Other".into();
        assert!(!valid_display(&bad));
        bad = s.clone();
        bad.rows[0].detail = "Different".into();
        assert!(!valid_display(&bad));
        bad = s.clone();
        bad.section = 0;
        assert!(!valid_display(&bad));
        bad = s.clone();
        bad.view = 2;
        assert!(!valid_display(&bad));
        bad = s.clone();
        bad.reviewing = true;
        assert!(!valid_display(&bad));
        bad = s.clone();
        bad.binding_profile_name.clear();
        assert!(!valid_display(&bad));
        bad = s.clone();
        bad.display.as_mut().unwrap().rows.get_mut(&selected).unwrap().binding_texts =
            Some(std::array::from_fn(|_| "Other".into()));
        assert!(!valid_display(&bad));
        bad = s.clone();
        let rows = &mut bad.display.as_mut().unwrap().rows;
        rows.get_mut(&other).unwrap().binding_texts = rows[&selected].binding_texts.clone();
        assert!(!valid_display(&bad));
        bad = s.clone();
        bad.display.as_mut().unwrap().rows.get_mut(&selected).unwrap().binding_texts = None;
        assert!(valid_display(&bad));
        assert!(display_row(&bad.rows[0], &bad).detail_texts.row_count() == 0);
    }

    #[test]
    fn binding_texts_reject_malformed_present_values() {
        let legacy = json!({"origin":"manual", "detail_key":"", "value":""});
        assert!(serde_json::from_value::<DisplayRow>(legacy.clone()).unwrap().binding_texts.is_none());
        for value in [
            json!(null), json!("text"), json!([]), json!(["a","b","c","d"]),
            json!(["a","b","c","d",""]), json!(["a","b","c","d","x\0y"]),
            json!(["a","b","c","d","界".repeat(1366)]), json!(["a","b","c","d",5]),
        ] {
            let mut wire = legacy.clone();
            wire["binding_texts"] = value;
            assert!(serde_json::from_value::<DisplayRow>(wire).is_err());
        }
        let mut wire = legacy;
        wire["unexpected"] = json!(true);
        assert!(serde_json::from_value::<DisplayRow>(wire).is_err());
    }

    #[test]
    fn empty_game_language_changes_keep_guidance_but_never_rearm_reviews() {
        for restore in [false, true] {
            let mut s = restore_snapshot("Synthetic game", if restore { "/local/backup.json" } else { "" });
            if !restore { s.fields.retain(|f| f.id == "game-name"); }
            s.notice = "Review ready".into();
            s.ui_copy = Some(UiCopy {
                language: "en-US".into(),
                notice: std::array::from_fn(|i| if i == 0 { s.notice.clone() } else { format!("Notice {i}") }),
                steps: Vec::new(),
            });
            s.reviewing = true;
            s.can_confirm = true;
            s.review_id = "ticket".into();
            s.review_lines = vec!["Original review".into()];
            assert!(same_empty_game(false, Some(&s), "", ""));
            assert!(!same_empty_game(true, Some(&s), "", ""));
            assert!(!same_empty_game(false, Some(&s), "other", ""));
            assert!(!same_empty_game(false, Some(&s), "", "other"));
            assert!(!same_empty_game(false, None, "", ""));
            assert_eq!(copy_notice(&s, "zh-TW"), "Notice 3");
            let mut legacy = s.clone();
            legacy.ui_copy = None;
            assert_eq!(copy_notice(&legacy, "zh-TW"), "Review ready");
            let mut host = KnowledgeHost { snapshot: Some(s), rendered_language: Some("en-US"), ..Default::default() };
            host.language_changed();
            host.language_changed();
            assert!(host.review_language_locked);
            let snapshot = host.snapshot.as_ref().unwrap();
            assert!(review_button_id(snapshot, host.rendered_language, "en-US", host.review_language_locked).is_empty());
            assert_eq!(snapshot.review_id, "ticket");
            assert_eq!(snapshot.review_lines, ["Original review"]);
        }
    }


    fn copy_fixture() -> Snapshot {
        let mut s = audit_snapshot(0, &[3, 2], false);
        s.notice = "Ready".into();
        s.ui_copy = Some(UiCopy {
            language: "en-US".into(),
            notice: std::array::from_fn(|i| if i == 0 { s.notice.clone() } else { format!("Notice {i}") }),
            steps: s.steps.iter().map(|r| StepCopy {
                id: r.id.clone(),
                title: std::array::from_fn(|i| if i == 0 { r.title.clone() } else { format!("Title {i}") }),
                detail: Some(std::array::from_fn(|i| if i == 0 { r.detail.clone() } else { format!("Detail {i}") })),
            }).collect(),
        });
        s
    }

    #[test]
    fn paused_projection_is_bound_to_the_visible_game_and_keeps_subjects() {
        let mut s = copy_fixture();
        s.section = 4;
        for step in &mut s.ui_copy.as_mut().unwrap().steps { step.detail = None; }
        s.steps[0].detail = "User subject 是".into();
        let game = s.game_id.clone();
        assert!(paused_view(&s, &game, &game));
        assert!(!paused_view(&s, &game, &"b".repeat(32)));
        assert!(!paused_view(&s, &"b".repeat(32), &game));
        assert!(!paused_view(&s, "", ""));
        let mut host = KnowledgeHost { snapshot: Some(s.clone()), suspended: true, ..Default::default() };
        host.edits.insert("name".into(), "Original 用户输入".into());
        for (i, lang) in ["en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"].iter().enumerate() {
            host.language_changed();
            let rows = paused_steps(host.snapshot.as_ref().unwrap(), lang, i as i32);
            assert_eq!(rows[0].title.as_str(), if i == 0 { s.steps[0].title.as_str() } else {
                // The title is a fixed projection, while the subject is untouched.
                ["", "Title 1", "Title 2", "Title 3", "Title 4"][i]
            });
            assert_eq!(rows[0].detail.as_str(), "User subject 是");
            assert_eq!(copy_notice(&s, lang), s.ui_copy.as_ref().unwrap().notice[i]);
            assert!(!host.background_allowed(false, false));
            assert!(host.snapshot.as_ref().unwrap().review_id.is_empty());
            assert_eq!(host.edits.get("name").map(String::as_str), Some("Original 用户输入"));
        }
        assert!(host.suspended);
    }

    #[test]
    fn paused_legacy_and_review_never_expose_stale_system_copy_or_rearm() {
        let mut s = copy_fixture();
        s.ui_copy = None;
        s.section = 5;
        s.reviewing = true;
        s.can_confirm = true;
        s.review_id = "ticket".into();
        let game = s.game_id.clone();
        assert!(paused_view(&s, &game, &game));
        for (i, lang) in ["en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"].iter().enumerate() {
            let rows = paused_steps(&s, lang, i as i32);
            assert!(rows[0].title.as_str().ends_with(s.steps[0].id.as_str()));
            assert_eq!(rows[0].detail, paused_hint(i as i32));
            assert_eq!(paused_hints()[i], paused_hint(i as i32).as_str());
            assert_eq!(review_button_id(&s, Some(*lang), lang, true), "");
        }
        assert_eq!(s.review_id, "ticket");
        for restore in [false, true] {
            let mut empty = restore_snapshot("Draft name", if restore { "/local/backup.json" } else { "" });
            if !restore { empty.fields.retain(|f| f.id == "game-name"); }
            assert!(paused_view(&empty, "", ""));
            assert!(!paused_view(&empty, "", &game));
            assert!(!paused_view(&empty, &game, &game));
        }
    }
    #[test]
    fn paused_rows_use_only_validated_keys_and_keep_user_values() {
        use slint::Model;
        let mut s = audit_snapshot(0, &[], false);
        s.section = 2;
        s.view = 0;
        let mut r: Row = serde_json::from_value(json!({
            "id":"card", "title":"User name 是", "detail":"Old caption", "origin":"Old origin",
            "version":"1", "cost":"0", "effect":"User effect", "trigger":"",
            "profile":"", "combination":"", "duration":"", "device":"",
            "conflict_id":"", "conflict_text":""
        })).unwrap();
        s.rows.push(r.clone());
        let legacy = paused_rows(&s, 3);
        assert_eq!(legacy[0].title.as_str(), "User name 是");
        assert_eq!(legacy[0].origin_texts.row_data(3).unwrap(), paused_hint(3));
        assert_eq!(legacy[0].detail_texts.row_data(3).unwrap(), paused_hint(3));
        s.display = Some(serde_json::from_value(json!({
            "fields": {}, "rows": {"card":{"origin":"manual","detail_key":"record","value":"0"}},
            "texts": {
                "manual":["Manual","Manual","手動","手動","手动"],
                "cost":["Cost","Cost","費用","費用","费用"],
                "value":["Value","Value","數值","數值","数值"],
                "effect":["Effect","Effect","效果","效果","效果"],
                "trigger":["Trigger","Trigger","觸發","觸發","触发"]
            }
        })).unwrap());
        assert!(valid_display(&s));
        let rows = paused_rows(&s, 3);
        assert_eq!(rows[0].title.as_str(), "User name 是");
        assert_eq!(rows[0].origin_texts.row_data(3).unwrap().as_str(), "手動");
        assert_eq!(rows[0].detail_texts.row_data(3).unwrap().as_str(), "費用: 0 · 數值: 0 · 效果: User effect");
        s.section = 1;
        r.combination = "Old binding summary".into();
        r.conflict_id = "other".into();
        s.rows[0] = r;
        s.display = None;
        let rows = paused_rows(&s, 2);
        assert!(rows[0].combination.is_empty() && rows[0].conflict_id.is_empty());
        assert_eq!(s.rows[0].combination, "Old binding summary");
    }
    #[test]
    fn copy_requires_matching_language_rows_and_bounded_text() {
        let s = copy_fixture();
        assert!(valid_copy(&s, "en-US"));
        assert!(!valid_copy(&s, "zh-TW"));
        let mut bad = s.clone();
        bad.ui_copy.as_mut().unwrap().steps.swap(0, 1);
        assert!(!valid_copy(&bad, "en-US"));
        let mut bad = s.clone();
        bad.ui_copy.as_mut().unwrap().notice[0] = "Other".into();
        assert!(!valid_copy(&bad, "en-US"));
        for text in ["".to_string(), "bad\ntext".into(), "x".repeat(1025)] {
            let mut bad = s.clone();
            bad.ui_copy.as_mut().unwrap().steps[0].title[2] = text;
            assert!(!valid_copy(&bad, "en-US"));
        }
        let mut bad = s.clone();
        bad.ui_copy.as_mut().unwrap().steps[0].detail = None;
        assert!(!valid_copy(&bad, "en-US"));
        assert!(copy_object(Value::Null).is_err());
        assert!(serde_json::from_value::<StepCopy>(json!({"id":"3","title":["a","b","c","d","e"]})).is_err());
    }

    #[test]
    fn copy_changes_only_standard_step_text_and_never_rearms_review() {
        let mut s = copy_fixture();
        let projected = copy_steps(&s, "zh-TW");
        assert_eq!(projected[0].title.as_str(), "Title 3");
        assert_eq!(projected[0].detail.as_str(), "Detail 3");
        s.section = 4;
        s.steps[0].detail = "User subject · Changed".into();
        for step in &mut s.ui_copy.as_mut().unwrap().steps { step.detail = None; }
        assert!(valid_copy(&s, "en-US"));
        let projected = copy_steps(&s, "zh-TW");
        assert_eq!(projected[0].detail.as_str(), "User subject · Changed");
        assert_eq!(s.steps[0].detail, "User subject · Changed");
        s.reviewing = true;
        s.can_confirm = true;
        s.review_id = "ticket".into();
        s.review_lines = vec!["Original review".into()];
        let mut host = KnowledgeHost { snapshot: Some(s), rendered_language: Some("en-US"), ..Default::default() };
        host.language_changed();
        host.language_changed();
        assert!(host.review_language_locked);
        assert!(!review_display_allowed(host.rendered_language, "en-US", host.review_language_locked));
        assert_eq!(host.snapshot.as_ref().unwrap().review_lines, ["Original review"]);
        assert_eq!(host.snapshot.as_ref().unwrap().review_id, "ticket");
        assert!(review_button_id(host.snapshot.as_ref().unwrap(), Some("en-US"), "en-US", true).is_empty());
    }

    fn audit_snapshot(page: i32, ids: &[u64], more: bool) -> Snapshot {
        let row = |n: &u64| json!({
            "id": n.to_string(), "title": format!("#{n} · Knowledge"),
            "detail": "Changed · Revision 1", "origin": "", "version": "", "cost": "",
            "effect": "", "trigger": "", "profile": "", "combination": "", "duration": "",
            "device": "", "conflict_id": "", "conflict_text": ""
        });
        let id = "a".repeat(32);
        serde_json::from_value(json!({
            "games": [{"id": id, "title": "Game"}], "game_id": id,
            "section": 5, "view": 0, "rows": [], "selected_id": "", "fields": [],
            "query": "", "filter": 0, "page": page, "more": more, "editing": false,
            "dirty": false, "can_save": false, "can_delete": false, "busy": false,
            "transfer_path": "", "steps": ids.iter().map(row).collect::<Vec<_>>(),
            "selected_step": "", "reviewing": false, "review_id": "", "review_title": "",
            "review_lines": [], "can_confirm": false, "notice": ""
        })).unwrap()
    }

    #[test]
    fn filters_are_limited_to_entry_views() {
        let mut snapshot = audit_snapshot(0, &[], false);
        snapshot.filter = 1;
        assert!(!filter_view(&snapshot) && !valid(&snapshot));
        for section in [0, 1, 2] {
            snapshot.section = section;
            snapshot.view = 0;
            assert!(filter_view(&snapshot) && valid(&snapshot));
            snapshot.view = 1;
            assert!(!filter_view(&snapshot) && !valid(&snapshot));
        }
        snapshot.section = 3;
        snapshot.view = 0;
        assert!(!filter_view(&snapshot) && !valid(&snapshot));
    }

    fn binding_projection_fixture() -> Snapshot {
        let mut s = audit_snapshot(0, &[2, 1], false);
        s.section = 1;
        s.rows = std::mem::take(&mut s.steps);
        s.rows[0].id = "b".repeat(32);
        s.rows[0].title = "Jump".into();
        s.rows[0].conflict_id = "c".repeat(32);
        s.rows[1].id = "c".repeat(32);
        s.rows[1].title = "Move".into();
        s.selected_id = s.rows[0].id.clone();
        s.binding_profile_name = "Profile".into();
        s.binding_conflicts = vec![BindingConflict { id: "c".repeat(32), title: "Move".into(), step: 2 }];
        s
    }

    #[test]
    fn dirty_binding_navigation_preserves_the_current_editor() {
        let mut s = binding_projection_fixture();
        let opponent = s.binding_conflicts[0].id.clone();
        let selected = s.selected_id.clone();
        assert!(binding_navigation(&s, "locate", &opponent));
        s.dirty = true;
        for action in ["select", "locate", "game", "section", "search", "filter", "page",
            "new", "fields", "profiles", "edit-profile", "use-profile"] {
            assert!(draft_blocks_navigation(action, s.dirty));
        }
        assert!(!binding_navigation(&s, "locate", &opponent));
        assert_eq!(s.selected_id, selected);
        assert_eq!(s.binding_conflicts[0].id, opponent);
        for action in ["edit", "binding-step", "save", "discard", "refresh", "confirm", "cancel-review"] {
            assert!(!draft_blocks_navigation(action, s.dirty));
        }
        // Local edits also block navigation before the service reports dirty.
        s.dirty = false;
        assert!(draft_blocks_navigation("select", true));
        assert!(draft_blocks_navigation("locate", true));
        // A successful save or explicit discard clears the guard.
        assert!(!draft_blocks_navigation("select", s.dirty));
        assert!(!draft_blocks_navigation("locate", s.dirty));
        assert!(binding_navigation(&s, "locate", &opponent));
    }

    #[test]
    fn binding_projection_is_bounded_and_scoped() {
        let good = binding_projection_fixture();
        assert!(valid(&good));
        assert!(binding_navigation(&good, "new", ""));
        assert!(binding_navigation(&good, "locate", &"c".repeat(32)));
        assert!(!binding_navigation(&good, "locate", &"d".repeat(32)));
        let mut bad = good.clone();
        bad.dirty = true;
        assert!(!binding_navigation(&bad, "locate", &"c".repeat(32)));
        bad = good.clone();
        bad.binding_profile_name.clear();
        assert!(!valid(&bad));
        bad.binding_conflicts.clear();
        bad.rows[0].conflict_id.clear();
        assert!(valid(&bad) && !binding_navigation(&bad, "new", ""));
        for step in [0, 33, u32::MAX] {
            bad = good.clone();
            bad.binding_conflicts[0].step = step;
            assert!(!valid(&bad));
        }
        bad = good.clone();
        bad.binding_conflicts.push(bad.binding_conflicts[0].clone());
        assert!(!valid(&bad));
        bad = good.clone();
        bad.binding_conflicts[0].id = bad.selected_id.clone();
        assert!(!valid(&bad));
        bad = good.clone();
        bad.binding_conflicts[0].title = "x".repeat(129);
        assert!(!valid(&bad));
        bad = good.clone();
        bad.binding_profile_name = "x".repeat(81);
        assert!(!valid(&bad));
        bad = good.clone();
        bad.section = 0;
        assert!(!valid(&bad));
        bad = good.clone();
        bad.view = 2;
        assert!(!valid(&bad));
        bad = good.clone();
        bad.game_id = "d".repeat(32);
        assert!(!valid(&bad));
        bad = good.clone();
        bad.binding_conflicts = (0..256).map(|n| BindingConflict {
            id: format!("{n:032x}"), title: "Other".into(), step: 1,
        }).collect();
        assert!(!valid(&bad));
        for wire in [json!({"id":"x","title":"y","step":true}),
            json!({"id":"x","title":"y","step":1.5}),
            json!({"id":"x","title":"y","step":1,"extra":0})] {
            assert!(serde_json::from_value::<BindingConflict>(wire).is_err());
        }
    }

    #[test]
    fn binding_projection_rejects_stale_selection_and_revoked_context() {
        let old = binding_projection_fixture();
        let mut next = old.clone();
        assert!(binding_projection_reply(Some(&old), "refresh", "", &next));
        assert!(!binding_projection_reply(None, "refresh", "", &next));
        next.game_id = "d".repeat(32);
        assert!(!binding_projection_reply(Some(&old), "refresh", "", &next));
        next = old.clone();
        next.binding_profile_name = "Other".into();
        assert!(!binding_projection_reply(Some(&old), "refresh", "", &next));
        next = old.clone();
        next.selected_id = "c".repeat(32);
        assert!(binding_projection_reply(Some(&old), "locate", &"c".repeat(32), &next));
        assert!(!binding_projection_reply(Some(&old), "locate", &"d".repeat(32), &next));
        assert!(!binding_projection_reply(Some(&old), "refresh", "", &next));
        next = old.clone();
        assert!(!binding_projection_reply(Some(&old), "game", &old.game_id, &next));
        assert!(!binding_projection_reply(Some(&old), "new", "", &next));
        let mut cleared = old.clone();
        cleared.binding_profile_name.clear();
        cleared.binding_conflicts.clear();
        assert!(binding_projection_reply(Some(&cleared), "select", &old.selected_id, &old));
        assert!(!binding_projection_reply(Some(&cleared), "locate", &old.selected_id, &old));
        cleared.game_id = "d".repeat(32);
        assert!(!binding_projection_reply(Some(&cleared), "select", &old.selected_id, &old));
    }

    #[test]
    fn controller_help_uses_one_based_slots_without_changing_the_protocol() {
        for (slot, label) in [(0_u64, "[1]"), (15_u64, "[16]")] {
            let text = format!(r#"[{{"duration_ms":120,"controls":[{{"source":"controller","code":"a","slot":{slot}}}]}}]"#);
            for lang in 0..5 {
                let help = binding_help(lang, &text, "fallback");
                assert!(help.contains(label));
                assert!(!help.contains("[0]") && !help.contains("[15]"));
            }
            assert_eq!(binding_strokes(&text).unwrap()[0].controls[0].slot.as_u64(), Some(slot));
        }
    }

    #[test]
    fn binding_steps_are_bounded_and_preserve_chord_duration() {
        let first = binding_step("", "append|keyboard|A|-|120").unwrap();
        assert_eq!(first[0].duration_ms, 120);
        let text = r#"[{"duration_ms":120,"controls":[{"source":"keyboard","code":"A","slot":null}]}]"#;
        let joined = binding_step(text, "join|0|controller|a|15").unwrap();
        assert_eq!(joined[0].duration_ms, 120);
        assert_eq!(joined[0].controls.len(), 2);
        assert_eq!(binding_step(text, "duration|1|60000").unwrap()[0].duration_ms, 60000);
        assert!(binding_step(text, "drop-key|0").unwrap().is_empty());
        assert!(binding_step(text, "drop-step|1").unwrap().is_empty());
        for lang in 0..5 {
            let help = binding_help(lang, text, "fallback");
            assert!(help.contains("1. 120 ms") && help.contains('A'));
        }
        assert_eq!(binding_help(0, "invalid", "fallback"), "fallback");
        for command in ["append|keyboard|a|-|1", "append|keyboard|A|0|1",
            "append|controller|a|16|1", "append|controller|a|01|1",
            "append|mouse|left|-|0", "duration|01|2", "duration|1|60001",
            "join|0|keyboard|A|-", "drop-step|2", "drop-key|0|extra", "append|keyboard|A|-|1\n"] {
            assert!(binding_step(text, command).is_none(), "{command}");
        }
        assert!(binding_step(r#"[{"duration_ms":true,"controls":[]}]"#, "drop-step|1").is_none());
        assert!(binding_step(r#"[{"duration_ms":1,"controls":[{"source":"keyboard","code":"A"}]}]"#, "drop-step|1").is_none());
    }

    #[test]
    fn binding_reply_requires_the_same_editor_and_exact_draft_change() {
        let mut old = audit_snapshot(0, &[], false);
        old.section = 1;
        old.editing = true;
        old.binding_profile_name = "Profile".into();
        old.selected_id = "binding".into();
        let field = |id: &str, kind: &str, value: &str| Field {
            id: id.into(), kind: kind.into(), value: value.into(), label: String::new(),
            mandatory: false, readonly: false, type_label: String::new(), help: String::new(),
            error: String::new(), choices: Vec::new(),
        };
        old.fields = vec![field("binding-action", "text", "Jump"), field("strokes", "multiline", "")];
        let mut next = old.clone();
        next.fields[1].value = r#"[{"duration_ms":120,"controls":[{"source":"keyboard","code":"A","slot":null}]}]"#.into();
        let edits = BTreeMap::from([("binding-action".into(), "Jump".into())]);
        assert!(binding_reply_allowed(&old, &next, &edits, "append|keyboard|A|-|120"));
        next.fields[1].value = next.fields[1].value.replace("120", "121");
        assert!(!binding_reply_allowed(&old, &next, &edits, "append|keyboard|A|-|120"));
        next = old.clone();
        next.selected_id = "other".into();
        assert!(!binding_reply_allowed(&old, &next, &edits, "append|keyboard|A|-|120"));
        next = old.clone();
        next.game_id = "b".repeat(32);
        assert!(!binding_reply_allowed(&old, &next, &edits, "append|keyboard|A|-|120"));
        next = old.clone();
        next.reviewing = true;
        assert!(!binding_reply_allowed(&old, &next, &edits, "append|keyboard|A|-|120"));
    }

    #[test]
    fn review_controls_require_the_displayed_language_and_rearm_the_same_token() {
        let mut snapshot = audit_snapshot(0, &[], false);
        snapshot.reviewing = true;
        snapshot.can_confirm = true;
        snapshot.review_id = "ticket".into();
        assert_eq!(review_button_id(&snapshot, Some("en-US"), "en-US", false), "ticket");
        assert_eq!(review_button_id(&snapshot, Some("en-US"), "zh-TW", false), "");
        assert_eq!(review_button_id(&snapshot, Some("en-US"), "en-US", true), "");
        // The host also locks a review after any language change, including a switch back.
        assert_eq!(review_button_id(&snapshot, Some("en-US"), "en-US", false), "ticket");
        assert_eq!(review_button_id(&snapshot, Some("zh-TW"), "zh-TW", false), "ticket");
        assert_eq!(review_button_id(&snapshot, None, "zh-TW", false), "");
        snapshot.can_confirm = false;
        assert_eq!(review_button_id(&snapshot, Some("zh-TW"), "zh-TW", false), "");
    }

    #[test]
    fn language_changes_preserve_drafts_and_never_rearm_review() {
        let mut host = KnowledgeHost::default();
        let mut review = audit_snapshot(0, &[], false);
        review.reviewing = true;
        review.can_confirm = true;
        review.review_id = "ticket".into();
        host.snapshot = Some(review);
        host.rendered_language = Some("en-US");
        host.edits.insert("name".into(), "private draft".into());
        host.language_changed();
        host.language_changed();
        assert!(host.review_language_locked && host.language_edits_held);
        assert!(!host.language_pending && !host.busy());
        assert_eq!(host.edits.get("name").map(String::as_str), Some("private draft"));
        assert_eq!(host.snapshot.as_ref().unwrap().review_id, "ticket");
        assert_eq!(review_button_id(host.snapshot.as_ref().unwrap(), Some("en-US"), "en-US",
            host.review_language_locked), "");
        host.suspended = true;
        host.language_changed();
        assert!(host.suspended && host.review_language_locked);
        assert!(!host.background_allowed(false, false));
    }

    #[test]
    fn catalogue_projection_keeps_values_and_rejects_unknown_keys() {
        use slint::Model;
        let mut s = audit_snapshot(0, &[], false);
        s.section = 2;
        s.view = 0;
        s.rows = serde_json::from_value(json!([{
            "id":"card", "title":"Name", "detail":"", "origin":"Manual", "version":"1",
            "cost":"0", "effect":"Cost · Name", "trigger":"Yes", "profile":"",
            "combination":"", "duration":"", "device":"", "conflict_id":"", "conflict_text":""
        }])).unwrap();
        s.display = Some(serde_json::from_value(json!({
            "fields": {}, "rows": {"card": {"origin":"manual", "detail_key":"record", "value":"0"}},
            "texts": {
                "manual":["Manual","Manual","手動","手動","手动"],
                "cost":["Cost","Cost","費用","費用","费用"],
                "value":["Value","Value","數值","數值","数值"],
                "effect":["Effect","Effect","效果","效果","效果"],
                "trigger":["Trigger condition","Trigger condition","觸發條件","觸發條件","触发条件"]
            }
        })).unwrap());
        assert!(valid_display(&s));
        let projected = display_row(&s.rows[0], &s);
        assert_eq!(projected.title.as_str(), "Name");
        assert_eq!(projected.detail_texts.row_data(2).unwrap().as_str(),
            "費用: 0 · 數值: 0 · 效果: Cost · Name · 觸發條件: Yes");
        s.display.as_mut().unwrap().rows.get_mut("card").unwrap().detail_key = "Name".into();
        assert!(!valid_display(&s));
    }

    #[test]
    fn display_projection_uses_schema_keys_and_preserves_wire_choices() {
        let mut s = audit_snapshot(0, &[], false);
        s.section = 0;
        s.editing = true;
        s.fields = serde_json::from_value(json!([
            {"id":"name","label":"Name","kind":"text","value":"Name","mandatory":true,
             "readonly":false,"type_label":"","help":"","error":"","choices":[]},
            {"id":"custom","label":"Name","kind":"choice","value":"Yes","mandatory":false,
             "readonly":false,"type_label":"","help":"","error":"","choices":["","Yes","No"]}
        ])).unwrap();
        s.display = Some(serde_json::from_value(json!({
            "rows": {},
            "fields": {
                "name":{"label":"name","type_label":"","help":"","choices":[],"selected":""},
                "custom":{"label":"","type_label":"","help":"","choices":["","yes","no"],"selected":"true"}
            },
            "texts":{"name":["Name","Name","名稱","名稱","名称"],
                     "yes":["Yes","Yes","是","是","是"],"no":["No","No","否","否","否"]}
        })).unwrap());
        assert!(valid_display(&s));
        let (labels, _, _) = field_display(&s, &s.fields[0], "Name");
        assert_eq!(labels[4], "名称");
        let (labels, _, choices) = field_display(&s, &s.fields[1], "Yes");
        assert!(labels.is_empty());
        assert_eq!(&choices[0..5], &["", "", "", "", ""]);
        assert_eq!(&choices[5..10], &["Yes", "Yes", "是", "是", "是"]);
        assert_eq!(&choices[10..15], &["No", "No", "否", "否", "否"]);
        assert_eq!(s.fields[1].value, "Yes");
        s.display.as_mut().unwrap().fields.get_mut("custom").unwrap().label = "name".into();
        assert!(!valid_display(&s));
        s.display.as_mut().unwrap().fields.get_mut("custom").unwrap().label.clear();
        s.display.as_mut().unwrap().texts.get_mut("yes").unwrap().pop();
        assert!(!valid_display(&s));
    }


    #[test]
    fn failed_reply_keeps_newer_edits_and_stops_language_work() {
        let mut host = KnowledgeHost::default();
        host.edits.insert("name".into(), "newer draft".into());
        host.language_pending = true;
        host.reply_failed(false);
        assert_eq!(host.take_failure(), Some(false));
        assert!(host.suspended && !host.language_pending);
        assert!(!host.background_allowed(false, false));
        assert_eq!(host.edits.get("name").map(String::as_str), Some("newer draft"));
        host.reply_failed(true);
        assert_eq!(host.take_failure(), Some(true));
        assert!(!host.background_allowed(false, false));
    }

    #[test]
    fn stale_labels_are_marked_without_translating_user_content() {
        assert!(stale_labels(Some("en-US"), "zh-HK"));
        assert!(!stale_labels(Some("zh-HK"), "zh-HK"));
        assert!(!stale_labels(None, "zh-HK"));
        for lang in 0..5 {
            assert!(!draft_language_notice(lang).as_str().is_empty());
        }
        let mut host = KnowledgeHost::default();
        host.edits.insert("name".into(), "Original 用户输入".into());
        host.suspended = true;
        host.rendered_language = Some("en-US");
        host.language_changed();
        assert!(!host.background_allowed(false, false));
        assert_eq!(host.edits.get("name").map(String::as_str), Some("Original 用户输入"));
        assert!(visible_suspended_game(false, None, "", "") == false);
    }

    #[test]
    fn suspended_draft_notice_uses_all_five_languages() {
        let expected = [
            "Draft retained. Copy it before discarding and reopening.",
            "Draft retained. Copy it before discarding and reopening.",
            "草稿已保留。捨棄並重新開啟前請先複製。",
            "草稿已保留。捨棄並重新開啟前請先複製。",
            "草稿已保留。放弃并重新打开前请先复制。",
        ];
        for (lang, message) in expected.iter().enumerate() {
            assert_eq!(super::super::text(lang as i32, "draft").as_str(), *message);
        }
    }

    #[test]
    fn suspended_language_notice_is_bound_to_the_visible_game() {
        let snapshot = audit_snapshot(0, &[], false);
        let game = snapshot.game_id.as_str();
        assert!(visible_suspended_game(true, Some(&snapshot), game, game));
        assert!(!visible_suspended_game(false, Some(&snapshot), game, game));
        assert!(!visible_suspended_game(true, None, game, game));
        assert!(!visible_suspended_game(true, Some(&snapshot), &"b".repeat(32), game));
        assert!(!visible_suspended_game(true, Some(&snapshot), game, &"b".repeat(32)));
        assert!(!visible_suspended_game(true, Some(&snapshot), "", ""));
    }

    #[test]
    fn audit_is_read_only_and_requires_ordered_canonical_sequences() {
        let good = audit_snapshot(0, &[24, 23, 20], false);
        assert!(valid(&good));
        assert!(valid(&audit_snapshot(0, &[], false)));
        assert!(!valid(&audit_snapshot(0, &[2, 2], false)));
        assert!(!valid(&audit_snapshot(0, &[2, 3], false)));
        assert!(!valid(&audit_snapshot(1, &[], false)));
        assert!(!valid(&audit_snapshot(0, &[2], true)));
        let mut bad = good.clone();
        bad.steps[0].id = "024".into();
        assert!(!valid(&bad));
        bad = good.clone();
        bad.steps[0].version = "24".into();
        assert!(!valid(&bad));
        bad = good.clone();
        bad.selected_step = "24".into();
        assert!(!valid(&bad));
        bad = good.clone();
        bad.can_confirm = true;
        assert!(!valid(&bad));
        bad = good.clone();
        bad.game_id.clear();
        assert!(!valid(&bad));
        bad = good;
        bad.view = 1;
        assert!(!valid(&bad));
    }

    #[test]
    fn audit_refresh_preserves_only_the_same_page_or_resets_to_latest() {
        let old = audit_snapshot(1, &[20, 19], false);
        let mut translated = old.clone();
        translated.steps[0].detail = "Translated detail".into();
        assert!(change_reply_allowed(Some(&old), "refresh", "", &translated));
        assert!(change_reply_allowed(Some(&old), "refresh", "", &audit_snapshot(0, &[], false)));
        assert!(change_reply_allowed(Some(&old), "refresh", "", &audit_snapshot(0, &[42], false)));
        assert!(!change_reply_allowed(Some(&old), "refresh", "", &audit_snapshot(1, &[19, 18], false)));
        assert!(!change_reply_allowed(Some(&old), "refresh", "", &audit_snapshot(2, &[20, 19], false)));
        let mut other = translated.clone();
        other.game_id = "b".repeat(32);
        other.games[0].id = other.game_id.clone();
        assert!(!change_reply_allowed(Some(&old), "refresh", "", &other));
        let ids: Vec<u64> = (1..=20).rev().collect();
        let full = audit_snapshot(1, &ids, true);
        let mut different_more = full.clone();
        different_more.more = false;
        assert!(valid(&full) && valid(&different_more));
        assert!(!change_reply_allowed(Some(&full), "refresh", "", &different_more));
        let mut reordered = translated.clone();
        reordered.steps.swap(0, 1);
        assert!(!change_reply_allowed(Some(&old), "refresh", "", &reordered));
        let mut outside = old.clone();
        outside.section = 4;
        assert!(!change_reply_allowed(Some(&outside), "section", "5", &old));
        assert!(change_reply_allowed(Some(&outside), "section", "5", &audit_snapshot(0, &[21], false)));
    }

    #[test]
    fn audit_navigation_never_restores_and_checks_page_order() {
        let ids: Vec<u64> = (21..=40).rev().collect();
        let latest = audit_snapshot(0, &ids, true);
        let earlier = audit_snapshot(1, &[20, 19], false);
        assert!(valid(&latest) && valid(&earlier));
        assert!(change_request(&latest, "page", "1"));
        assert!(!change_request(&latest, "page", "2"));
        assert!(!change_request(&latest, "page", "01"));
        assert!(!change_request(&earlier, "page", "2"));
        assert!(!change_request(&latest, "select-step", "40"));
        assert!(!change_request(&latest, "review-restore", "40"));
        assert!(!change_request(&latest, "confirm", "40"));
        assert!(change_reply_allowed(Some(&latest), "page", "1", &earlier));
        assert!(change_reply_allowed(Some(&earlier), "page", "0", &latest));
        let overlap = audit_snapshot(1, &[21, 20], false);
        assert!(!change_reply_allowed(Some(&latest), "page", "1", &overlap));
        let new_ids: Vec<u64> = (22..=41).rev().collect();
        let refreshed = audit_snapshot(0, &new_ids, true);
        assert!(change_reply_allowed(Some(&latest), "page", "1", &refreshed));
        assert!(!change_reply_allowed(Some(&latest), "page", "1", &latest));
        assert!(!change_reply_allowed(Some(&latest), "review-restore", "40", &earlier));
        let mut editing = latest.clone();
        editing.section = 4;
        editing.editing = true;
        assert!(!change_request(&editing, "section", "5"));
        editing.editing = false;
        editing.dirty = true;
        assert!(!change_request(&editing, "section", "5"));
        editing.dirty = false;
        assert!(change_request(&editing, "section", "5"));
        assert!(change_reply_allowed(Some(&editing), "section", "5", &latest));
        editing.section = 4;
        assert!(change_reply_allowed(Some(&latest), "section", "4", &editing));
    }
    fn restore_snapshot(name: &str, path: &str) -> Snapshot {
        let mut s = audit_snapshot(0, &[], false);
        s.section = 0;
        s.game_id.clear();
        s.editing = true;
        let field = |id: &str, value: &str| Field {
            id: id.into(), label: id.into(), kind: "text".into(), value: value.into(),
            mandatory: true, readonly: false, type_label: String::new(), help: String::new(),
            error: String::new(), choices: Vec::new(),
        };
        s.fields = vec![field("game-name", name), field("restore-path", path)];
        s.dirty = !name.is_empty() || !path.is_empty();
        s.can_save = !name.is_empty() && !path.is_empty();
        s
    }

    #[test]
    fn restore_game_can_start_without_a_selected_game_and_never_uses_audit_rows() {
        let mut empty = audit_snapshot(0, &[], false);
        empty.section = 0;
        empty.games.clear();
        empty.game_id.clear();
        let mut editor = restore_snapshot("", "");
        editor.games.clear();
        editor.game_id.clear();
        assert!(restore_request(&empty, "restore-game", "", false));
        assert!(!restore_request(&empty, "restore-game", "42", false));
        assert!(!restore_request(&empty, "restore-game", "", true));
        assert!(restore_reply_allowed(Some(&empty), "restore-game", &editor));
        assert!(!restore_reply_allowed(None, "restore-game", &editor));
        let mut changes = audit_snapshot(0, &[42], false);
        assert!(change_request(&changes, "restore-game", ""));
        assert!(!change_request(&changes, "restore-game", "42"));
        changes.dirty = true;
        assert!(!change_request(&changes, "restore-game", ""));
        editor.game_id = "b".repeat(32);
        assert!(!restore_reply_allowed(Some(&empty), "restore-game", &editor));
    }

    #[test]
    fn game_start_rejects_drafts_reviews_and_inconsistent_identity() {
        let clean = audit_snapshot(0, &[42], false);
        let editor = restore_snapshot("", "");
        for action in ["new-game", "restore-game"] {
            assert!(change_request(&clean, action, ""));
            assert!(restore_request(&clean, action, "", false));
            assert!(!restore_request(&clean, action, "", true));
            assert!(!change_request(&clean, action, "42"));
            for flag in 0..5 {
                let mut blocked = clean.clone();
                match flag {
                    0 => blocked.editing = true,
                    1 => blocked.dirty = true,
                    2 => blocked.reviewing = true,
                    3 => blocked.busy = true,
                    _ => blocked.can_confirm = true,
                }
                assert!(!change_request(&blocked, action, ""));
                assert!(!restore_request(&blocked, action, "", false));
                assert!(!game_start_reply(&blocked, action, &editor));
            }
            let mut missing = clean.clone();
            missing.game_id.clear();
            assert!(!change_request(&missing, action, ""));
            missing.game_id = "b".repeat(32);
            assert!(!change_request(&missing, action, ""));
            assert!(!restore_request(&missing, action, "", false));
            assert!(!game_start_reply(&missing, action, &editor));
        }
    }

    #[test]
    fn restore_confirmation_binds_preview_and_preserves_existing_games() {
        let name = "New game";
        let path = "/local/knowledge.json";
        let mut preview = restore_snapshot(name, path);
        preview.reviewing = true;
        preview.can_confirm = true;
        preview.review_id = "c".repeat(32);
        let new_id = "d".repeat(32);
        preview.review_lines = vec![
            "Create a separate game. Workspace changes, training, permissions and video are not copied.".into(),
            format!("Original game ID · {}", "a".repeat(32)), format!("Backup source · {path}"),
            format!("Game name · {name}"), format!("New game ID · {new_id}"),
            format!("Backup SHA-256 · {}", "b".repeat(64)),
            "Manual knowledge only. Training, video and permissions are excluded.".into(),
            "Manual records · 2".into(), "Manual fields · 0".into(), "Catalogue records · 1".into(),
            "Catalogue fields · 0".into(), "Binding profiles · 1".into(), "Bindings · 0".into(),
            "Record history steps · 3".into()];
        assert!(restore_request(&preview, "confirm", &preview.review_id, false));
        assert!(!restore_request(&preview, "confirm", "wrong", false));
        assert!(!restore_request(&preview, "confirm", &preview.review_id, true));
        assert!(!restore_request(&preview, "restore-game", "", false));
        let mut next = preview.clone();
        next.section = 0;
        next.game_id = new_id.clone();
        next.games.push(Game { id: new_id.clone(), title: name.into() });
        next.editing = false;
        next.dirty = false;
        next.can_save = false;
        next.reviewing = false;
        next.can_confirm = false;
        next.review_id.clear();
        next.review_lines.clear();
        next.fields.clear();
        assert!(restore_reply_allowed(Some(&preview), "confirm", &next));
        let mut bad = next.clone();
        bad.games[0].title = "Changed".into();
        assert!(!restore_reply_allowed(Some(&preview), "confirm", &bad));
        bad = next.clone();
        bad.game_id = preview.game_id.clone();
        assert!(!restore_reply_allowed(Some(&preview), "confirm", &bad));
        bad = next.clone();
        bad.game_id = "e".repeat(32);
        bad.games[1].id = bad.game_id.clone();
        assert!(!restore_reply_allowed(Some(&preview), "confirm", &bad));
        let mut stale = preview.clone();
        stale.review_lines.retain(|line| !line.contains(path));
        assert!(!restore_request(&stale, "confirm", &stale.review_id, false));
        let mut cancelled = preview.clone();
        cancelled.reviewing = false;
        cancelled.can_confirm = false;
        cancelled.review_id.clear();
        cancelled.review_lines.clear();
        assert!(restore_reply_allowed(Some(&preview), "cancel-review", &cancelled));
        assert!(!restore_reply_allowed(Some(&preview), "cancel-review", &next));
        assert!(!restore_request(&cancelled, "section", "5", false));
        assert!(restore_request(&cancelled, "discard", "", false));
        assert!(!restore_request(&cancelled, "save", "", true));
    }

    #[test]
    fn game_start_clears_only_the_selection_and_keeps_the_registry() {
        let mut selected = audit_snapshot(0, &[], false);
        selected.section = 0;
        let mut changes = selected.clone();
        changes.section = 5;
        let restore = restore_snapshot("", "");
        let mut new_game = restore.clone();
        new_game.fields.pop();
        for (action, editor) in [("new-game", &new_game), ("restore-game", &restore)] {
            assert!(restore_request(&selected, action, "", false));
            assert!(change_reply_allowed(Some(&changes), action, "", editor));
            assert!(restore_reply_allowed(Some(&selected), action, editor));
            assert!(!restore_reply_allowed(None, action, editor));
            let mut bad = editor.clone();
            bad.game_id = selected.game_id.clone();
            assert!(!restore_reply_allowed(Some(&selected), action, &bad));
            bad.game_id = "b".repeat(32);
            assert!(!change_reply_allowed(Some(&changes), action, "", &bad));
            bad = editor.clone();
            bad.games[0].title = "Replaced".into();
            assert!(!restore_reply_allowed(Some(&selected), action, &bad));
            bad = editor.clone();
            bad.games[0].id = "b".repeat(32);
            assert!(!change_reply_allowed(Some(&changes), action, "", &bad));
        }
        selected.game_id = "b".repeat(32);
        assert!(!restore_reply_allowed(Some(&selected), "restore-game", &restore));
        assert!(!restore_reply_allowed(Some(&selected), "new-game", &new_game));
    }

    #[test]
    fn restore_preview_uses_exact_ordered_localized_fields() {
        let mut s = restore_snapshot("New game", "/local/knowledge.json");
        s.reviewing = true;
        s.can_confirm = true;
        s.review_id = "c".repeat(32);
        let source = "a".repeat(32);
        let target = "d".repeat(32);
        s.review_lines = vec![
            "Create a separate game. Workspace changes, training, permissions and video are not copied.".into(),
            format!("Original game ID · {source}"), "Backup source · /local/knowledge.json".into(),
            "Game name · New game".into(), format!("New game ID · {target}"),
            format!("Backup SHA-256 · {}", "b".repeat(64)),
            "Manual knowledge only. Training, video and permissions are excluded.".into(),
            "Manual records · 2".into(), "Manual fields · 0".into(), "Catalogue records · 1".into(),
            "Catalogue fields · 0".into(), "Binding profiles · 1".into(), "Bindings · 0".into(),
            "Record history steps · 3".into(),
        ];
        assert_eq!(restore_preview_id(&s), Some(target.as_str()));
        for wrong in [format!("New game ID · {source}"), format!("New game ID · {target}0"),
            format!("New game ID · /local/{target}"), format!("Original game ID · {target}")] {
            let mut bad = s.clone();
            bad.review_lines[4] = wrong;
            assert!(restore_preview_id(&bad).is_none());
        }
        let mut bad = s.clone();
        bad.review_lines[6] = "All data is copied.".into();
        assert!(restore_preview_id(&bad).is_none());
        bad = s.clone();
        bad.review_lines[7] = "Manual records · 02".into();
        assert!(restore_preview_id(&bad).is_none());
        bad = s.clone();
        bad.review_lines.swap(7, 8);
        assert!(restore_preview_id(&bad).is_none());
        bad = s.clone();
        bad.review_lines.push("Unexpected".into());
        assert!(restore_preview_id(&bad).is_none());
        let mut bad = s.clone();
        bad.review_lines.swap(1, 4);
        assert!(restore_preview_id(&bad).is_none());
        bad = s.clone();
        bad.review_lines[2] = format!("Backup source · /local/{target}.json");
        assert!(restore_preview_id(&bad).is_none());
        bad = s.clone();
        bad.review_lines[3] = "Game name · Other".into();
        assert!(restore_preview_id(&bad).is_none());
        bad = s;
        bad.review_lines[4] = format!("New game ID · {}", "a".repeat(32));
        assert!(restore_preview_id(&bad).is_none());
    }

    #[test]
    fn ids_preserve_portable_record_names_without_widening_game_ids() {
        assert!(item_id("card.v1-2"));
        assert!(!game_id("card.v1-2"));
        assert!(!item_id("../card"));
        assert!(game_id(&"a".repeat(32)));
        assert!(!game_id(&"A".repeat(32)));
    }

    #[test]
    fn edits_keep_stable_field_ids_and_reject_invalid_values() {
        assert!(valid_edit("game-name", "Draft"));
        assert!(valid_edit("custom.field", "0"));
        assert!(!valid_edit("../name", "text"));
        assert!(!valid_edit("name", "a\0b"));
        assert!(!valid_edit("name", &"x".repeat(65537)));
    }
}
