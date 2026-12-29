//! Local game knowledge presentation and request coordination.
//! OpenAI-Codex_StudioRust56
//! OpenAI-Codex_SourceCode03

use crate::{worker::Worker, Desk, DeskWindow, KnowledgeField, KnowledgeGame, KnowledgeRow, Studio};
use serde::Deserialize;
use serde_json::{json, Value};
use slint::ComponentHandle;
use std::collections::BTreeMap;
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
}

fn game_id(s: &str) -> bool {
    s.len() == 32 && s.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn item_id(s: &str) -> bool {
    !s.is_empty() && s.len() <= 64 && s.as_bytes()[0].is_ascii_alphanumeric()
        && s.bytes().all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'.' | b'-'))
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
fn change_request(s: &Snapshot, action: &str, value: &str) -> bool {
    if action == "section" && value == "5" {
        return !s.game_id.is_empty() && !s.editing && !s.dirty && !s.reviewing
            && s.games.iter().any(|g| g.id == s.game_id);
    }
    if s.section != 5 { return false; }
    match action {
        "refresh" | "new-game" => value.is_empty(),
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
        "new-game" => next.section == 0 && next.game_id == old.game_id,
        "section" | "refresh" => next.section == 5 && next.game_id == old.game_id && next.page == 0,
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

fn valid(s: &Snapshot) -> bool {
    (s.game_id.is_empty() || game_id(&s.game_id))
        && (0..=5).contains(&s.section) && (0..=2).contains(&s.view)
        && (0..=2).contains(&s.filter) && s.page >= 0 && !s.busy
        && s.games.len() <= 256 && s.games.iter().all(|g| game_id(&g.id))
        && s.rows.len() <= 100 && s.steps.len() <= 100 && s.fields.len() <= 100
        && s.rows.iter().all(|r| item_id(&r.id))
        && s.fields.iter().all(|f| item_id(&f.id) && f.choices.len() <= 16
            && matches!(f.kind.as_str(), "text" | "number" | "multiline" | "choice"))
        && (s.section != 5 || valid_changes(s))
        && (!s.reviewing || (!s.review_id.is_empty() && s.review_id.len() <= 128))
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

fn row(r: &Row) -> KnowledgeRow {
    KnowledgeRow {
        id: r.id.as_str().into(), title: r.title.as_str().into(),
        detail: r.detail.as_str().into(), origin: r.origin.as_str().into(),
        version: r.version.as_str().into(), cost: r.cost.as_str().into(),
        effect: r.effect.as_str().into(), trigger: r.trigger.as_str().into(),
        profile: r.profile.as_str().into(), combination: r.combination.as_str().into(),
        duration: r.duration.as_str().into(), device: r.device.as_str().into(),
        conflict_id: r.conflict_id.as_str().into(), conflict_text: r.conflict_text.as_str().into(),
    }
}

struct Request {
    id: u64,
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
    failure: Option<bool>,
}

impl KnowledgeHost {
    pub(super) fn busy(&self) -> bool { self.pending.is_some() || self.language_pending }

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

    pub(super) fn language_changed(&mut self) {
        if self.snapshot.is_some() && !self.suspended { self.language_pending = true; }
    }

    fn publish(&self, ui: &DeskWindow) {
        let st = ui.global::<Studio>();
        let Some(s) = self.snapshot.as_ref() else {
            st.set_k_games(model(Vec::<KnowledgeGame>::new()));
            st.set_k_game_id("".into());
            st.set_k_rows(model(Vec::<KnowledgeRow>::new()));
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
        st.set_k_rows(model(s.rows.iter().map(row).collect()));
        st.set_k_selected_id(s.selected_id.as_str().into());
        st.set_k_fields(model(s.fields.iter().map(|f| KnowledgeField {
            id: f.id.as_str().into(), label: f.label.as_str().into(), kind: f.kind.as_str().into(),
            value: self.edits.get(&f.id).unwrap_or(&f.value).as_str().into(),
            mandatory: f.mandatory, readonly: f.readonly, type_label: f.type_label.as_str().into(),
            help: f.help.as_str().into(), error: f.error.as_str().into(), choices: strings(&f.choices),
        }).collect()));
        st.set_k_query(s.query.as_str().into());
        st.set_k_filter(s.filter);
        st.set_k_page(s.page);
        st.set_k_more(s.more);
        st.set_k_editing(s.editing);
        st.set_k_dirty(self.dirty());
        let locked = self.pending.is_some() || self.suspended || !self.edits.is_empty();
        st.set_k_can_save(s.can_save && !locked);
        st.set_k_can_delete(s.can_delete && !locked);
        st.set_k_busy(self.pending.is_some());
        st.set_k_transfer_path(s.transfer_path.as_str().into());
        st.set_k_steps(model(s.steps.iter().map(row).collect()));
        st.set_k_selected_step(s.selected_step.as_str().into());
        st.set_k_reviewing(s.reviewing && !self.suspended);
        st.set_k_review_id(if self.suspended { "".into() } else { s.review_id.as_str().into() });
        st.set_k_review_title(s.review_title.as_str().into());
        st.set_k_review_lines(strings(&s.review_lines));
        st.set_k_can_confirm(s.can_confirm && !locked);
        st.set_k_notice(if self.suspended {
            super::text(ui.global::<Desk>().get_lang(), "draft")
        } else { s.notice.as_str().into() });
    }

    fn submit(&mut self, ui: &DeskWindow, worker: &mut Worker, action: &str, value: &str) -> bool {
        if self.pending.is_some() || worker.busy() { return false; }
        let st = ui.global::<Studio>();
        let params = json!({
            "action": action, "value": value, "edits": self.edits,
            "query": st.get_k_query().as_str(), "filter": st.get_k_filter(),
            "language": language(ui),
        });
        match worker.submit("workspace_knowledge", params) {
            Ok(id) => {
                self.pending = Some(Request {
                    id, action: action.into(), value: value.into(), edits: self.edits.clone(),
                });
                self.language_pending = false;
                self.publish(ui);
                true
            }
            Err(_) => { super::notice(ui, "failed"); false }
        }
    }

    pub(super) fn activate(&mut self, ui: &DeskWindow, worker: &mut Worker, game: &str) {
        if self.suspended && self.game_id() == game {
            self.publish(ui);
        } else if self.suspended {
            super::notice(ui, "draft");
        } else {
            let action = if game.is_empty() { "refresh" } else { "game" };
            let _ = self.submit(ui, worker, action, game);
        }
    }

    pub(super) fn handle(&mut self, ui: &DeskWindow, worker: &mut Worker, op: &str, value: &str) -> bool {
        if let Some(id) = op.strip_prefix("field-") {
            let valid_field = self.snapshot.as_ref().is_some_and(|s| s.editing
                && s.fields.iter().any(|f| f.id == id && !f.readonly));
            if !self.suspended && valid_field && valid_edit(id, value) {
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
        if !matches!(action, "refresh" | "game" | "new-game" | "section" | "search" | "filter"
            | "page" | "select" | "new" | "save" | "discard" | "review-delete" | "locate"
            | "preview-import" | "review-export" | "select-step" | "review-restore" | "confirm"
            | "cancel-review" | "fields" | "new-field" | "review-delete-field" | "profiles"
            | "new-profile" | "copy-profile" | "edit-profile" | "use-profile" | "preview-restore-file") {
            super::notice(ui, "failed");
            return true;
        }
        if self.suspended && action == "discard" && value.is_empty() && !worker.busy() {
            // The backend may still hold a draft in this session. Discard it
            // explicitly before accepting any new actions.
            self.edits.clear();
            self.suspended = false;
            if !self.submit(ui, worker, "discard", "") {
                self.suspended = true;
                self.publish(ui);
            }
            return true;
        }
        if self.suspended || self.pending.is_some() || worker.busy() {
            super::notice(ui, if self.suspended { "draft" } else { "busy" });
            return true;
        }
        let in_changes = self.snapshot.as_ref().is_some_and(|s| s.section == 5);
        if in_changes || (action == "section" && value == "5") {
            if self.dirty() || !self.snapshot.as_ref().is_some_and(|s| change_request(s, action, value)) {
                super::notice(ui, "failed");
                return true;
            }
        }
        let _ = self.submit(ui, worker, action, value);
        true
    }

    pub(super) fn tick(&mut self, ui: &DeskWindow, worker: &mut Worker, draining: bool) {
        if let Some(request) = self.pending.as_ref() {
            let id = request.id;
            let Some(reply) = worker.poll() else { return };
            let request = self.pending.take().expect("pending knowledge request");
            let decoded = if reply.id == id && reply.frame_rgb.is_none() {
                reply.result.ok().and_then(|v| serde_json::from_value::<Snapshot>(v).ok()).filter(valid)
            } else { None };
            let decoded = decoded.filter(|next| {
                if !change_reply_allowed(self.snapshot.as_ref(), &request.action, &request.value, next) { return false; }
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
                self.failure = Some(write);
                self.suspended = self.dirty() || write;
                self.language_pending = false;
                super::notice(ui, if write { "write-unknown" } else { "failed" });
                self.publish(ui);
                return;
            };
            // An edit arriving during a submitted confirmation cannot be attached
            // to the newly selected editor. Keep it for explicit review.
            let changed_after = self.edits.iter().any(|(k, v)| request.edits.get(k) != Some(v));
            if changed_after && request.action != "edit" {
                self.suspended = true;
                self.language_pending = false;
                super::notice(ui, "draft");
                self.publish(ui);
                return;
            }
            for (key, value) in request.edits {
                if self.edits.get(&key) == Some(&value) { self.edits.remove(&key); }
            }
            self.snapshot = Some(next);
            self.publish(ui);
        }
        if !draining && self.pending.is_none() && !worker.busy() && !self.suspended {
            if !self.edits.is_empty() {
                let _ = self.submit(ui, worker, "edit", "");
            } else if self.language_pending {
                let _ = self.submit(ui, worker, "refresh", "");
            }
        }
    }

    pub(super) fn discard_local(&mut self, ui: &DeskWindow) {
        self.snapshot = None;
        self.pending = None;
        self.edits.clear();
        self.suspended = false;
        self.language_pending = false;
        self.publish(ui);
    }

    // A revoked session cannot safely submit its old draft. Keep the local
    // text available for copying until the user explicitly discards it.
    pub(super) fn suspend(&mut self, ui: &DeskWindow) {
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
