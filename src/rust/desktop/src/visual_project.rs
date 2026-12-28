//! In-memory visual examples and explicitly confirmed, single-frame reading.
//! OpenAI-Codex_SourceCode01
//! OpenAI-Codex_VisualKeyControl

use crate::{messages::tr, worker::Worker, Desk, DeskWindow};
use serde_json::{json, Value};
use slint::ComponentHandle;
use std::cell::Cell;
use std::collections::{BTreeMap, BTreeSet};
use std::path::{Component, Path};
use std::time::{Duration, Instant};

const MAX_EXAMPLES: usize = 128;
const MAX_BYTES: usize = 768 * 1024;
const FRAME_LIFETIME: Duration = Duration::from_secs(10);
const FEATURE_SCHEMA: &str = "shadowplayer-visual-feature/2";
const EXAMPLE_SCHEMA: &str = "shadowplayer-visual-example/2";

#[derive(Clone, Debug, PartialEq, Eq)]
pub(super) struct VisualFrame {
    pub(super) generation: u64,
    pub(super) frame: u64,
    pub(super) serial: u64,
    pub(super) width: u32,
    pub(super) height: u32,
    pub(super) masks: Vec<[u32; 4]>,
}

#[derive(Clone, PartialEq, Eq)]
struct Scope {
    generation: u64,
    width: u32,
    height: u32,
    masks: Vec<[u32; 4]>,
}

impl From<&VisualFrame> for Scope {
    fn from(f: &VisualFrame) -> Self {
        Self { generation: f.generation, width: f.width, height: f.height, masks: f.masks.clone() }
    }
}

type Bounds = [u32; 4];
type Region = [f64; 4];

fn inside(b: Bounds, w: u32, h: u32) -> bool {
    b[0] < b[2] && b[1] < b[3] && b[2] <= w && b[3] <= h
}

fn intersects(a: Bounds, b: Bounds) -> bool {
    a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3]
}

fn valid_frame(f: &VisualFrame) -> bool {
    f.frame > 0 && f.serial > 0 && (1..=960).contains(&f.width)
        && (1..=540).contains(&f.height) && f.masks.len() <= 64
        && f.masks.iter().all(|&m| inside(m, f.width, f.height))
}

fn decimal(s: &str) -> Option<u32> {
    if s.is_empty() || s.len() > 10 || (s.len() > 1 && s.starts_with('0'))
        || !s.bytes().all(|b| b.is_ascii_digit()) { return None; }
    s.parse().ok()
}

fn select_bounds(value: &str, f: &VisualFrame) -> Option<Bounds> {
    if value.len() > 43 || !valid_frame(f) { return None; }
    let parts: Vec<_> = value.split(',').map(decimal).collect::<Option<_>>()?;
    let b: Bounds = parts.try_into().ok()?;
    if !inside(b, f.width, f.height) || f.masks.iter().any(|&m| intersects(b, m)) {
        return None;
    }
    let w = b[2] - b[0];
    let h = b[3] - b[1];
    if w < 16 || h < 16 || w > 1024 || h > 1024 || u64::from(w) * u64::from(h) > 262_144
        || u64::from(w) > 16 * u64::from(h) || u64::from(h) > 16 * u64::from(w)
    { return None; }
    Some(b)
}

fn round_region_coordinate(value: f64) -> f64 {
    // Match Python round(value, 6), including ties on the binary64 value.
    format!("{value:.6}").parse().expect("finite normalized coordinate")
}

fn region_for(b: Bounds, f: &VisualFrame) -> Region {
    [round_region_coordinate(f64::from(b[0]) / f64::from(f.width)),
     round_region_coordinate(f64::from(b[1]) / f64::from(f.height)),
     round_region_coordinate(f64::from(b[2]) / f64::from(f.width)),
     round_region_coordinate(f64::from(b[3]) / f64::from(f.height))]
}

fn valid_region(r: Region) -> bool {
    r.iter().all(|v| v.is_finite() && (0.0..=1.0).contains(v)) && r[0] < r[2] && r[1] < r[3]
}

fn region_matches(a: Region, b: Region) -> bool {
    if !valid_region(a) || !valid_region(b) { return false; }
    let w = (a[2] - a[0]).min(b[2] - b[0]) * 0.25;
    let h = (a[3] - a[1]).min(b[3] - b[1]) * 0.25;
    (a[0] - b[0]).abs() <= 0.02_f64.min(w) && (a[2] - b[2]).abs() <= 0.02_f64.min(w)
        && (a[1] - b[1]).abs() <= 0.02_f64.min(h) && (a[3] - b[3]).abs() <= 0.02_f64.min(h)
}

fn read_region(v: &Value) -> Option<Region> {
    let a = v.as_array()?;
    if a.len() != 4 { return None; }
    let r = [a[0].as_f64()?, a[1].as_f64()?, a[2].as_f64()?, a[3].as_f64()?];
    valid_region(r).then_some(r)
}

fn label_ok(s: &str) -> bool {
    !s.is_empty() && s.trim() == s && s.chars().count() <= 32 && s.len() <= 96
        && s.chars().any(char::is_alphanumeric)
        && s.chars().all(|c| c.is_alphanumeric() || " -_.()".contains(c))
}

fn expected_removal(rows: &[Value], index: usize) -> Option<Vec<Value>> {
    let segment = rows.get(index)?["segment_id"].as_u64()?;
    let mut remaining = rows.to_vec();
    remaining.remove(index);
    // The Python bridge rebases a segment when its first example is removed.
    let first_time = remaining.iter().find(|row| row["segment_id"].as_u64() == Some(segment))
        .and_then(|row| row["relative_time_ms"].as_u64());
    if let Some(base) = first_time.filter(|&time| time > 0) {
        for row in &mut remaining {
            if row["segment_id"].as_u64() == Some(segment) {
                let time = row["relative_time_ms"].as_u64()?.checked_sub(base)?;
                row["relative_time_ms"] = json!(time);
            }
        }
    }
    Some(remaining)
}

fn absolute_zip(s: &str) -> bool {
    if s.is_empty() || s.len() > 4096 || s.contains('\0') || s.starts_with("//") || s.starts_with("\\\\") {
        return false;
    }
    let p = Path::new(s);
    p.is_absolute() && !p.components().any(|c| matches!(c, Component::ParentDir))
        && p.extension().and_then(|s| s.to_str()).is_some_and(|s| s.eq_ignore_ascii_case("zip"))
}

fn exact_keys(v: &Value, keys: &[&str]) -> bool {
    v.as_object().is_some_and(|m| m.len() == keys.len() && keys.iter().all(|k| m.contains_key(*k)))
}

fn uint(v: &Value, low: u64, high: u64) -> Option<u64> {
    v.as_u64().filter(|n| (low..=high).contains(n))
}

fn keyboard_direction(op: &str) -> Option<i64> {
    match op {
        "visual-key-left" => Some(-1),
        "visual-key-right" => Some(1),
        _ => None,
    }
}

fn is_add(op: &str) -> bool {
    op == "visual-add" || keyboard_direction(op).is_some()
}

// Stored examples contain numeric floats; booleans and all other values are rejected.
fn keyboard_action(row: &Value) -> Option<i64> {
    if row["input_source"].as_str() != Some("keyboard") { return None; }
    let action = row["action"].as_f64()?;
    if action == -1.0 { Some(-1) } else if action == 1.0 { Some(1) } else { None }
}

fn add_action_matches(row: &Value, op: &str) -> bool {
    match keyboard_direction(op) {
        Some(direction) => keyboard_action(row) == Some(direction),
        None => op == "visual-add" && row["input_source"].as_str() == Some("no_action")
            && row["action"].is_null(),
    }
}

fn has_keyboard(rows: &[Value]) -> bool {
    rows.iter().any(|row| keyboard_action(row).is_some())
}

fn direction_text(lang: i32, direction: i64) -> slint::SharedString {
    if direction == -1 {
        tr(lang, "Left", "Left", "向左", "向左", "向左")
    } else {
        tr(lang, "Right", "Right", "向右", "向右", "向右")
    }
}

fn example_name(lang: i32, row: &Value, rows: &[Value]) -> slint::SharedString {
    let id = row["example_id"].as_u64().unwrap_or(0);
    let label = row["confirmed_label"].as_str().unwrap_or("");
    let Some(direction) = keyboard_action(row) else { return format!("#{id} · {label}").into() };
    let label_count = rows.iter().filter(|r| r["confirmed_label"].as_str() == Some(label)).count();
    let key_count = rows.iter().filter(|r| r["confirmed_label"].as_str() == Some(label)
        && keyboard_action(r) == Some(direction)).count();
    let keyboard = tr(lang, "Keyboard", "Keyboard", "鍵盤", "鍵盤", "键盘");
    let labels = tr(lang, "Label examples", "Label examples", "標籤樣本數", "標籤樣本數", "标签样本数");
    let keys = tr(lang, "Keyboard examples", "Keyboard examples", "鍵盤樣本數", "鍵盤樣本數", "键盘样本数");
    format!("#{id} · {label} · {keyboard}: {} · {labels}: {label_count} · {keys}: {key_count}",
        direction_text(lang, direction)).into()
}

fn version_ok(v: &Value) -> bool {
    if v.is_null() { return true; }
    let Some(s) = v.as_str() else { return false };
    let parts: Vec<_> = s.split('.').collect();
    s.len() <= 64 && s.as_bytes().first().is_some_and(u8::is_ascii_digit)
        && (2..=6).contains(&parts.len()) && parts.iter().all(|p| !p.is_empty()
            && p.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'+' || b == b'-'))
}

fn feature_ok(v: &Value) -> bool {
    if !exact_keys(v, &["schema", "luma_grid", "chroma_grid", "aspect_ratio_milli",
        "mean_luminance_q255", "contrast_q255", "pillow_version"])
        || v["schema"].as_str() != Some(FEATURE_SCHEMA) || !version_ok(&v["pillow_version"])
        || uint(&v["aspect_ratio_milli"], 62, 16_000).is_none()
        || uint(&v["mean_luminance_q255"], 5, 250).is_none()
        || uint(&v["contrast_q255"], 5, 255).is_none() { return false; }
    let (Some(luma), Some(chroma)) = (v["luma_grid"].as_array(), v["chroma_grid"].as_array()) else { return false };
    luma.len() == 384 && chroma.len() == 48 && luma.iter().all(|n| uint(n, 0, 255).is_some())
        && chroma.chunks_exact(2).all(|p| match (uint(&p[0], 0, 255), uint(&p[1], 0, 255)) {
            (Some(r), Some(g)) => r + g <= 255, _ => false,
        })
}

// Validate the numeric-only interchange before retaining it or exposing labels.
fn examples_info(v: &Value) -> Option<(Vec<Value>, usize, bool)> {
    let rows = v.as_array()?;
    if rows.len() > MAX_EXAMPLES { return None; }
    let encoded = serde_json::to_string(v).ok()?;
    // Python also checks the ASCII-escaped canonical representation.
    let ascii_size: usize = encoded.chars().map(|c| match c as u32 {
        0..=0x7f => 1, 0x80..=0xffff => 6, _ => 12,
    }).sum();
    if encoded.len() > MAX_BYTES || ascii_size > MAX_BYTES { return None; }
    let mut ids = BTreeSet::new();
    let mut labels: BTreeMap<String, (u64, usize)> = BTreeMap::new();
    let mut label_ids = BTreeMap::new();
    let mut anchor: Option<Region> = None;
    let mut segment = 0;
    let mut time = 0;
    for row in rows {
        if !exact_keys(row, &["schema", "example_id", "feature", "label_id", "confirmed_label",
            "relative_time_ms", "segment_id", "action", "normalized_region", "input_source"])
            || row["schema"].as_str() != Some(EXAMPLE_SCHEMA) || !feature_ok(&row["feature"])
            || !(add_action_matches(row, "visual-add") || keyboard_action(row).is_some()) { return None; }
        let id = uint(&row["example_id"], 1, 2_147_483_647)?;
        let label_id = uint(&row["label_id"], 1, 2_147_483_647)?;
        let label = row["confirmed_label"].as_str()?;
        let next_segment = uint(&row["segment_id"], 1, 2_147_483_647)?;
        let next_time = uint(&row["relative_time_ms"], 0, 86_400_000)?;
        let region = read_region(&row["normalized_region"])?;
        if !ids.insert(id) || !label_ok(label) || anchor.is_some_and(|a| !region_matches(a, region))
            || label_ids.insert(label_id, label.to_owned()).is_some_and(|old| old != label) { return None; }
        anchor.get_or_insert(region);
        let entry = labels.entry(label.to_owned()).or_insert((label_id, 0));
        if entry.0 != label_id { return None; }
        entry.1 += 1;
        if next_segment == segment {
            if next_time <= time { return None; }
        } else if next_segment <= segment || next_time != 0 { return None; }
        segment = next_segment;
        time = next_time;
    }
    let ready = labels.len() >= 2 && labels.values().all(|(_, count)| *count >= 2);
    Some((rows.clone(), labels.len(), ready))
}

#[derive(Clone, Debug, PartialEq, Eq)]
enum Notice {
    SelectRegion,
    LabelFormat,
    PathRestricted,
    BindRequired,
    AnchorMismatch,
    SourceExpired,
    NeedSamples,
    Capacity,
    SelectSample,
    Added,
    Bound,
    Loaded,
    Exported,
    ExportFailed,
    Failed,
    Unknown,
    Conflict,
    Insufficient,
    Supported { label: String, support: u64 },
    KeyboardSupported { label: String, support: u64, direction: Option<(i64, u64)> },
}

fn notice_text(lang: i32, notice: &Notice) -> slint::SharedString {
    match notice {
        Notice::SelectRegion => tr(lang, "Select a clear area inside the frame, outside every mask.", "Select a clear area inside the frame, outside every mask.", "請在影格內選取清晰且不與遮罩重疊的範圍。", "請在影格內選取清晰且不與遮罩重疊的範圍。", "请在帧内选择清晰且不与遮罩重叠的范围。"),
        Notice::LabelFormat => tr(lang, "Use 1–32 trimmed characters: letters, numbers, spaces or -_.(). At least one letter or number is required.", "Use 1–32 trimmed characters: letters, numbers, spaces or -_.(). At least one letter or number is required.", "標籤須為 1–32 字，去除首尾空格，至少含一個字母或數字；可用空格及 -_.()。", "標籤須為 1–32 字，去除首尾空格，至少含一個字母或數字；可用空格及 -_.()。", "标签须为 1–32 字，去除首尾空格，至少含一个字母或数字；可用空格及 -_.()。"),
        Notice::PathRestricted => tr(lang, "Enter an absolute local .zip path without parent-directory segments. Network paths are unavailable.", "Enter an absolute local .zip path without parent-directory segments. Network paths are unavailable.", "請輸入不含上層目錄片段的本機 .zip 絕對路徑。無法使用網絡路徑。", "請輸入不含上層目錄片段的本機 .zip 絕對路徑。無法使用網路路徑。", "请输入不含上级目录片段的本地 .zip 绝对路径。无法使用网络路径。"),
        Notice::BindRequired => tr(lang, "Check that this area matches the original region, then confirm linking the examples.", "Check that this area matches the original region, then confirm linking the examples.", "請核對範圍與原選區相符，再確認連結樣本。", "請核對範圍與原選區相符，再確認連結樣本。", "请核对范围与原选区相符，再确认关联样本。"),
        Notice::AnchorMismatch => tr(lang, "This area differs too much from the original region. Reselect the original area before linking.", "This area differs too much from the original region. Reselect the original area before linking.", "此範圍與原選區差異過大。請重新選取原範圍再連結。", "此範圍與原選區差異過大。請重新選取原範圍再連結。", "此范围与原选区差异过大。请重新选择原范围再关联。"),
        Notice::SourceExpired => tr(lang, "The single frame is no longer available or was used. Capture a new frame when ready.", "The single frame is no longer available or was used. Capture a new frame when ready.", "單幀已失效或已使用。準備好後請擷取新影格。", "單幀已失效或已使用。準備好後請擷取新影格。", "单帧已失效或已使用。准备好后请捕获新帧。"),
        Notice::NeedSamples => tr(lang, "Add independent examples for at least two labels, with at least two per label. Counts alone do not guarantee a reliable result.", "Add independent examples for at least two labels, with at least two per label. Counts alone do not guarantee a reliable result.", "請為至少兩個標籤各新增至少兩筆獨立樣本。筆數本身不能保證結果可靠。", "請為至少兩個標籤各新增至少兩筆獨立樣本。筆數本身不能保證結果可靠。", "请为至少两个标签各添加至少两笔独立样本。数量本身不能保证结果可靠。"),
        Notice::Capacity => tr(lang, "The example limit is reached. Review the existing examples before adding another.", "The example limit is reached. Review the existing examples before adding another.", "已達樣本上限。新增前請檢閱現有樣本。", "已達樣本上限。新增前請檢閱現有樣本。", "已达样本上限。添加前请查看现有样本。"),
        Notice::SelectSample => tr(lang, "Select an existing example to remove.", "Select an existing example to remove.", "請選取要移除的現有樣本。", "請選取要移除的現有樣本。", "请选择要移除的现有样本。"),
        Notice::Added => tr(lang, "Example added. Capture a new single frame for the next example.", "Example added. Capture a new single frame for the next example.", "已新增樣本。下一筆請重新擷取單幀。", "已新增樣本。下一筆請重新擷取單幀。", "已添加样本。下一笔请重新捕获单帧。"),
        Notice::Bound => tr(lang, "Examples bound to the selected region.", "Examples bound to the selected region.", "樣本已綁定所選區域。", "樣本已綁定所選區域。", "样本已绑定所选区域。"),
        Notice::Loaded => tr(lang, "Visual ZIP loaded. Check the original area and confirm linking before reading.", "Visual ZIP loaded. Check the original area and confirm linking before reading.", "已載入視覺 ZIP。讀取前請核對原選區並確認連結。", "已載入視覺 ZIP。讀取前請核對原選區並確認連結。", "已加载视觉 ZIP。读取前请核对原选区并确认关联。"),
        Notice::Exported => tr(lang, "Visual ZIP exported.", "Visual ZIP exported.", "視覺 ZIP 已匯出。", "視覺 ZIP 已匯出。", "视觉 ZIP 已导出。"),
        Notice::ExportFailed => tr(lang, "Export could not be verified. Check the destination before retrying.", "Export could not be verified. Check the destination before retrying.", "無法驗證匯出結果。重試前請檢查目的地。", "無法驗證匯出結果。重試前請檢查目的地。", "无法验证导出结果。重试前请检查目标位置。"),
        Notice::Failed => tr(lang, "The visual operation could not be verified. Current examples are unchanged.", "The visual operation could not be verified. Current examples are unchanged.", "無法驗證視覺操作。目前樣本不變。", "無法驗證視覺操作。目前樣本不變。", "无法验证视觉操作。当前样本不变。"),
        Notice::Unknown => tr(lang, "No supported label. Review the region and add independent examples.", "No supported label. Review the region and add independent examples.", "沒有可靠標籤。請檢查區域並新增獨立樣本。", "沒有可靠標籤。請檢查區域並新增獨立樣本。", "没有可靠标签。请检查区域并添加独立样本。"),
        Notice::Conflict => tr(lang, "Labels conflict. Review the examples and select a clear region.", "Labels conflict. Review the examples and select a clear region.", "標籤互相衝突。請檢查樣本並選取清晰區域。", "標籤互相衝突。請檢查樣本並選取清晰區域。", "标签互相冲突。请检查样本并选择清晰区域。"),
        Notice::Insufficient => tr(lang, "More independent examples are needed for each label.", "More independent examples are needed for each label.", "每個標籤都需要更多獨立樣本。", "每個標籤都需要更多獨立樣本。", "每个标签都需要更多独立样本。"),
        Notice::KeyboardSupported { label, support, direction } => {
            let labels = tr(lang, "Label support", "Label support", "標籤支持數", "標籤支持數", "标签支持数");
            let actions = tr(lang, "Keyboard direction support", "Keyboard direction support",
                "鍵盤方向支持數", "鍵盤方向支持數", "键盘方向支持数");
            let direction = match direction {
                Some((value, count)) => format!("{} ({count})", direction_text(lang, *value)),
                None => tr(lang, "Not supported (0)", "Not supported (0)",
                    "無足夠支持（0）", "無足夠支持（0）", "无足够支持（0）").to_string(),
            };
            format!("{label} · {labels}: {support} · {actions}: {direction}").into()
        }
        Notice::Supported { label, support } => {
            let description = tr(lang, "Nearby examples before shape check", "Nearby examples before shape check",
                "形狀檢查前的相近樣本", "形狀檢查前的相近樣本", "形状检查前的相近样本");
            format!("{label} · {description}: {support}").into()
        }
    }
}

fn add_params(rows: &[Value], feature: &Value, region: Region, label: &str, op: &str) -> Value {
    let mut params = json!({"examples": rows, "feature": feature, "region": region,
        "label": label, "confirmed": true});
    if let Some(direction) = keyboard_direction(op) {
        params["input_source"] = json!("keyboard");
        params["action"] = json!(direction);
    }
    params
}

fn read_params(rows: &[Value], feature: &Value, region: Region) -> Value {
    let mut params = json!({"examples": rows, "feature": feature, "region": region, "confirmed": true});
    if has_keyboard(rows) { params["action_source"] = json!("keyboard"); }
    params
}

// The label and direction counts describe different subsets of the selected label.
fn recognition_notice(result: &Value, rows: &[Value]) -> Option<Notice> {
    let keyboard = has_keyboard(rows);
    let keys: &[&str] = if keyboard {
        &["status", "label", "support", "direction", "direction_support"]
    } else {
        &["status", "label", "support"]
    };
    if !exact_keys(result, keys) { return None; }
    let status = result["status"].as_str()?;
    let label = result["label"].as_str()?;
    let support = uint(&result["support"], 0, rows.len() as u64)?;
    let direction = if keyboard {
        let count = uint(&result["direction_support"], 0, support)?;
        if result["direction"].is_null() {
            if count != 0 { return None; }
            None
        } else {
            let value = result["direction"].as_i64()?;
            if !matches!(value, -1 | 1) || count < 2 { return None; }
            let matching = rows.iter().filter(|row| row["confirmed_label"].as_str() == Some(label)
                && keyboard_action(row) == Some(value)).count() as u64;
            if count > matching { return None; }
            Some((value, count))
        }
    } else { None };
    match status {
        "supported" => {
            let matching = rows.iter().filter(|row| row["confirmed_label"].as_str() == Some(label)).count() as u64;
            if label.is_empty() || support < 2 || support > matching { return None; }
            if keyboard {
                Some(Notice::KeyboardSupported { label: label.to_owned(), support, direction })
            } else {
                Some(Notice::Supported { label: label.to_owned(), support })
            }
        }
        "unknown" | "conflict" | "insufficient" if label.is_empty() && support == 0 && direction.is_none() => {
            Some(match status {
                "unknown" => Notice::Unknown,
                "conflict" => Notice::Conflict,
                _ => Notice::Insufficient,
            })
        }
        _ => None,
    }
}

fn sample_counts(rows: &[Value]) -> Vec<(String, usize)> {
    let mut counts = BTreeMap::new();
    for row in rows {
        if let Some(label) = row["confirmed_label"].as_str() {
            *counts.entry(label.to_owned()).or_insert(0) += 1;
        }
    }
    counts.into_iter().collect()
}

fn needed_text(lang: i32, rows: &[Value]) -> slint::SharedString {
    let counts = sample_counts(rows);
    let mut lines = vec![tr(lang, "Examples per label (minimum 2):", "Examples per label (minimum 2):",
        "每個標籤的樣本數（至少 2 筆）：", "每個標籤的樣本數（至少 2 筆）：", "每个标签的样本数（至少 2 笔）：").to_string()];
    for (label, count) in counts.iter().take(4) {
        lines.push(format!("{label}: {count} (+{})", 2usize.saturating_sub(*count)));
    }
    if counts.len() > 4 {
        let missing: usize = counts.iter().skip(4).map(|(_, n)| 2usize.saturating_sub(*n)).sum();
        let more = tr(lang, "Other labels", "Other labels", "其他標籤", "其他標籤", "其他标签");
        lines.push(format!("{more}: {} (+{missing})", counts.len() - 4));
    }
    if counts.len() < 2 {
        let more = tr(lang, "Additional labels needed (2 examples each)", "Additional labels needed (2 examples each)",
            "尚需標籤（每個 2 筆）", "尚需標籤（每個 2 筆）", "还需标签（每个 2 笔）");
        lines.push(format!("{more}: {}", 2 - counts.len()));
    }
    lines.push(tr(lang, "Minimum counts do not guarantee reliable recognition.", "Minimum counts do not guarantee reliable recognition.",
        "達到最低筆數不代表辨識可靠。", "達到最低筆數不代表辨識可靠。", "达到最低数量不代表识别可靠。").to_string());
    lines.join("\n").into()
}

#[derive(Clone, PartialEq, Eq)]
struct Intent {
    op: String,
    value: String,
    frame: Option<VisualFrame>,
    bounds: Option<Bounds>,
    revision: u64,
}

struct FeatureRequest {
    intent: Intent,
    deadline: Instant,
}

enum JobKind {
    Add { request: FeatureRequest, feature: Value, region: Region, label: String },
    Read { request: FeatureRequest },
    Remove { expected: Vec<Value> },
    Open,
    Export,
}

impl JobKind {
    fn frame_request(&self) -> Option<&FeatureRequest> {
        match self {
            Self::Add { request, .. } | Self::Read { request } => Some(request),
            _ => None,
        }
    }
}

struct Job {
    id: u64,
    kind: JobKind,
    revision: u64,
}

/// Owns confirmed numeric examples. No frame pixels or paths are retained as examples.
#[derive(Default)]
pub(super) struct VisualProject {
    worker: Worker,
    examples: Vec<Value>,
    labels: usize,
    ready: bool,
    dirty: bool,
    notice: Option<Notice>,
    items_lang: Cell<Option<i32>>,
    revision: u64,
    scope: Option<Scope>,
    current: Option<VisualFrame>,
    latest: Option<VisualFrame>,
    consumed: Option<VisualFrame>,
    bounds: Option<Bounds>,
    bound: Option<(Scope, Bounds)>,
    armed: Option<Intent>,
    feature: Option<FeatureRequest>,
    job: Option<Job>,
}

impl VisualProject {
    pub(super) fn busy(&self) -> bool {
        self.feature.is_some() || self.job.is_some() || self.worker.busy()
    }

    fn publish(&self, ui: &DeskWindow, items: bool) {
        let desk = ui.global::<Desk>();
        let selected = self.bounds.is_some();
        let bound = self.bound.as_ref().is_some_and(|(scope, bounds)|
            self.scope.as_ref() == Some(scope) && self.bounds == Some(*bounds));
        let fresh = self.current.as_ref().is_some_and(|f| self.consumed.as_ref() != Some(f));
        if desk.get_visual_selected() != selected { desk.set_visual_selected(selected); }
        if desk.get_visual_bound() != bound { desk.set_visual_bound(bound); }
        if desk.get_visual_fresh() != fresh { desk.set_visual_fresh(fresh); }
        if desk.get_visual_ready() != self.ready { desk.set_visual_ready(self.ready); }
        if desk.get_visual_dirty() != self.dirty { desk.set_visual_dirty(self.dirty); }
        if items { self.items_lang.set(None); }
        if items || desk.get_visual_needed().is_empty() { self.refresh_language(ui); }
        if items {
            desk.set_visual_count(self.examples.len() as i32);
            desk.set_visual_labels(self.labels as i32);
        }
        if let Some([left, top, right, bottom]) = self.bounds {
            if desk.get_visual_left() != left as i32 { desk.set_visual_left(left as i32); }
            if desk.get_visual_top() != top as i32 { desk.set_visual_top(top as i32); }
            if desk.get_visual_right() != right as i32 { desk.set_visual_right(right as i32); }
            if desk.get_visual_bottom() != bottom as i32 { desk.set_visual_bottom(bottom as i32); }
        } else {
            if desk.get_visual_left() != 0 { desk.set_visual_left(0); }
            if desk.get_visual_top() != 0 { desk.set_visual_top(0); }
            if desk.get_visual_right() != 0 { desk.set_visual_right(0); }
            if desk.get_visual_bottom() != 0 { desk.set_visual_bottom(0); }
        }
    }

    pub(super) fn refresh_language(&self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        let lang = desk.get_lang();
        // Keep the selected row intact when only the notice changes.
        if self.items_lang.get() != Some(lang) {
            let names: Vec<slint::SharedString> = self.examples.iter()
                .map(|row| example_name(lang, row, &self.examples)).collect();
            desk.set_visual_items(slint::ModelRc::new(slint::VecModel::from(names)));
            self.items_lang.set(Some(lang));
        }
        let result = self.notice.as_ref().map(|notice| notice_text(lang, notice)).unwrap_or_default();
        if desk.get_visual_result() != result { desk.set_visual_result(result); }
        let needed = needed_text(lang, &self.examples);
        if desk.get_visual_needed() != needed { desk.set_visual_needed(needed); }
    }

    fn set_notice(&mut self, ui: &DeskWindow, notice: Notice) {
        self.notice = Some(notice);
        self.refresh_language(ui);
    }

    fn clear_notice(&mut self, ui: &DeskWindow) {
        self.notice = None;
        ui.global::<Desk>().set_visual_result("".into());
    }

    fn action_error(&self, op: &str, value: &str) -> Notice {
        match op {
            op if is_add(op) && !label_ok(value) => Notice::LabelFormat,
            op if is_add(op) && self.examples.len() >= MAX_EXAMPLES => Notice::Capacity,
            "visual-read" if !self.ready => Notice::NeedSamples,
            "visual-open" | "visual-export" if !absolute_zip(value) => Notice::PathRestricted,
            "visual-remove" => Notice::SelectSample,
            "visual-clear" | "visual-export" => Notice::NeedSamples,
            op if is_add(op) || matches!(op, "visual-read" | "visual-bind" | "visual-select") => {
                if self.current.is_none() || (op != "visual-bind" && op != "visual-select" && !self.fresh()) {
                    Notice::SourceExpired
                } else if self.region_here().is_none() {
                    Notice::SelectRegion
                } else if op == "visual-select" {
                    Notice::SelectRegion
                } else if self.examples.is_empty() {
                    Notice::NeedSamples
                } else if !self.region_here().is_some_and(|r| self.anchor_matches(r)) {
                    Notice::AnchorMismatch
                } else {
                    Notice::BindRequired
                }
            }
            _ => Notice::Failed,
        }
    }

    fn cancel_own_prompt(&mut self, ui: &DeskWindow) {
        if self.armed.take().is_some() {
            // The shell owns confirmation. Do not close an unrelated prompt.
            let desk = ui.global::<Desk>();
            if desk.get_confirming() && desk.get_prompt().as_str() == Self::prompt_title(desk.get_lang()).as_str() {
                desk.set_confirming(false);
            }
        }
    }

    fn prompt_title(lang: i32) -> slint::SharedString {
        tr(lang, "Visual project", "Visual project", "視覺專案", "視覺專案", "视觉项目")
    }

    pub(super) fn invalidate(&mut self, ui: &DeskWindow) {
        self.cancel_own_prompt(ui);
        self.feature = None;
        self.job = None;
        self.worker.cancel();
        self.scope = None;
        self.current = None;
        self.latest = None;
        self.consumed = None;
        self.bounds = None;
        self.bound = None;
        self.clear_notice(ui);
        self.publish(ui, false);
    }

    fn drop_frame_work(&mut self, ui: &DeskWindow) {
        if self.armed.as_ref().is_some_and(|a| a.frame.is_some()) { self.cancel_own_prompt(ui); }
        if self.feature.is_some() || self.job.as_ref().is_some_and(|j| j.kind.frame_request().is_some()) {
            self.feature = None;
            self.job = None;
            self.worker.cancel();
        }
    }

    fn sync_frame(&mut self, ui: &DeskWindow, frame: Option<&VisualFrame>) {
        let next = frame.filter(|f| valid_frame(f)).cloned();
        if let Some(ref f) = next {
            if let Some(ref last) = self.latest {
                if f.generation < last.generation || (f.generation == last.generation
                    && (f.serial < last.serial || (f.serial == last.serial && f != last)
                        || (f.serial > last.serial && f.frame == last.frame)))
                {
                    self.drop_frame_work(ui);
                    self.current = None;
                    self.publish(ui, false);
                    return;
                }
            }
            let scope = Scope::from(f);
            if self.scope.as_ref().is_some_and(|old| old != &scope) {
                self.invalidate(ui);
            }
            if self.current.as_ref() != Some(f) {
                self.drop_frame_work(ui);
                self.clear_notice(ui);
            }
            self.scope = Some(scope);
            self.latest = Some(f.clone());
            self.current = Some(f.clone());
        } else if self.current.take().is_some() {
            self.drop_frame_work(ui);
            self.set_notice(ui, Notice::SourceExpired);
        }
        self.publish(ui, false);
    }

    fn bound_here(&self) -> bool {
        self.bound.as_ref().is_some_and(|(s, b)| self.scope.as_ref() == Some(s) && self.bounds == Some(*b))
    }

    fn region_here(&self) -> Option<Region> {
        let f = self.current.as_ref()?;
        let b = self.bounds?;
        if !inside(b, f.width, f.height) || f.masks.iter().any(|&m| intersects(b, m)) { return None; }
        Some(region_for(b, f))
    }

    fn anchor_matches(&self, region: Region) -> bool {
        self.examples.first().and_then(|row| read_region(&row["normalized_region"]))
            .is_some_and(|anchor| region_matches(anchor, region))
    }

    fn fresh(&self) -> bool {
        self.current.as_ref().is_some_and(|f| self.consumed.as_ref() != Some(f))
    }

    fn intent(&self, op: &str, value: &str) -> Intent {
        let scoped = is_add(op) || matches!(op, "visual-read" | "visual-bind");
        Intent { op: op.into(), value: value.into(), frame: if scoped { self.current.clone() } else { None },
            bounds: if scoped { self.bounds } else { None }, revision: self.revision }
    }

    fn valid_action(&self, op: &str, value: &str) -> bool {
        match op {
            op if is_add(op) => label_ok(value) && self.examples.len() < MAX_EXAMPLES && self.fresh()
                && self.region_here().is_some_and(|r| self.examples.is_empty() || (self.bound_here() && self.anchor_matches(r))),
            "visual-read" => value.is_empty() && self.ready && self.bound_here() && self.fresh()
                && self.region_here().is_some_and(|r| self.anchor_matches(r)),
            "visual-bind" => value.is_empty() && !self.examples.is_empty()
                && self.region_here().is_some_and(|r| self.anchor_matches(r)),
            "visual-remove" => decimal(value).is_some_and(|n| (n as usize) < self.examples.len()),
            "visual-clear" => value.is_empty() && !self.examples.is_empty(),
            "visual-open" => absolute_zip(value),
            "visual-export" => absolute_zip(value) && !self.examples.is_empty(),
            _ => false,
        }
    }

    fn prompt(&mut self, ui: &DeskWindow, intent: Intent) {
        let desk = ui.global::<Desk>();
        let lang = desk.get_lang();
        let detail = match intent.op.as_str() {
            "visual-key-left" | "visual-key-right" => tr(lang,
                "Record the displayed keyboard direction with this label. No game input will be sent.",
                "Record the displayed keyboard direction with this label. No game input will be sent.",
                "將顯示的鍵盤方向與此標籤一同記錄，不會向遊戲傳送輸入。",
                "將顯示的鍵盤方向與此標籤一同記錄，不會向遊戲傳送輸入。",
                "将显示的键盘方向与此标签一同记录，不会向游戏发送输入。"),
            "visual-add" => tr(lang, "Add this label for the selected region of this single frame.",
                "Add this label for the selected region of this single frame.",
                "為此單幀所選區域新增此標籤。", "為此單幀所選區域新增此標籤。", "为此单帧所选区域添加此标签。"),
            "visual-read" => tr(lang, "Read the selected region of this single frame. No action will be sent.",
                "Read the selected region of this single frame. No action will be sent.",
                "讀取此單幀的所選區域，不會發送動作。", "讀取此單幀的所選區域，不會傳送動作。", "读取此单帧的所选区域，不会发送动作。"),
            "visual-bind" => tr(lang, "Check that the area matches the original region before linking these examples.",
                "Check that the area matches the original region before linking these examples.",
                "連結樣本前，請核對範圍與原選區相符。", "連結樣本前，請核對範圍與原選區相符。", "关联样本前，请核对范围与原选区相符。"),
            "visual-remove" => tr(lang, "Remove only the selected visual example from this session.",
                "Remove only the selected visual example from this session.",
                "僅從此工作階段移除所選視覺樣本。", "僅從此工作階段移除所選視覺樣本。", "仅从此会话移除所选视觉样本。"),
            "visual-clear" => tr(lang, "Clear all visual examples in this session. Saved files stay unchanged.",
                "Clear all visual examples in this session. Saved files stay unchanged.",
                "清除此工作階段的所有視覺樣本，已儲存檔案不變。", "清除此工作階段的所有視覺樣本，已儲存檔案不變。", "清除此会话的所有视觉样本，已保存文件不变。"),
            "visual-open" => tr(lang, "Load this visual ZIP and replace the current visual examples. Unsaved examples will be lost.",
                "Load this visual ZIP and replace the current visual examples. Unsaved examples will be lost.",
                "載入此視覺 ZIP 並取代目前樣本。未儲存的樣本將遺失。", "載入此視覺 ZIP 並取代目前樣本。未儲存的樣本將遺失。",
                "加载此视觉 ZIP 并替换当前样本。未保存的样本将丢失。"),
            _ => tr(lang, "Export the current visual examples to a new ZIP. Existing files are not overwritten.",
                "Export the current visual examples to a new ZIP. Existing files are not overwritten.",
                "將目前視覺樣本匯出至新的 ZIP，不覆寫現有檔案。", "將目前視覺樣本匯出至新的 ZIP，不覆寫現有檔案。",
                "将当前视觉样本导出至新的 ZIP，不覆盖现有文件。"),
        };
        let title = Self::prompt_title(lang);
        let mut text = detail.to_string();
        if let Some([l, t, r, b]) = intent.bounds {
            text.push_str(&format!("\n{l},{t},{r},{b}"));
        }
        if intent.op == "visual-remove" {
            if let Some(row) = decimal(&intent.value).and_then(|i| self.examples.get(i as usize)) {
                let id = row["example_id"].as_u64().unwrap_or(0);
                let label = row["confirmed_label"].as_str().unwrap_or("");
                text.push_str(&format!("\n#{id} · {label}"));
            }
        } else if let Some(direction) = keyboard_direction(&intent.op) {
            text.push_str(&format!("\n{} · {}", intent.value, direction_text(lang, direction)));
        } else if !intent.value.is_empty() {
            text.push_str(&format!("\n{}", intent.value));
        }
        desk.set_prompt(title);
        desk.set_prompt_detail(text.into());
        desk.set_confirm_label(tr(lang, "Confirm", "Confirm", "確認", "確認", "确认"));
        desk.set_confirming(true);
        self.armed = Some(intent);
    }

    fn fail(&mut self, ui: &DeskWindow, export: bool) {
        self.set_notice(ui, if export { Notice::ExportFailed } else { Notice::Failed });
    }

    fn install(&mut self, ui: &DeskWindow, rows: Vec<Value>, labels: usize, ready: bool,
               dirty: bool) -> bool {
        let Some(revision) = self.revision.checked_add(1) else { return false };
        self.revision = revision;
        self.examples = rows;
        self.labels = labels;
        self.ready = ready;
        self.dirty = dirty;
        self.publish(ui, true);
        true
    }

    fn submit(&mut self, op: &str, params: Value, kind: JobKind) -> bool {
        if self.busy() { return false; }
        match self.worker.submit(op, params) {
            Ok(id) => {
                self.job = Some(Job { id, kind, revision: self.revision });
                true
            }
            Err(_) => { self.worker.cancel(); false }
        }
    }

    pub(super) fn handle(&mut self, ui: &DeskWindow, op: &str, value: &str, confirmed: bool,
                         frame: Option<&VisualFrame>) -> Option<Value> {
        if !op.starts_with("visual-") { return None; }
        self.sync_frame(ui, frame);
        let desk = ui.global::<Desk>();
        if desk.get_page() != 1 || self.busy() || desk.get_confirming() { return None; }
        if op == "visual-select" {
            if confirmed { return None; }
            let selection = self.current.as_ref().and_then(|f| select_bounds(value, f));
            if self.bounds != selection {
                self.cancel_own_prompt(ui);
                self.bounds = selection;
                self.bound = None;
                self.clear_notice(ui);
                self.publish(ui, false);
            }
            if selection.is_none() { self.set_notice(ui, self.action_error(op, value)); }
            return None;
        }
        if !self.valid_action(op, value) {
            if !confirmed {
                self.cancel_own_prompt(ui);
                self.set_notice(ui, self.action_error(op, value));
            }
            return None;
        }
        let intent = self.intent(op, value);
        if !confirmed {
            self.prompt(ui, intent);
            return None;
        }
        if self.armed.as_ref() != Some(&intent) { return None; }
        self.armed = None;
        match op {
            op if is_add(op) || op == "visual-read" => {
                let (Some(f), Some([l, t, r, b])) = (intent.frame.as_ref(), intent.bounds) else { return None };
                let params = json!({"frame": f.frame, "width": f.width, "height": f.height,
                    "bounds": [l, t, r, b], "confirmed": true});
                self.consumed = Some(f.clone());
                self.feature = Some(FeatureRequest { intent, deadline: Instant::now() + FRAME_LIFETIME });
                self.clear_notice(ui);
                self.publish(ui, false);
                Some(params)
            }
            "visual-bind" => {
                if let (Some(scope), Some(bounds)) = (self.scope.clone(), self.bounds) {
                    self.bound = Some((scope, bounds));
                    self.publish(ui, false);
                    self.set_notice(ui, Notice::Bound);
                }
                None
            }
            "visual-clear" => {
                self.bound = None;
                if self.install(ui, Vec::new(), 0, false, true) {
                    self.clear_notice(ui);
                } else { self.fail(ui, false); }
                None
            }
            "visual-remove" => {
                let Some(index) = decimal(value).map(|n| n as usize) else { return None };
                let Some(id) = self.examples.get(index).and_then(|row| row["example_id"].as_u64()) else { return None };
                let Some(expected) = expected_removal(&self.examples, index) else { return None };
                let params = json!({"examples": self.examples, "example_id": id, "confirmed": true});
                if !self.submit("visual_remove", params, JobKind::Remove { expected }) { self.fail(ui, false); }
                None
            }
            "visual-open" => {
                if !self.submit("visual_open", json!({"path": value, "confirmed": true}), JobKind::Open) {
                    self.fail(ui, false);
                }
                None
            }
            "visual-export" => {
                let params = json!({"path": value, "examples": self.examples, "confirmed": true});
                if !self.submit("visual_export", params, JobKind::Export) { self.fail(ui, true); }
                None
            }
            _ => None,
        }
    }

    // Called by the monitor only after it has rechecked the same displayed frame.
    pub(super) fn accept_feature(&mut self, ui: &DeskWindow, frame: &VisualFrame, result: Value) -> bool {
        let Some(request) = self.feature.as_ref() else { return false };
        if request.intent.frame.as_ref() != Some(frame) || self.current.as_ref() != Some(frame)
            || request.deadline <= Instant::now() || request.intent.revision != self.revision
            || request.intent.bounds != self.bounds || !valid_frame(frame) || ui.global::<Desk>().get_page() != 1
        { return false; }
        let Some(bounds) = self.bounds else { return false };
        let region = region_for(bounds, frame);
        let Some(returned_region) = result.get("region").and_then(read_region) else { return false };
        if !exact_keys(&result, &["frame", "feature", "region"])
            || result["frame"].as_u64() != Some(frame.frame) || !feature_ok(&result["feature"])
            || region.iter().zip(returned_region).any(|(a, b)| (a - b).abs() > 1e-12)
        { return false; }
        let Some(request) = self.feature.take() else { return false };
        let feature = result["feature"].clone();
        let params = if is_add(&request.intent.op) {
            let label = request.intent.value.clone();
            let params = add_params(&self.examples, &feature, region, &label, &request.intent.op);
            let kind = JobKind::Add { request, feature, region, label };
            if !self.submit("visual_add", params, kind) { self.fail(ui, false); return false; }
            return true;
        } else if request.intent.op == "visual-read" {
            read_params(&self.examples, &feature, region)
        } else { return false };
        if !self.submit("visual_recognize", params, JobKind::Read { request }) {
            self.fail(ui, false);
            return false;
        }
        true
    }

    fn add_result_matches(&self, rows: &[Value], feature: &Value, region: Region, label: &str, op: &str) -> bool {
        if rows.len() != self.examples.len() + 1 || rows[..self.examples.len()] != self.examples[..] {
            return false;
        }
        let row = &rows[self.examples.len()];
        let id = row["example_id"].as_u64().unwrap_or(0);
        let segment = row["segment_id"].as_u64().unwrap_or(0);
        let label_id = row["label_id"].as_u64().unwrap_or(0);
        let max_id = self.examples.iter().filter_map(|r| r["example_id"].as_u64()).max().unwrap_or(0);
        let max_segment = self.examples.iter().filter_map(|r| r["segment_id"].as_u64()).max().unwrap_or(0);
        let max_label = self.examples.iter().filter_map(|r| r["label_id"].as_u64()).max().unwrap_or(0);
        let old_label = self.examples.iter().find(|r| r["confirmed_label"].as_str() == Some(label))
            .and_then(|r| r["label_id"].as_u64());
        id > max_id && segment > max_segment && row["relative_time_ms"].as_u64() == Some(0)
            && add_action_matches(row, op) && row["confirmed_label"].as_str() == Some(label) && &row["feature"] == feature
            && old_label.map_or(label_id > max_label, |n| label_id == n)
            && read_region(&row["normalized_region"]).is_some_and(|r|
                r.iter().zip(region).all(|(a, b)| (a - b).abs() <= 1e-12))
    }

    fn examples_reply(result: &Value) -> Option<(Vec<Value>, usize, bool)> {
        if !exact_keys(result, &["examples", "count", "labels", "ready"]) { return None; }
        let (rows, labels, can_fit) = examples_info(&result["examples"])?;
        if uint(&result["count"], 0, MAX_EXAMPLES as u64)? != rows.len() as u64
            || uint(&result["labels"], 0, MAX_EXAMPLES as u64)? != labels as u64 { return None; }
        let ready = result["ready"].as_bool()?;
        if ready && !can_fit { return None; }
        Some((rows, labels, ready))
    }

    fn finish(&mut self, ui: &DeskWindow, job: Job, result: Value) -> bool {
        match job.kind {
            JobKind::Add { request, feature, region, label } => {
                let Some((rows, labels, ready)) = Self::examples_reply(&result) else { return false };
                if !self.add_result_matches(&rows, &feature, region, &label, &request.intent.op) { return false; }
                let (Some(frame), Some(bounds)) = (request.intent.frame, request.intent.bounds) else { return false };
                if !self.install(ui, rows, labels, ready, true) { return false; }
                self.bound = Some((Scope::from(&frame), bounds));
                self.publish(ui, false);
                self.set_notice(ui, Notice::Added);
                true
            }
            JobKind::Read { .. } => {
                let Some(notice) = recognition_notice(&result, &self.examples) else { return false };
                self.set_notice(ui, notice);
                true
            }
            JobKind::Remove { expected } => {
                let Some((rows, labels, ready)) = Self::examples_reply(&result) else { return false };
                if rows != expected || !self.install(ui, rows, labels, ready, true) { return false; }
                if self.examples.is_empty() { self.bound = None; }
                self.publish(ui, false);
                self.clear_notice(ui);
                true
            }
            JobKind::Open => {
                let Some((rows, labels, ready)) = Self::examples_reply(&result) else { return false };
                if rows.is_empty() || !self.install(ui, rows, labels, ready, false) { return false; }
                self.bound = None;
                self.publish(ui, false);
                self.set_notice(ui, Notice::Loaded);
                true
            }
            JobKind::Export => {
                if !exact_keys(&result, &["bytes", "sha256"]) || uint(&result["bytes"], 1, u64::MAX).is_none() {
                    return false;
                }
                let Some(hash) = result["sha256"].as_str() else { return false };
                if hash.len() != 64 || !hash.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)) {
                    return false;
                }
                self.dirty = false;
                self.publish(ui, false);
                self.set_notice(ui, Notice::Exported);
                true
            }
        }
    }

    pub(super) fn tick(&mut self, ui: &DeskWindow, frame: Option<&VisualFrame>) {
        if ui.global::<Desk>().get_page() != 1 {
            if self.busy() || self.current.is_some() || self.scope.is_some() || self.armed.is_some() {
                self.invalidate(ui);
            }
            return;
        }
        self.sync_frame(ui, frame);
        if !ui.global::<Desk>().get_confirming() { self.armed = None; }
        let expired = self.feature.as_ref().is_some_and(|r| r.deadline <= Instant::now())
            || self.job.as_ref().and_then(|j| j.kind.frame_request())
                .is_some_and(|r| r.deadline <= Instant::now());
        if expired {
            self.feature = None;
            self.job = None;
            self.worker.cancel();
            self.set_notice(ui, Notice::SourceExpired);
            return;
        }
        let Some(reply) = self.worker.poll() else { return };
        // The completed request no longer owns the engine. Reap it off the UI thread.
        self.worker.close();
        self.worker = Worker::default();
        let Some(job) = self.job.take() else { self.fail(ui, false); return };
        let export = matches!(&job.kind, JobKind::Export);
        let current = job.kind.frame_request().map_or(true, |r|
            r.deadline > Instant::now() && r.intent.frame.as_ref() == self.current.as_ref()
                && r.intent.bounds == self.bounds);
        if reply.id != job.id || job.revision != self.revision || !current || ui.global::<Desk>().get_page() != 1 {
            self.fail(ui, export);
            return;
        }
        let success = match reply.result {
            Ok(result) => self.finish(ui, job, result),
            Err(_) => false,
        };
        if !success { self.fail(ui, export); }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn frame() -> VisualFrame {
        VisualFrame { generation: 2, frame: 3, serial: 4, width: 320, height: 180,
            masks: vec![[100, 20, 120, 60]] }
    }

    fn feature() -> Value {
        json!({"schema": FEATURE_SCHEMA, "luma_grid": vec![128; 384],
            "chroma_grid": vec![64; 48], "aspect_ratio_milli": 1000,
            "mean_luminance_q255": 128, "contrast_q255": 50, "pillow_version": null})
    }

    fn row(id: u64, label_id: u64, label: &str) -> Value {
        json!({"schema": EXAMPLE_SCHEMA, "example_id": id, "feature": feature(),
            "label_id": label_id, "confirmed_label": label, "relative_time_ms": 0,
            "segment_id": id, "action": null, "normalized_region": [0.1, 0.1, 0.3, 0.3],
            "input_source": "no_action"})
    }

    #[test]
    fn bounds_are_half_open_and_never_overlap_masks() {
        let f = frame();
        assert_eq!(select_bounds("20,20,100,60", &f), Some([20, 20, 100, 60]));
        assert!(select_bounds("20,20,101,60", &f).is_none());
        assert!(select_bounds("100,20,120,60", &f).is_none());
        assert!(select_bounds("0,0,15,20", &f).is_none());
        assert!(select_bounds("0,0,321,20", &f).is_none());
        assert!(select_bounds("00,0,20,20", &f).is_none());
        assert!(select_bounds("0,0,20,20,1", &f).is_none());
        let mut bad = f.clone();
        bad.masks.push([0, 0, 321, 2]);
        assert!(!valid_frame(&bad));
        bad = f;
        bad.width = 961;
        assert!(!valid_frame(&bad));
    }

    #[test]
    fn normalized_coordinates_match_python_six_decimal_rounding() {
        let mut f = frame();
        f.width = 96;
        f.height = 96;
        assert_eq!(region_for([8, 8, 24, 24], &f), [0.083333, 0.083333, 0.25, 0.25]);
        // These ratios are exact binary64 halfway cases; the even digit wins.
        f.width = 128;
        f.height = 128;
        assert_eq!(region_for([1, 3, 17, 19], &f), [0.007812, 0.023438, 0.132812, 0.148438]);
    }

    #[test]
    fn regions_require_the_same_anchor_and_finite_coordinates() {
        let r = [0.1, 0.1, 0.3, 0.3];
        assert!(region_matches(r, [0.11, 0.1, 0.31, 0.3]));
        assert!(!region_matches(r, [0.13, 0.1, 0.33, 0.3]));
        assert!(!region_matches(r, [f64::NAN, 0.1, 0.3, 0.3]));
        assert!(!region_matches([0.1, 0.1, 0.11, 0.2], [0.104, 0.1, 0.114, 0.2]));
    }

    #[test]
    fn examples_need_two_independent_rows_per_label() {
        let rows = vec![row(1, 1, "Ready"), row(2, 1, "Ready"),
            row(3, 2, "Waiting"), row(4, 2, "Waiting")];
        assert!(!examples_info(&json!(&rows[..3])).unwrap().2);
        let (_, labels, ready) = examples_info(&json!(rows)).unwrap();
        assert_eq!(labels, 2);
        assert!(ready);
    }

    #[test]
    fn rejects_mixed_identity_actions_and_invalid_features() {
        let base = vec![row(1, 1, "Ready"), row(2, 1, "Ready")];
        let mut rows = base.clone();
        rows[1]["example_id"] = json!(1);
        assert!(examples_info(&json!(rows)).is_none());
        rows = base.clone();
        rows[1]["confirmed_label"] = json!("Other");
        assert!(examples_info(&json!(rows)).is_none());
        rows = base.clone();
        rows[1]["input_source"] = json!("keyboard");
        assert!(examples_info(&json!(rows)).is_none());
        rows = base.clone();
        rows[1]["action"] = json!(0);
        assert!(examples_info(&json!(rows)).is_none());
        rows = base.clone();
        rows[1]["feature"]["luma_grid"][0] = json!(true);
        assert!(examples_info(&json!(rows)).is_none());
        rows = base.clone();
        rows[1]["normalized_region"] = json!([0.4, 0.1, 0.6, 0.3]);
        assert!(examples_info(&json!(rows)).is_none());
        rows = base;
        rows[1]["segment_id"] = json!(1);
        assert!(examples_info(&json!(rows)).is_none());
    }

    #[test]
    fn removal_rebases_only_the_affected_segment() {
        let mut rows = vec![row(1, 1, "Ready"), row(2, 1, "Ready"),
            row(3, 1, "Ready"), row(4, 2, "Waiting")];
        rows[1]["segment_id"] = json!(1);
        rows[1]["relative_time_ms"] = json!(50);
        rows[2]["segment_id"] = json!(1);
        rows[2]["relative_time_ms"] = json!(100);
        let removed = expected_removal(&rows, 0).unwrap();
        assert_eq!(removed[0]["relative_time_ms"], json!(0));
        assert_eq!(removed[1]["relative_time_ms"], json!(50));
        assert_eq!(removed[2], rows[3]);
        let middle = expected_removal(&rows, 1).unwrap();
        assert_eq!(middle[0], rows[0]);
        assert_eq!(middle[1], rows[2]);
        assert!(expected_removal(&rows, 4).is_none());
    }

    #[test]
    fn guidance_counts_each_label_and_bounds_long_lists() {
        let rows = vec![row(1, 1, "Ready"), row(2, 1, "Ready"), row(3, 2, "等待")];
        assert_eq!(sample_counts(&rows), vec![(String::from("Ready"), 2), (String::from("等待"), 1)]);
        let text = needed_text(3, &rows).to_string();
        assert!(text.contains("Ready: 2 (+0)"));
        assert!(text.contains("等待: 1 (+1)"));
        assert!(text.contains("達到最低筆數不代表辨識可靠"));
        let empty = needed_text(0, &[]).to_string();
        assert!(empty.contains("Additional labels needed (2 examples each): 2"));
        let many: Vec<_> = (1..=6).map(|id| row(id, id, &format!("Label {id}"))).collect();
        let text = needed_text(0, &many).to_string();
        assert!(text.contains("Other labels: 2 (+2)"));
        assert!(!text.contains("Label 6"));
    }

    #[test]
    fn guidance_keeps_user_labels_and_distinguishes_errors() {
        let notice = Notice::Supported { label: "等待 A".into(), support: 3 };
        for lang in 0..5 {
            let text = notice_text(lang, &notice).to_string();
            assert!(text.contains("等待 A"));
            assert!(text.ends_with('3'));
            assert_ne!(notice_text(lang, &Notice::LabelFormat), notice_text(lang, &Notice::PathRestricted));
            assert_ne!(notice_text(lang, &Notice::AnchorMismatch), notice_text(lang, &Notice::SourceExpired));
        }
        let project = VisualProject::default();
        assert_eq!(project.action_error("visual-add", ""), Notice::LabelFormat);
        assert_eq!(project.action_error("visual-export", "../bad.zip"), Notice::PathRestricted);
        assert_eq!(project.action_error("visual-read", ""), Notice::NeedSamples);
    }

    #[test]
    fn keyboard_examples_require_exact_source_and_signed_numeric_action() {
        let plain = row(1, 1, "Ready");
        let mut key = row(2, 1, "Ready");
        key["input_source"] = json!("keyboard");
        key["action"] = json!(-1.0);
        assert!(examples_info(&json!([plain.clone(), key.clone()])).is_some());
        assert!(add_action_matches(&plain, "visual-add"));
        assert!(!add_action_matches(&key, "visual-add"));
        assert!(add_action_matches(&key, "visual-key-left"));
        assert!(!add_action_matches(&key, "visual-key-right"));
        for bad in [json!(true), json!(false), json!(0), json!(0.5), json!(null), json!("1")] {
            let mut invalid = key.clone();
            invalid["action"] = bad;
            assert!(examples_info(&json!([invalid.clone()])).is_none());
            assert!(!add_action_matches(&invalid, "visual-key-left"));
        }
        let mut invalid = key;
        invalid["input_source"] = json!("mouse");
        assert!(examples_info(&json!([invalid])).is_none());
    }

    #[test]
    fn keyboard_list_keeps_labels_and_distinguishes_counts() {
        let mut key = row(1, 1, "Ready");
        key["input_source"] = json!("keyboard");
        key["action"] = json!(-1.0);
        let mut second = row(2, 1, "Ready");
        second["input_source"] = json!("keyboard");
        second["action"] = json!(1.0);
        let rows = vec![key.clone(), second, row(3, 1, "Ready")];
        for lang in 0..5 {
            let name = example_name(lang, &key, &rows).to_string();
            assert!(name.contains("Ready") && name.contains("3") && name.ends_with('1'));
            let notice = Notice::KeyboardSupported { label: "Ready".into(), support: 3,
                direction: Some((-1, 2)) };
            let text = notice_text(lang, &notice).to_string();
            assert!(text.contains("Ready") && text.contains('3') && text.ends_with("(2)"));
        }
        assert_eq!(example_name(0, &rows[2], &rows).to_string(), "#3 · Ready");
    }

    #[test]
    fn keyboard_payloads_do_not_change_legacy_requests() {
        let rows = vec![row(1, 1, "Ready")];
        let feature = feature();
        let region = [0.1, 0.1, 0.3, 0.3];
        let plain = add_params(&rows, &feature, region, "Ready", "visual-add");
        assert!(exact_keys(&plain, &["examples", "feature", "region", "label", "confirmed"]));
        assert!(read_params(&rows, &feature, region).get("action_source").is_none());
        for (op, direction) in [("visual-key-left", -1), ("visual-key-right", 1)] {
            let params = add_params(&rows, &feature, region, "Ready", op);
            assert_eq!(params["input_source"], json!("keyboard"));
            assert_eq!(params["action"].as_i64(), Some(direction));
            assert!(exact_keys(&params, &["examples", "feature", "region", "label",
                "confirmed", "input_source", "action"]));
        }
        let mut mixed = rows;
        let mut key = row(2, 1, "Ready");
        key["input_source"] = json!("keyboard");
        key["action"] = json!(1.0);
        mixed.push(key);
        assert_eq!(read_params(&mixed, &feature, region)["action_source"], json!("keyboard"));
    }

    #[test]
    fn keyboard_read_checks_label_and_direction_support_separately() {
        let mut rows = vec![row(1, 1, "Ready"), row(2, 1, "Ready"),
            row(3, 1, "Ready"), row(4, 2, "Waiting"), row(5, 2, "Waiting")];
        for row in &mut rows[..2] {
            row["input_source"] = json!("keyboard");
            row["action"] = json!(-1.0);
        }
        let good = json!({"status":"supported", "label":"Ready", "support":3,
            "direction":-1, "direction_support":2});
        assert_eq!(recognition_notice(&good, &rows), Some(Notice::KeyboardSupported {
            label: "Ready".into(), support: 3, direction: Some((-1, 2))
        }));
        for (key, value) in [("direction", json!(true)), ("direction", json!(-1.0)),
            ("direction", json!(1)), ("direction", json!(0)), ("direction_support", json!(3)),
            ("direction_support", json!(true)), ("direction_support", json!(1)),
            ("support", json!(1)), ("label", json!("Waiting"))] {
            let mut bad = good.clone();
            bad[key] = value;
            assert!(recognition_notice(&bad, &rows).is_none(), "{key}");
        }
        let abstain = json!({"status":"supported", "label":"Ready", "support":3,
            "direction":null, "direction_support":0});
        assert!(recognition_notice(&abstain, &rows).is_some());
        let unknown = json!({"status":"unknown", "label":"", "support":0,
            "direction":null, "direction_support":0});
        assert_eq!(recognition_notice(&unknown, &rows), Some(Notice::Unknown));
        assert!(recognition_notice(&json!({"status":"supported", "label":"Ready", "support":3}), &rows).is_none());
        assert!(recognition_notice(&good, &rows[2..]).is_none());
    }

    #[test]
    fn keyboard_intents_share_all_frame_and_label_guards() {
        let mut project = VisualProject::default();
        project.current = Some(frame());
        project.bounds = Some([20, 20, 80, 60]);
        let intent = project.intent("visual-key-left", "Ready");
        assert!(project.valid_action("visual-key-left", "Ready"));
        assert!(project.valid_action("visual-key-right", "Ready"));
        assert_ne!(intent.op, project.intent("visual-key-right", "Ready").op);
        assert!(!project.valid_action("visual-key-left", " Ready"));
        project.consumed = project.current.clone();
        assert!(!project.valid_action("visual-key-left", "Ready"));
        project.consumed = None;
        project.bounds = Some([100, 20, 120, 60]);
        assert!(!project.valid_action("visual-key-right", "Ready"));
        project.bounds = Some([20, 20, 80, 60]);
        project.revision += 1;
        assert!(intent != project.intent("visual-key-left", "Ready"));
    }

    #[test]
    fn intent_binds_frame_selection_and_revision() {
        let mut project = VisualProject::default();
        project.current = Some(frame());
        project.bounds = Some([20, 20, 80, 60]);
        let first = project.intent("visual-add", "Ready");
        assert!(project.valid_action("visual-add", "Ready"));
        assert!(!project.valid_action("visual-read", ""));
        project.current.as_mut().unwrap().serial += 1;
        assert!(first != project.intent("visual-add", "Ready"));
        project.current.as_mut().unwrap().serial -= 1;
        project.revision += 1;
        assert!(first != project.intent("visual-add", "Ready"));
        assert!(!label_ok(" Ready"));
        assert!(!label_ok("Ready\nOther"));
    }
}
