//! Bounded, display-only Step metadata. No workspace paths are opened here.
//! OpenAI-Codex_StepDisplay
//! OpenAI-Codex_DraftLedgerAK

use serde::Deserialize;
use serde_json::Value;
use std::collections::{BTreeSet, VecDeque};

// OpenAI-Codex_DraftLedgerAK: Retain byte counts only, never text or paths.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct DraftDelta {
    page_start: usize,
    page_end: usize,
    offset: usize,
    removed: usize,
    inserted: usize,
}

impl DraftDelta {
    pub(super) fn between(range: std::ops::Range<usize>, before: &str, after: &str) -> Option<Self> {
        if before == after || range.end.checked_sub(range.start) != Some(before.len()) { return None; }
        let old = before.as_bytes();
        let new = after.as_bytes();
        let prefix = old.iter().zip(new).take_while(|(a, b)| a == b).count();
        let suffix = old[prefix..].iter().rev().zip(new[prefix..].iter().rev())
            .take_while(|(a, b)| a == b).count();
        Some(Self {
            page_start: range.start, page_end: range.end, offset: range.start + prefix,
            removed: old.len() - prefix - suffix, inserted: new.len() - prefix - suffix,
        })
    }
}

#[derive(Default)]
pub(super) struct DraftLedger {
    total: u64,
    recent: VecDeque<(u64, DraftDelta)>,
}

impl DraftLedger {
    pub(super) fn can_record(&self) -> bool { self.total < u64::MAX }

    pub(super) fn record(&mut self, delta: DraftDelta) {
        let Some(number) = self.total.checked_add(1) else { return };
        self.total = number;
        self.recent.push_front((number, delta));
        self.recent.truncate(12);
    }

    pub(super) fn clear(&mut self) {
        self.total = 0;
        self.recent.clear();
    }

    pub(super) fn labels(&self, lang: i32) -> Vec<String> {
        let draft = super::tr(lang, "Draft · memory only", "Draft · memory only",
            "草稿 · 僅存記憶體", "草稿 · 僅存記憶體", "草稿 · 仅存内存");
        let page = super::tr(lang, "page bytes (0-based)", "page bytes (0-based)",
            "頁面位元組範圍（從 0 起算）", "頁面位元組範圍（從 0 起算）", "页面字节范围（从 0 起算）");
        let offset = super::tr(lang, "byte offset (0-based)", "byte offset (0-based)",
            "位元組位置（從 0 起算）", "位元組位置（從 0 起算）", "字节位置（从 0 起算）");
        self.recent.iter().map(|(number, d)| format!(
            "#{number} / {} · {draft} · {page} [{}, {}) · {offset} {} · -{} / +{} B",
            self.total, d.page_start, d.page_end, d.offset, d.removed, d.inserted
        )).collect()
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Change {
    number: u64,
    kind: String,
    before: (bool, u64, Option<u64>, Option<u64>),
    after: (bool, u64, Option<u64>, Option<u64>),
    fields: Vec<(String, Value, Value)>,
    limited: bool,
}

fn step_number(raw: &str) -> Option<u64> {
    let (number, rest) = raw.split_once(": ")?;
    if number.starts_with('0') || !number.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    let number = number.parse::<u64>().ok().filter(|n| *n > 0)?;
    let (action, rest) = rest.split_once(" | ")?;
    let (target, scope) = rest.rsplit_once(" | ")?;
    if super::step_action(0, action).is_none() || target.is_empty()
        || target.chars().count() > 160 || target.chars().any(char::is_control)
        || !matches!(scope, "draft" | "saved")
    {
        return None;
    }
    Some(number)
}

// Match the existing sanitized field vocabulary. Arbitrary names can contain
// private content even when they satisfy the ASCII path grammar.
fn field_path(path: &str, kind: &str, value: &Value) -> bool {
    if !path.is_ascii() || path.len() > 64 || !path.starts_with('$')
        || !matches!(kind, "json_text" | "jsonl_text" | "sqlite_row")
    {
        return false;
    }
    const NUMERIC: &[&str] = &[
        "action", "action_id", "confidence", "count", "dx", "dy", "episode", "frame",
        "frame_id", "id", "index", "left", "level", "line", "right", "sample_id",
        "score", "step", "time", "timestamp", "version", "x", "y",
    ];
    const BOOLEAN: &[&str] = &["active", "success", "valid"];
    const OTHER: &[&str] = &[
        "ai_mode", "algorithm", "buttons", "input", "kind", "label", "mode", "name",
        "observation", "position", "prediction", "result", "sample", "samples",
        "source", "state", "target", "type", "value",
    ];
    let bytes = path.as_bytes();
    let mut pos = 1;
    let mut segments = 0;
    let mut names = Vec::new();
    while pos < bytes.len() {
        segments += 1;
        if segments > 12 { return false; }
        match bytes[pos] {
            b'.' => {
                pos += 1;
                let start = pos;
                if pos == bytes.len() || !(bytes[pos].is_ascii_alphabetic() || bytes[pos] == b'_') {
                    return false;
                }
                pos += 1;
                while pos < bytes.len() && (bytes[pos].is_ascii_alphanumeric() || bytes[pos] == b'_') {
                    pos += 1;
                }
                names.push(path[start..pos].to_ascii_lowercase());
            }
            b'[' => {
                pos += 1;
                let start = pos;
                while pos < bytes.len() && bytes[pos].is_ascii_digit() { pos += 1; }
                if start == pos || pos == bytes.len() || bytes[pos] != b']' { return false; }
                pos += 1;
            }
            _ => return false,
        }
    }
    if segments == 0 { return false; }
    for (index, name) in names.iter().enumerate() {
        let name = name.as_str();
        if !(NUMERIC.contains(&name) || BOOLEAN.contains(&name) || OTHER.contains(&name)
            || (kind == "sqlite_row" && index == 0 && name == "payload"))
        {
            return false;
        }
    }
    if kind == "sqlite_row" {
        match names.first().map(String::as_str) {
            Some("id") if names.len() == 1 && path == "$.id" => {
                if !value.is_number() { return false; }
            }
            Some("payload") => {}
            _ => return false,
        }
    }
    let last = names.last().map(String::as_str);
    if value.is_number() && last.is_some_and(|name| !NUMERIC.contains(&name)) { return false; }
    if value.is_boolean() && last.is_some_and(|name| !BOOLEAN.contains(&name)) { return false; }
    value.is_null() || value.is_boolean()
        || value.as_f64().is_some_and(|n| n.is_finite() && n.abs() <= 1e12)
}

fn scalar_equal(left: &Value, right: &Value) -> bool {
    match (left.as_f64(), right.as_f64()) {
        (Some(a), Some(b)) => a == b,
        _ => left == right,
    }
}

fn valid_metrics(metrics: &(bool, u64, Option<u64>, Option<u64>)) -> bool {
    metrics.1 <= 1_000_000
        && metrics.2.is_none_or(|n| n <= i64::MAX as u64)
        && metrics.3.is_none_or(|n| n <= i64::MAX as u64)
}

fn valid_change(change: &Change) -> bool {
    if change.number == 0
        || !matches!(change.kind.as_str(), "json_text" | "jsonl_text" | "sqlite_row" | "file" | "paths")
        || !valid_metrics(&change.before) || !valid_metrics(&change.after)
        || change.fields.len() > 3
    {
        return false;
    }
    let mut seen = BTreeSet::new();
    change.fields.iter().all(|(path, before, after)| {
        seen.insert(path.as_str()) && field_path(path, &change.kind, before)
            && field_path(path, &change.kind, after) && !scalar_equal(before, after)
    })
}

fn changes(steps: &[String], raw: Option<&Value>) -> Option<Vec<Change>> {
    let array = raw?.as_array()?;
    if array.len() != steps.len() || array.len() > 500 { return None; }
    let parsed: Vec<Change> = serde_json::from_value(Value::Array(array.clone())).ok()?;
    let mut previous = 0;
    for (step, change) in steps.iter().zip(&parsed) {
        if step_number(step) != Some(change.number) || change.number <= previous || !valid_change(change) {
            return None;
        }
        previous = change.number;
    }
    Some(parsed)
}

fn metrics_text(lang: i32, metrics: &(bool, u64, Option<u64>, Option<u64>)) -> String {
    let present = if metrics.0 {
        super::tr(lang, "Present", "Present", "存在", "存在", "存在")
    } else {
        super::tr(lang, "Absent", "Absent", "不存在", "不存在", "不存在")
    };
    let items = super::tr(lang, "items", "items", "項", "項", "项");
    let lines = super::tr(lang, "lines", "lines", "行", "行", "行");
    let size = metrics.2.map_or_else(|| "—".to_owned(), |n| format!("{n} B"));
    let count = metrics.3.map_or_else(|| "—".to_owned(), |n| n.to_string());
    format!("{present} · {} {items} · {size} · {count} {lines}", metrics.1)
}

fn render(lang: i32, step: &str, change: &Change) -> String {
    let mut text = super::step_text(lang, step);
    text.push('\n');
    text.push_str(&metrics_text(lang, &change.before));
    text.push_str(" → ");
    text.push_str(&metrics_text(lang, &change.after));
    let mut fields: Vec<_> = change.fields.iter().collect();
    fields.sort_by(|a, b| a.0.cmp(&b.0));
    for (path, before, after) in fields {
        text.push_str(&format!("\n{path}: {before} → {after}"));
    }
    if change.limited {
        text.push('\n');
        text.push_str(&super::tr(lang, "Details limited", "Details limited",
            "詳情有限", "詳情有限", "详情有限"));
    }
    text
}

// A mismatched or older snapshot displays only the original step labels.
// Never associate a detail with a different step or expose unvalidated values.
pub(super) fn labels(lang: i32, steps: &[String], raw: Option<&Value>) -> Vec<String> {
    match changes(steps, raw) {
        Some(changes) => steps.iter().zip(changes.iter()).rev()
            .map(|(step, change)| render(lang, step, change)).collect(),
        None => steps.iter().rev().map(|step| super::step_text(lang, step)).collect(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn fixture() -> Value {
        json!({
            "number": 7, "kind": "json_text",
            "before": [true, 1, 8, 1], "after": [true, 1, 9, 1],
            "fields": [["$.score", 1, 2]], "limited": false
        })
    }

    #[test]
    fn draft_ledger_keeps_only_numeric_deltas_and_bounded_history() {
        let delta = DraftDelta::between(10..13, "abc", "axc").unwrap();
        assert_eq!((delta.offset, delta.removed, delta.inserted), (11, 1, 1));
        assert!(DraftDelta::between(10..13, "abc", "abc").is_none());
        assert!(DraftDelta::between(10..12, "abc", "axc").is_none());
        let utf8 = DraftDelta::between(0..4, "😀", "😁").unwrap();
        assert_eq!((utf8.offset, utf8.removed, utf8.inserted), (3, 1, 1));
        let mut ledger = DraftLedger::default();
        for _ in 0..15 { ledger.record(delta); }
        assert_eq!(ledger.total, 15);
        assert_eq!(ledger.recent.len(), 12);
        for lang in 0..5 {
            let labels = ledger.labels(lang);
            assert!(labels[0].starts_with("#15 / 15"));
            assert!(labels[11].starts_with("#4 / 15"));
            assert!(labels[0].contains("[10, 13)") && labels[0].contains("-1 / +1 B"));
            assert!(!labels[0].contains("abc") && !labels[0].contains("axc"));
        }
        ledger.clear();
        assert!(ledger.labels(0).is_empty() && ledger.total == 0);
        ledger.record(utf8);
        assert!(ledger.labels(0)[0].starts_with("#1 / 1"));
    }

    #[test]
    fn details_are_bound_to_exact_numbers_and_newest_first() {
        let steps = vec!["7: save_text | data.json | saved".into(),
            "11: edit_draft | data.json | draft".into()];
        let mut second = fixture();
        second["number"] = json!(11);
        let raw = json!([fixture(), second]);
        let labels = labels(0, &steps, Some(&raw));
        assert!(labels[0].starts_with("11 · "));
        assert!(labels[1].starts_with("7 · "));
        assert!(labels[0].contains("\n$.score: 1 → 2"));
        assert!(labels[0].contains("8 B") && labels[0].contains("9 B"));
    }

    #[test]
    fn invalid_or_legacy_details_never_attach_to_steps() {
        let steps = vec!["7: save_text | data.json | saved".into()];
        assert!(!labels(0, &steps, None)[0].contains('\n'));
        for (key, value) in [
            ("number", json!(8)), ("number", json!(true)), ("kind", json!("other")),
            ("before", json!([true, 1_000_001, 0, 0])),
            ("after", json!([true, 0, -1, 0])),
            ("fields", json!([["$.password", 1, 2]])),
            ("fields", json!([["$.score", "private", 2]])),
            ("fields", json!([["$.score", 1, 1]])),
            ("fields", json!([["$.score", 1, 2], ["$.score", 2, 3]])),
            ("fields", json!([["$.score", 0, 1_000_000_000_001u64]])),
            ("limited", json!(1)),
        ] {
            let mut change = fixture();
            change[key] = value;
            let raw = json!([change]);
            assert!(changes(&steps, Some(&raw)).is_none());
            assert!(!labels(0, &steps, Some(&raw))[0].contains('\n'));
        }
        let mut extra = fixture();
        extra["unexpected"] = json!(1);
        assert!(changes(&steps, Some(&json!([extra]))).is_none());
        assert!(changes(&steps, Some(&json!([]))).is_none());
    }

    #[test]
    fn safe_fields_and_localized_limits_are_bounded() {
        assert!(field_path("$[0].score", "json_text", &json!(1.5)));
        assert!(field_path("$.active", "json_text", &json!(true)));
        assert!(field_path("$.payload.score", "sqlite_row", &json!(2)));
        assert!(!field_path("$.payload.score", "json_text", &json!(2)));
        assert!(!field_path("$.score", "json_text", &json!(true)));
        assert!(!field_path("$.privateKey", "json_text", &json!(1)));
        assert!(!field_path("$.score[0]junk", "json_text", &json!(1)));
        let mut change = fixture();
        change["limited"] = json!(true);
        let steps = vec!["7: save_text | data.json | saved".into()];
        let raw = json!([change]);
        for lang in 0..5 {
            let label = labels(lang, &steps, Some(&raw)).remove(0);
            assert!(label.contains("\n$.score: 1 → 2"));
            assert!(label.contains(" → "));
        }
    }
}
