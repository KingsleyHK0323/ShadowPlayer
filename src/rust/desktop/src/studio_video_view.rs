// OpenAI-Codex_AnnotationMsgAX
// OpenAI-Codex_RecheckHostAH
// OpenAI-Codex_VideoLocaleAG
// OpenAI-Codex_MomentPreviewAF
//! OpenAI-Codex_SceneCueHostZ
//! OpenAI-Codex_AreaHostAI
//! OpenAI-Codex_MomentHostX
//! OpenAI-Codex_TraceViewAN
//! OpenAI-Codex_TraceHostAZ
//! OpenAI-Codex_InventoryHostY
//! Strict local video view and Slint projection.
//! OpenAI-Codex_VideoHost52
//! OpenAI-Codex_BatchHost52
//! OpenAI-Codex_PlayerHostU
//! OpenAI-Codex_HostOnlyU
//! OpenAI-Codex_RecoveryHostV
//! OpenAI-Codex_EvidenceHostW

use crate::{Desk, DeskWindow, Studio, VideoClip, VideoEntry, VideoStorageItem};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use slint::ComponentHandle;
use std::collections::BTreeMap;

#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize)]
pub(super) struct Edits {
    pub video_path: String, pub clip_start: String, pub clip_end: String,
    pub region_left: String, pub region_top: String, pub region_right: String, pub region_bottom: String,
    pub mask_left: String, pub mask_top: String, pub mask_right: String, pub mask_bottom: String,
    pub annotation_time: String, pub annotation_input_time: String, pub annotation_label: String, pub annotation_value: String,
    pub configuration_name: String, pub configuration_value: String, pub catalog_query: String,
    pub sync_source_clip: String, pub sync_target_clip: String, pub sync_source_time: String,
    pub sync_target_time: String, pub transfer_path: String,
}

impl Edits {
    pub fn read(ui: &DeskWindow) -> Self {
        let s = ui.global::<Studio>();
        Self {
            video_path: s.get_v_video_path().to_string(), clip_start: s.get_v_clip_start().to_string(),
            clip_end: s.get_v_clip_end().to_string(), region_left: s.get_v_region_left().to_string(),
            region_top: s.get_v_region_top().to_string(), region_right: s.get_v_region_right().to_string(),
            region_bottom: s.get_v_region_bottom().to_string(), mask_left: s.get_v_mask_left().to_string(),
            mask_top: s.get_v_mask_top().to_string(), mask_right: s.get_v_mask_right().to_string(),
            mask_bottom: s.get_v_mask_bottom().to_string(), annotation_time: s.get_v_annotation_time().to_string(),
            annotation_input_time: s.get_v_annotation_input_time().to_string(),
            annotation_label: s.get_v_annotation_label().to_string(), annotation_value: s.get_v_annotation_value().to_string(),
            configuration_name: s.get_v_configuration_name().to_string(),
            configuration_value: s.get_v_configuration_value().to_string(), catalog_query: s.get_v_catalog_query().to_string(),
            sync_source_clip: s.get_v_sync_source_clip().to_string(), sync_target_clip: s.get_v_sync_target_clip().to_string(),
            sync_source_time: s.get_v_sync_source_time().to_string(), sync_target_time: s.get_v_sync_target_time().to_string(),
            transfer_path: s.get_v_transfer_path().to_string(),
        }
    }

    pub fn clear(ui: &DeskWindow) {
        let s = ui.global::<Studio>();
        s.set_v_video_path("".into()); s.set_v_clip_start("".into()); s.set_v_clip_end("".into());
        s.set_v_region_left("".into()); s.set_v_region_top("".into()); s.set_v_region_right("".into()); s.set_v_region_bottom("".into());
        s.set_v_mask_left("".into()); s.set_v_mask_top("".into()); s.set_v_mask_right("".into()); s.set_v_mask_bottom("".into());
        s.set_v_annotation_time("".into()); s.set_v_annotation_input_time("".into()); s.set_v_annotation_label("".into()); s.set_v_annotation_value("".into());
        s.set_v_configuration_name("".into()); s.set_v_configuration_value("".into()); s.set_v_catalog_query("".into());
        s.set_v_sync_source_clip("".into()); s.set_v_sync_target_clip("".into());
        s.set_v_sync_source_time("".into()); s.set_v_sync_target_time("".into()); s.set_v_transfer_path("".into());
    }
}

pub(super) fn language(ui: &DeskWindow) -> &'static str {
    match ui.global::<Desk>().get_lang() { 1 => "en-GB", 2 => "zh-HK", 3 => "zh-TW", 4 => "zh-CN", _ => "en-US" }
}

#[derive(Clone, Debug, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub(super) struct Clip {
    pub title: String, pub path: String, pub start: String, pub end: String, pub status: String,
}

// Image measurements never establish an input label.
#[derive(Clone, Debug, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub(super) struct Moment {
    pub frame_ms: u64, pub start_ms: u64, pub end_ms: u64, pub change_milli: u16,
    #[serde(deserialize_with = "required_i32")] pub dx: Option<i32>,
    #[serde(deserialize_with = "required_i32")] pub dy: Option<i32>,
}

fn required_i32<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<i32>, D::Error> {
    Option::<i32>::deserialize(d)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum LocalCue {
    NoHistory, Unknown, Estimate(super::video_features::RegionCue),
    Patches(Option<super::video_features::RegionCue>, super::video_features::PatchCues),
    Trace(Option<super::video_features::RegionCue>, super::video_features::PatchCues, super::video_features::CenterTrace),
}

// OpenAI-Codex_TraceHostAZ: Match the trace origin to the selector's localized names.
fn trace_direction(lang: i32, anchor: u8) -> Option<slint::SharedString> {
    let (us, gb, zh) = match anchor {
        0 => ("Top left", "Top left", "左上"),
        1 => ("Top", "Top", "上方"),
        2 => ("Top right", "Top right", "右上"),
        3 => ("Left", "Left", "左方"),
        4 => ("Center", "Centre", "中央"),
        5 => ("Right", "Right", "右方"),
        6 => ("Bottom left", "Bottom left", "左下"),
        7 => ("Bottom", "Bottom", "下方"),
        8 => ("Bottom right", "Bottom right", "右下"),
        _ => return None,
    };
    Some(crate::messages::tr(lang, us, gb, zh, zh, zh))
}

impl Moment {
    pub fn valid_for(&self, start: u64, end: u64) -> bool {
        let window = (self.frame_ms.saturating_sub(1000).max(start),
            self.frame_ms.saturating_add(1001).min(end));
        start <= self.start_ms && self.start_ms <= self.frame_ms && self.frame_ms < self.end_ms
            && self.end_ms <= end && self.change_milli <= 1000
            && ((self.start_ms, self.end_ms) == window
                || (self.start_ms == self.frame_ms && self.end_ms == self.frame_ms.saturating_add(1)))
            && match (self.dx, self.dy) {
                (None, None) => true,
                (Some(x), Some(y)) => (-65535..=65535).contains(&x) && (-65535..=65535).contains(&y),
                _ => false,
            }
    }

    fn row(&self, lang: i32, cue: LocalCue) -> VideoEntry {
        let label = crate::messages::tr(lang, "Image change", "Image change", "畫面變化", "畫面變化", "画面变化");
        let movement = match (self.dx, self.dy) {
            (Some(x), Some(y)) => {
                let horizontal = crate::messages::tr(lang, "Estimated image-wide horizontal displacement",
                    "Estimated image-wide horizontal displacement", "畫面整體估算水平位移",
                    "畫面整體估算水平位移", "画面整体估算水平位移");
                let vertical = crate::messages::tr(lang, "Estimated image-wide vertical displacement",
                    "Estimated image-wide vertical displacement", "畫面整體估算垂直位移",
                    "畫面整體估算垂直位移", "画面整体估算垂直位移");
                let unit = crate::messages::tr(lang, "pixels", "pixels", "像素", "像素", "像素");
                format!("{horizontal}: {x:+} {unit} · {vertical}: {y:+} {unit}")
            }
            _ => crate::messages::tr(lang, "Image-wide displacement cannot be estimated",
                "Image-wide displacement cannot be estimated", "無法估算畫面整體位移",
                "無法估算畫面整體位移", "无法估算画面整体位移").to_string(),
        };
        let window = crate::messages::tr(lang, "Annotation window", "Annotation window",
            "可標註時間窗", "可標註時間窗", "可标注时间窗");
        let central = crate::messages::tr(lang, "Central region estimate", "Central region estimate",
            "中央區域估計", "中央區域估算", "中央区域估计");
        let unavailable = crate::messages::tr(lang, "Central region cannot be confirmed",
            "Central region cannot be confirmed", "無法確認中央區域", "無法確認中央區域", "无法确认中央区域");
        let horizontal = crate::messages::tr(lang, "Horizontal", "Horizontal", "水平", "水平", "水平");
        let vertical = crate::messages::tr(lang, "Vertical", "Vertical", "垂直", "垂直", "垂直");
        let unit = crate::messages::tr(lang, "pixels", "pixels", "像素", "像素", "像素");
        let disclaimer = crate::messages::tr(lang,
            "Local image estimate only. It does not identify a person or object.",
            "Local image estimate only. It does not identify a person or object.",
            "僅為局部畫面估計，無法識別人物或物件。",
            "僅為局部畫面估算，無法識別人物或物件。",
            "仅为局部画面估计，无法识别人物或物体。");
        let (cue, patches, trace) = match cue {
            LocalCue::Trace(central, patches, trace) =>
                (central.map_or(LocalCue::Unknown, LocalCue::Estimate), patches, Some(trace)),
            LocalCue::Patches(central, patches) =>
                (central.map_or(LocalCue::Unknown, LocalCue::Estimate), patches, None),
            cue => (cue, super::video_features::PatchCues::default(), None),
        };
        let local = match cue {
            LocalCue::Patches(..) | LocalCue::Trace(..) | LocalCue::NoHistory => String::new(),
            LocalCue::Unknown => format!(" · {unavailable}"),
            LocalCue::Estimate(c) => match self.frame_ms.checked_sub(c.elapsed_ms) {
                Some(start) if start < self.frame_ms && c.elapsed_ms <= 250
                    && (1..=1000).contains(&c.change_milli) && (c.dx_px != 0 || c.dy_px != 0) =>
                    format!(" · {central} {start}→{} ms · {horizontal}: {:+} {unit} · {vertical}: {:+} {unit} · {label}: {} / 1000 · {disclaimer}",
                        self.frame_ms, c.dx_px, c.dy_px, c.change_milli),
                _ => format!(" · {unavailable}"),
            },
        };
        let mut patch_text = String::new();
        let patch_label = crate::messages::tr(lang, "Local patch estimate", "Local patch estimate",
            "局部區塊估計", "局部區塊估算", "局部区块估计");
        let grid_label = crate::messages::tr(lang, "Grid top-left (0-based)", "Grid top-left (0-based)",
            "格子左上位置（從 0 起）", "格子左上位置（由 0 起）", "格子左上位置（从 0 起）");
        for patch in patches.0.iter().flatten() {
            let c = patch.motion;
            let Some(start) = self.frame_ms.checked_sub(c.elapsed_ms) else { continue; };
            if patch.grid_x > 12 || patch.grid_y > 12 || !(1..=250).contains(&c.elapsed_ms)
                || !(1..=1000).contains(&c.change_milli) || (c.dx_px == 0 && c.dy_px == 0) { continue; }
            patch_text.push_str(&format!(" · {patch_label} · {grid_label}: ({}, {}) · {start}→{} ms · {horizontal}: {:+} {unit} · {vertical}: {:+} {unit} · {label}: {} / 1000 · {disclaimer}",
                patch.grid_x, patch.grid_y, self.frame_ms, c.dx_px, c.dy_px, c.change_milli));
        }
        // OpenAI-Codex_TraceViewAN: Crop and step geometry are checked by the sampler.
        let mut trace_text = String::new();
        if let Some(t) = trace {
            let elapsed = t.at_ms.checked_sub(t.first_ms);
            let steps = u64::from(t.frames.saturating_sub(1));
            if t.at_ms == self.frame_ms && (3..=18000).contains(&t.frames)
                && elapsed.is_some_and(|d| (steps..=steps * 250).contains(&d))
            {
                // OpenAI-Codex_TraceHostAZ: Render the verified origin, never the current selector.
                if let (Some((grid_x, grid_y)), Some(direction)) = (
                    super::video_features::trace_anchor_position(t.anchor), trace_direction(lang, t.anchor),
                ) {
                    let title = crate::messages::tr(lang, "Texture movement estimate", "Texture movement estimate",
                        "紋理移動估計", "紋理移動估算", "纹理移动估计");
                    let origin = crate::messages::tr(lang, "Start grid (0-based)", "Start grid (0-based)",
                        "起點格子（從 0 起）", "起點格子（由 0 起）", "起点格子（从 0 起）");
                    let frames = crate::messages::tr(lang, "frames", "frames", "幀", "格", "帧");
                    let axes = crate::messages::tr(lang, "right/down positive", "right/down positive",
                        "向右／下為正", "向右／下為正", "向右／下为正");
                    trace_text = format!(" · {title} · {direction} · {origin}: ({grid_x}, {grid_y}) · {}→{} ms · {} {frames} · dx {:+} / dy {:+} {unit} ({axes}) · {disclaimer}",
                        t.first_ms, t.at_ms, t.frames, t.dx_px, t.dy_px);
                }
            }
        }

        VideoEntry { title: self.frame_ms.to_string().into(),
            detail: format!("{label}: {} / 1000 · {movement}{local}{patch_text}{trace_text}", self.change_milli).into(),
            status: format!("{window}: {}–{} ms", self.start_ms, self.end_ms - 1).into() }
    }
}

// OpenAI-Codex_SyncViewAL: Display-only projection of stored time mappings.
#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub(super) enum SyncKind { Estimate, Conflict, Invalid, ReadOnly }

#[derive(Clone, Debug, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub(super) struct SyncProjection {
    pub id: String, pub source: String, pub target: String, pub kind: SyncKind,
    #[serde(deserialize_with = "required_sync_option")] pub anchors: Option<[u64; 2]>,
    #[serde(deserialize_with = "required_sync_option")] pub interval: Option<[u64; 2]>,
    #[serde(deserialize_with = "required_sync_option")] pub frame: Option<u64>,
}

fn required_sync_option<'de, D, T>(d: D) -> Result<Option<T>, D::Error>
where D: serde::Deserializer<'de>, T: Deserialize<'de> {
    Option::<T>::deserialize(d)
}

fn sync_projection_field<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<Vec<SyncProjection>>, D::Error> {
    Vec::<SyncProjection>::deserialize(d).map(Some)
}

pub(super) fn sync_id(id: &str) -> bool {
    let b = id.as_bytes();
    (1..=96).contains(&b.len()) && b[0].is_ascii_alphanumeric()
        && b.iter().all(|c| c.is_ascii_alphanumeric() || *c == b'_' || *c == b'-')
}

#[cfg(test)]
mod sync_wire_tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn projection_requires_all_exact_typed_fields() {
        let row = json!({"id":"legacy_1","source":"a".repeat(32),"target":"b".repeat(32),
            "kind":"estimate","anchors":[10,20],"interval":[0,100],"frame":null});
        assert!(serde_json::from_value::<SyncProjection>(row.clone()).is_ok());
        for key in ["id", "source", "target", "kind", "anchors", "interval", "frame"] {
            let mut bad = row.clone();
            bad.as_object_mut().unwrap().remove(key);
            assert!(serde_json::from_value::<SyncProjection>(bad).is_err());
        }
        for (key, value) in [("frame", json!(true)), ("anchors", json!([1.0,2])),
            ("kind", json!("unknown")), ("interval", json!([0,1,2])), ("extra", json!(0))] {
            let mut bad = row.clone(); bad[key] = value;
            assert!(serde_json::from_value::<SyncProjection>(bad).is_err());
        }
        assert!(sync_id("legacy_1") && sync_id("A-9"));
        assert!(!sync_id("../bad") && !sync_id("") && !sync_id(&"x".repeat(97)));
    }
}
fn sync_number(s: &str) -> Option<u64> {
    let n = s.parse::<u64>().ok()?;
    (n <= i64::MAX as u64 && n.to_string() == s).then_some(n)
}

fn sync_word(lang: i32, key: &str) -> &'static str {
    let words = match key {
        "source" => ["Source", "Source", "來源", "來源", "来源"],
        "target" => ["Target", "Target", "目標", "目標", "目标"],
        "anchor" => ["anchor", "anchor", "錨點", "錨點", "锚点"],
        "offset" => ["offset", "offset", "時間差", "時間差", "时间差"],
        "range" => ["range", "range", "區間", "區間", "区间"],
        "read_only" => ["Read-only · invalid time mapping. Correct the stored data before editing.",
            "Read-only · invalid time mapping. Correct the stored data before editing.",
            "唯讀 · 時間對映無效。修正已儲存資料後才能編輯。",
            "唯讀 · 時間對映無效。修正已儲存資料後才能編輯。",
            "只读 · 时间映射无效。修正已保存的数据后才能编辑。"],
        "frame" => ["Selected frame estimate (unverified)", "Selected frame estimate (unverified)",
            "已選影格估算（未核實）", "已選影格估算（未核實）", "所选帧估算（未核实）"],
        "estimate" => ["Estimated, unverified · start included, end excluded",
            "Estimated, unverified · start included, end excluded", "估算、未核實 · 包含起點，不含終點",
            "估算、未核實 · 包含起點，不含終點", "估算、未核实 · 包含起点，不含终点"],
        "conflict" => ["Unavailable · conflicting offsets", "Unavailable · conflicting offsets",
            "無法估算 · 時間差互相衝突", "無法估算 · 時間差互相衝突", "无法估算 · 时间差互相冲突"],
        _ => ["Unavailable · invalid anchor or interval", "Unavailable · invalid anchor or interval",
            "無法估算 · 錨點或區間無效", "無法估算 · 錨點或區間無效", "无法估算 · 锚点或区间无效"],
    };
    words[usize::try_from(lang).ok().filter(|i| *i < 5).unwrap_or(0)]
}

#[derive(Clone, Debug, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub(super) struct Entry { pub title: String, pub detail: String, pub status: String }

// A receipt stays in the host. Only the description and capabilities reach the UI.
#[derive(Clone, Debug, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub(super) struct SelectedEvidence {
    pub proposal_id: String, pub clip_id: String, pub receipt: String, pub description: String,
    pub can_confirm: bool, pub can_correct: bool,
}

impl SelectedEvidence {
    fn valid(&self) -> bool {
        hex(&self.proposal_id, 32) && hex(&self.clip_id, 32) && hex(&self.receipt, 64)
            && !self.description.is_empty() && self.description.chars().count() <= 4096
            && self.description.chars().all(|c| c == '\n' || !c.is_control())
            && (!self.can_correct || self.can_confirm)
    }
}

fn required_evidence<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<SelectedEvidence>, D::Error> {
    Option::<SelectedEvidence>::deserialize(d)
}

#[cfg(test)]
mod selected_evidence_tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn evidence_requires_exact_ids_receipt_and_bounded_description() {
        let base = json!({"proposal_id":"a".repeat(32),"clip_id":"b".repeat(32),
            "receipt":"c".repeat(64),"description":"Time: 100 ms","can_confirm":true,"can_correct":true});
        assert!(serde_json::from_value::<SelectedEvidence>(base.clone()).unwrap().valid());
        for (key, value) in [("receipt", json!("C".repeat(64))), ("clip_id", json!("b".repeat(31))),
            ("description", json!("x".repeat(4097))), ("description", json!("bad\u{0000}")),
            ("can_confirm", json!(false))] {
            let mut bad = base.clone(); bad[key] = value;
            assert!(!serde_json::from_value::<SelectedEvidence>(bad).unwrap().valid());
        }
        let mut bad = base.clone(); bad["can_correct"] = json!(1);
        assert!(serde_json::from_value::<SelectedEvidence>(bad).is_err());
        bad = base; bad["path"] = json!("unexpected");
        assert!(serde_json::from_value::<SelectedEvidence>(bad).is_err());
    }
}

#[derive(Clone, Debug, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub(super) struct Storage {
    pub title: String, pub path: String, pub size: String, pub references: String, pub delete_token: String,
    pub clip_sha256: String,
}

// OpenAI-Codex_ReadOnlyMapAK: These strings are the exact service contract.
pub(super) const MAPPING_READ_ONLY_WORDS: [&str; 5] = [
    "Read-only. A time mapping is invalid. Check the clip times and keep the original data.",
    "Read-only. A time mapping is invalid. Check the clip times and keep the original data.",
    "時間對映無效，目前只供檢視。請核對片段時間並保留原資料。",
    "時間對映無效，目前只供檢視。請核對片段時間並保留原資料。",
    "时间映射无效，目前只读。请核对片段时间并保留原数据。",
];

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub(super) enum StatusCode {
    Ready, Invalid, Confirm, Saved, Cancelled, Running, Paused, Expired, Changed, Capacity,
    Analyzed, Unbound, SourceRequired, ExportUncertain, ExportUnbound, Busy, SaveUncertain,
    CommittedStageRetained, RecoveryRequired, MappingReadOnly, SyncExpired, AnnotationExists,
}

impl StatusCode {
    pub(super) fn uncertain_save_for(self, action: &str) -> bool {
        self == Self::SaveUncertain && matches!(action,
            "add-clip" | "add-clips" | "review-area" | "add-mask" | "remove-mask" |
            "ingest" | "save-annotation" | "confirm-observation" | "reject-observation" |
            "correct-observation" | "save-configuration" | "save-sync" | "correct-sync" |
            "relink" | "reload" | "merge" | "confirm-review")
    }
}

#[cfg(test)]
mod batch_status_tests {
    use super::*;

    #[test]
    fn annotation_exists_is_a_refusal_not_a_write_ack() {
        let code: StatusCode = serde_json::from_str("\"annotation_exists\"").unwrap();
        assert_eq!(code, StatusCode::AnnotationExists);
        assert!(!code.uncertain_save_for("save-annotation"));
        assert_ne!(code, StatusCode::Saved);
        assert!(serde_json::from_str::<StatusCode>("\"annotation_exists_extra\"").is_err());
    }

    #[test]
    fn uncertain_save_is_not_a_success_or_a_general_status() {
        let code: StatusCode = serde_json::from_str("\"save_uncertain\"").unwrap();
        assert!(code.uncertain_save_for("add-clip"));
        assert!(code.uncertain_save_for("add-clips"));
        for action in ["review-area", "add-mask", "remove-mask", "ingest", "save-annotation",
            "confirm-observation", "reject-observation", "correct-observation", "save-configuration",
            "save-sync", "correct-sync", "relink", "reload", "merge", "confirm-review"] {
            assert!(code.uncertain_save_for(action));
        }
        assert!(!code.uncertain_save_for("refresh"));
        assert!(!code.uncertain_save_for("export"));
        assert!(!StatusCode::Saved.uncertain_save_for("add-clips"));
        assert!(serde_json::from_str::<StatusCode>("\"save_uncertain_extra\"").is_err());
    }
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub(super) enum RecoveryState { Prepared, Staged, #[serde(other)] Unknown }

impl RecoveryState {
    pub(super) fn wire(self) -> Option<&'static str> {
        match self { Self::Prepared => Some("prepared"), Self::Staged => Some("staged"), Self::Unknown => None }
    }
}

#[derive(Clone, Debug, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub(super) struct Recovery { pub id: String, pub state: RecoveryState }

#[derive(Clone, Debug, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub(super) struct SizeJob {
    pub job_id: String, pub game_id: String, pub clip_id: String, pub clip_sha256: String,
}

impl SizeJob {
    fn valid(&self) -> bool {
        hex(&self.job_id, 32) && hex(&self.game_id, 32)
            && hex(&self.clip_id, 32) && hex(&self.clip_sha256, 64)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub(super) enum StopKind { Preview, Analysis }

#[derive(Clone, Debug, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub(super) struct StopJob { pub job_id: String, pub kind: StopKind }

#[derive(Clone, Debug, Deserialize, PartialEq)]
pub(super) struct View {
    pub clips: Vec<Clip>, pub masks: Vec<Entry>, pub observations: Vec<Entry>, pub moments: Vec<Moment>, pub configurations: Vec<Entry>,
    pub reference_pending: i32, pub reference_suggestion: String,
    pub catalog: Vec<Entry>, pub sync_maps: Vec<Entry>, pub storage_items: Vec<Storage>,
    #[serde(default, deserialize_with = "sync_projection_field")] pub sync_projection: Option<Vec<SyncProjection>>,
    #[serde(deserialize_with = "required_evidence")]
    pub selected_evidence: Option<SelectedEvidence>,
    pub clip_index: i32, pub mask_index: i32, pub observation_index: i32, pub configuration_index: i32,
    pub catalog_index: i32, pub sync_index: i32, pub storage_index: i32,
    pub position: f32, pub time_label: String, pub region_summary: String, pub region_authorized: bool,
    pub status: String, pub status_code: StatusCode, pub progress_label: String, pub progress: f32, pub verified: bool, pub busy: bool,
    pub storage_recoveries: Vec<Recovery>, pub manual_recovery_required: bool, pub stop_jobs: Vec<StopJob>,
    pub paused: bool, pub can_edit: bool, pub can_analyze: bool, pub can_pause: bool, pub can_resume: bool,
    pub can_cancel: bool, pub can_review: bool, pub can_configure: bool, pub can_transfer: bool,
    pub can_relink: bool, pub can_unlink: bool, pub can_clear_cache: bool, pub can_delete_original: bool,
    #[serde(flatten)] pub extra: BTreeMap<String, Value>,
}

// A suggestion is a filename for manual entry, never a path or a capability.
fn reference_name(name: &str) -> bool {
    if name.is_empty() || name.len() > 255 || name.contains(['/', '\\', ':']) { return false; }
    #[cfg(windows)]
    let path = format!("C:\\{name}");
    #[cfg(not(windows))]
    let path = format!("/{name}");
    crate::worker::batch_video_path_key(&path).is_some()
}

fn index_ok(index: i32, len: usize) -> bool { index == -1 || (index >= 0 && (index as usize) < len) }
pub(super) fn storage_identity(row: &Storage) -> bool {
    hex(&row.title, 32) && hex(&row.clip_sha256, 64) && !row.path.is_empty()
}

pub(super) fn storage_known(row: &Storage) -> bool {
    fn decimal(s: &str) -> Option<u64> {
        if s.is_empty() || s.len() > 20 || (s.len() > 1 && s.starts_with('0'))
            || !s.bytes().all(|b| b.is_ascii_digit()) { return None; }
        s.parse().ok()
    }
    hex(&row.clip_sha256, 64) && !row.path.is_empty() && decimal(&row.size).is_some() && decimal(&row.references).is_some_and(|n| n > 0)
}

// OpenAI-Codex_StorageLocaleAP: Only service placeholders are translated.
fn storage_label(value: &str, lang: i32) -> &str {
    match value {
        "" | "Unknown" | "未知" => locale_word(["Unknown", "Unknown", "未知", "未知", "未知"], lang),
        _ => value,
    }
}

pub(super) fn hex(value: &str, size: usize) -> bool {
    value.len() == size && value.bytes().all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(&c))
}

// OpenAI-Codex_VideoLocaleAG: These labels are generated by the service, not user names.
const CLIP_WORDS: [&str; 5] = ["Clip", "Clip", "片段", "片段", "片段"];
const MASK_WORDS: [&str; 5] = ["Mask", "Mask", "遮罩", "遮罩", "遮罩"];
const CLIP_STATUSES: [[&str; 5]; 2] = [
    ["Authorized", "Authorised", "已授權", "已授權", "已授权"],
    ["Not authorized", "Not authorised", "尚未授權", "尚未授權", "尚未授权"],
];
const REVIEW_STATUSES: [[&str; 5]; 4] = [
    ["Pending review", "Pending review", "待審閱", "待檢視", "待审阅"],
    ["Confirmed", "Confirmed", "已確認", "已確認", "已确认"],
    ["Corrected", "Corrected", "已修正", "已修正", "已修正"],
    ["Rejected", "Rejected", "已拒絕", "已拒絕", "已拒绝"],
];

fn locale_word(words: [&str; 5], lang: i32) -> &str {
    words.get(usize::try_from(lang).unwrap_or(0)).copied().unwrap_or(words[0])
}

fn numbered_label(value: &str, words: [&str; 5], index: usize, lang: i32) -> String {
    if words.iter().any(|word| value == format!("{word} {}", index + 1)) {
        format!("{} {}", locale_word(words, lang), index + 1)
    } else { value.to_owned() }
}

fn status_label(value: &str, words: &[[&str; 5]], lang: i32) -> String {
    words.iter().find(|row| row.contains(&value))
        .map_or_else(|| value.to_owned(), |row| locale_word(*row, lang).to_owned())
}

// OpenAI-Codex_SyncReplyAM: Preserve only the service's exact bounded count shape.
pub(super) fn valid_sync_counts(value: &Value) -> bool {
    if value.is_null() { return true; }
    let Some(obj) = value.as_object() else { return false; };
    if obj.len() != 2 { return false; }
    matches!((obj.get("processed").and_then(Value::as_u64), obj.get("retained").and_then(Value::as_u64)),
        (Some(n), Some(r)) if n > 0 && n <= 18000 && r > 0 && r <= 48 && r <= n)
}

impl View {
    // OpenAI-Codex_SyncViewAL: Return only the verified, editable selected mapping's direction.
    pub(super) fn selected_sync_pair(&self) -> Option<(&str, &str)> {
        if !self.verified || self.mapping_read_only() || self.manual_recovery_required || !self.can_configure
            || self.busy || self.paused || !self.stop_jobs.is_empty() || self.extra.contains_key("confirmation")
            || self.extra.get("review_stage").and_then(Value::as_u64) != Some(0)
            || !matches!(self.status_code, StatusCode::Ready | StatusCode::Saved | StatusCode::Analyzed | StatusCode::Invalid)
        { return None; }
        let i = usize::try_from(self.sync_index).ok()?;
        let row = self.sync_projection.as_ref()?.get(i)?;
        if self.sync_maps.get(i)?.title != row.id || !matches!(row.kind, SyncKind::Estimate | SyncKind::Conflict)
            || row.anchors.is_none() { return None; }
        Some((&row.source, &row.target))
    }

    // OpenAI-Codex_SyncViewAL: Validate references and arithmetic before using any projection.
    pub(super) fn sync_clip_bounds(&self, id: &str) -> Option<(u64, u64)> {
        let mut matches = self.storage_items.iter().enumerate().filter(|(_, r)| r.title == id);
        let (i, _) = matches.next()?;
        if matches.next().is_some() { return None; }
        let clip = self.clips.get(i)?;
        let (start, end) = (sync_number(&clip.start)?, sync_number(&clip.end)?);
        (start < end).then_some((start, end))
    }

    pub(super) fn sync_row(&self, p: &SyncProjection, lang: i32, frame: Option<u64>) -> Option<Entry> {
        let word = |key| sync_word(lang, key);
        let index = |id: &str| self.storage_items.iter().position(|r| r.title == id).map(|i| i + 1);
        let (si, ti) = (index(&p.source)?, index(&p.target)?);
        let mut detail = format!("{} {si} ({}) → {} {ti} ({})", word("source"), p.source, word("target"), p.target);
        if let Some([a, b]) = p.anchors {
            let delta = i128::from(b) - i128::from(a);
            detail.push_str(&format!("\n{} {}: {a} ms · {} {}: {b} ms · {}: {delta:+} ms",
                word("source"), word("anchor"), word("target"), word("anchor"), word("offset")));
        }
        if p.kind == SyncKind::Estimate {
            let [lo, hi] = p.interval?;
            let [a, b] = p.anchors?;
            let delta = i128::from(b) - i128::from(a);
            detail.push_str(&format!("\n{} {}: [{lo}, {hi}) ms ↔ {} {}: [{}, {}) ms",
                word("source"), word("range"), word("target"), word("range"),
                i128::from(lo) + delta, i128::from(hi) + delta));
            if let Some(at) = frame.filter(|at| lo <= *at && *at < hi) {
                detail.push_str(&format!("\n{}: {} {at} ms ↔ {} {} ms",
                    word("frame"), word("source"), word("target"), i128::from(at) + delta));
            }
        }
        let status = word(match p.kind {
            SyncKind::Estimate => "estimate", SyncKind::Conflict => "conflict",
            SyncKind::Invalid => "invalid", SyncKind::ReadOnly => "read_only",
        }).to_owned();
        Some(Entry { title:p.id.clone(), detail, status })
    }

    pub(super) fn sync_rows(&self, lang: i32, frames: bool) -> Vec<Entry> {
        match &self.sync_projection {
            None => self.sync_maps.clone(), // Legacy text remains unchanged without a projection.
            Some(rows) => rows.iter().filter_map(|p| self.sync_row(p, lang, if frames { p.frame } else { None })).collect(),
        }
    }

    pub(super) fn sync_ui_rows(&self, lang: i32, proof: Option<(&str, u64)>) -> Vec<Entry> {
        let Some(rows) = &self.sync_projection else { return self.sync_maps.clone(); };
        rows.iter().filter_map(|p| {
            let frame = proof.and_then(|(clip, at)| {
                let [a,b] = p.anchors?;
                let source_at = if p.source == clip { i128::from(at) }
                    else if p.target == clip { i128::from(at) - (i128::from(b) - i128::from(a)) }
                    else { return None; };
                let source_at = u64::try_from(source_at).ok()?;
                (p.frame == Some(source_at)).then_some(source_at)
            });
            self.sync_row(p, lang, frame)
        }).collect()
    }

    pub(super) fn sync_projection_valid(&self) -> bool {
        use std::collections::BTreeMap;
        let Some(rows) = &self.sync_projection else { return true; };
        if rows.len() != self.sync_maps.len() || rows.len() > 256 { return false; }
        let mut pairs: BTreeMap<(&str, &str), (Option<i128>, bool, bool)> = BTreeMap::new();
        for (i, p) in rows.iter().enumerate() {
            if !sync_id(&p.id) || !hex(&p.source, 32) || !hex(&p.target, 32) || p.source == p.target
                || self.sync_maps[i].title != p.id
            { return false; }
            // OpenAI-Codex_SyncViewAL: Duplicate legacy IDs may only be inspected in a fully read-only view.
            let mut duplicates = rows.iter().filter(|r| r.id == p.id);
            if duplicates.next().is_some() && duplicates.clone().next().is_some()
                && !(self.mapping_read_only_valid() && rows.iter().filter(|r| r.id == p.id).all(|r|
                    r.kind == SyncKind::ReadOnly && r.anchors.is_none() && r.interval.is_none() && r.frame.is_none()))
            { return false; }
            let (Some(src), Some(dst)) = (self.sync_clip_bounds(&p.source), self.sync_clip_bounds(&p.target)) else { return false; };
            if let Some([a, b]) = p.anchors {
                if a < src.0 || a >= src.1 || b < dst.0 || b >= dst.1 || p.kind == SyncKind::ReadOnly { return false; }
            } else if !matches!(p.kind, SyncKind::ReadOnly | SyncKind::Invalid) { return false; }
            let (key, reverse) = if p.source < p.target {
                ((p.source.as_str(), p.target.as_str()), false)
            } else { ((p.target.as_str(), p.source.as_str()), true) };
            let group = pairs.entry(key).or_insert((None, false, false));
            if let Some([a, b]) = p.anchors {
                let delta = if reverse { i128::from(a) - i128::from(b) } else { i128::from(b) - i128::from(a) };
                if group.0.is_some_and(|old| old != delta) { group.2 = true; }
                group.0 = Some(delta);
            } else { group.1 = true; }
        }
        for p in rows {
            let key = if p.source < p.target { (p.source.as_str(), p.target.as_str()) }
                else { (p.target.as_str(), p.source.as_str()) };
            let Some((_, invalid, conflict)) = pairs.get(&key) else { return false; };
            let expected = if p.anchors.is_none() {
                if p.kind == SyncKind::ReadOnly { SyncKind::ReadOnly } else { SyncKind::Invalid }
            } else if *invalid { SyncKind::Invalid } else if *conflict { SyncKind::Conflict } else { SyncKind::Estimate };
            if p.kind != expected { return false; }
            if p.kind != SyncKind::Estimate {
                if p.interval.is_some() || p.frame.is_some() { return false; }
                continue;
            }
            let (Some([a, b]), Some(src), Some(dst)) =
                (p.anchors, self.sync_clip_bounds(&p.source), self.sync_clip_bounds(&p.target)) else { return false; };
            let delta = i128::from(b) - i128::from(a);
            let lo = i128::from(src.0).max(i128::from(dst.0) - delta);
            let hi = i128::from(src.1).min(i128::from(dst.1) - delta);
            if lo >= hi || lo < 0 || hi > i128::from(u64::MAX)
                || p.interval != Some([lo as u64, hi as u64]) { return false; }
            if let Some(at) = p.frame {
                let Some((_, selected)) = self.selected() else { return false; };
                if !self.selected_evidence.as_ref().is_some_and(|e| e.clip_id == selected.title) || (selected.title != p.source && selected.title != p.target)
                    || i128::from(at) < lo || i128::from(at) >= hi { return false; }
            }
        }
        // Validate the legacy display as a whole in one language, without parsing its text.
        (0..5).any(|lang| self.sync_rows(lang, true) == self.sync_maps)
    }

    // OpenAI-Codex_SyncViewAL: Selection may lose an expired receipt, never gain or change a frame.
    pub(super) fn sync_evidence_dropped(&self, fresh: &Self) -> bool {
        if self.mapping_read_only() || fresh.mapping_read_only() || !self.verified || !fresh.verified
            || !self.can_configure || !fresh.can_configure || self.busy || fresh.busy || self.paused || fresh.paused
            || !self.stop_jobs.is_empty() || !fresh.stop_jobs.is_empty()
            || fresh.status_code != StatusCode::Ready || self.selected_evidence.is_none()
            || !self.evidence_consistent() || fresh.selected_evidence.is_some() || fresh.observation_index != -1
            || self.clip_index != fresh.clip_index || self.region_authorized != fresh.region_authorized
            || self.region_summary != fresh.region_summary || self.extra.get("area_revision") != fresh.extra.get("area_revision")
            || self.masks != fresh.masks || self.clips.len() != fresh.clips.len()
            || self.storage_items.len() != fresh.storage_items.len()
            || self.extra.contains_key("confirmation") || fresh.extra.contains_key("confirmation")
            || self.extra.get("review_stage").and_then(Value::as_u64) != Some(0)
            || fresh.extra.get("review_stage").and_then(Value::as_u64) != Some(0)
        { return false; }
        if !self.clips.iter().zip(&fresh.clips).all(|(a,b)|
            a.title == b.title && a.path == b.path && a.start == b.start && a.end == b.end)
            || !self.storage_items.iter().zip(&fresh.storage_items).all(|(a,b)|
                a.title == b.title && a.path == b.path && a.clip_sha256 == b.clip_sha256)
        { return false; }
        let (Some(old), Some(new)) = (&self.sync_projection, &fresh.sync_projection) else { return false; };
        old.iter().any(|r| r.frame.is_some()) && old.len() == new.len() && old.iter().zip(new).all(|(a,b)|
            a.id == b.id && a.source == b.source && a.target == b.target && a.kind == b.kind
                && a.anchors == b.anchors && a.interval == b.interval && b.frame.is_none())
    }
    // OpenAI-Codex_SyncReplyAM: Only the selection and outcome may change.
    // An exact duplicate is a refusal, never a new grant or a write acknowledgement.
    pub(super) fn annotation_exists_same(&self, fresh: &Self, cleared_selection: bool) -> bool {
        if fresh.status_code != StatusCode::AnnotationExists
            || !matches!(self.status_code, StatusCode::Ready | StatusCode::Saved | StatusCode::Analyzed)
            || !self.verified || !fresh.verified || !self.region_authorized || !fresh.region_authorized
            || !self.can_edit || !fresh.can_edit || self.busy || fresh.busy || self.paused || fresh.paused
            || self.manual_recovery_required || fresh.manual_recovery_required
            || !self.stop_jobs.is_empty() || !fresh.stop_jobs.is_empty()
            || self.selected().is_none() || fresh.observation_index != -1 || fresh.selected_evidence.is_some()
            || (cleared_selection && (self.observation_index < 0 || !self.evidence_consistent()))
            || (!cleared_selection && (self.observation_index != -1 || self.selected_evidence.is_some()))
            || fresh.extra.get("review_stage").and_then(Value::as_u64) != Some(0)
            || ["review_kind", "review_token", "review_path", "review_detail"].iter()
                .any(|key| fresh.extra.get(*key).and_then(Value::as_str) != Some(""))
            || ["confirmation", "job", "job_control", "preview_job", "size_job", "storage_request",
                "ingested", "prediction", "review_only", "verified_proposals"].iter()
                .any(|key| fresh.extra.contains_key(*key))
            || !self.extra.get("analysis_counts").is_some_and(valid_sync_counts)
            || !fresh.extra.get("analysis_counts").is_some_and(valid_sync_counts)
        { return false; }
        let mut expected = self.clone();
        // Ingest counts describe the previous reply, not a persistent view field.
        if expected.extra.contains_key("ingested") {
            let count = expected.extra.get("ingested").and_then(Value::as_u64);
            let retained = expected.extra.get("analysis_counts").and_then(|v| v.get("retained")).and_then(Value::as_u64);
            if self.status_code != StatusCode::Analyzed || !count.zip(retained).is_some_and(|(n, r)| n <= r) {
                return false;
            }
            expected.extra.remove("ingested");
        }
        if cleared_selection {
            // A cleared selection can only remove the frame estimate tied to that receipt.
            if !self.sync_projection_valid() || !fresh.sync_projection_valid() { return false; }
            match (&mut expected.sync_projection, &fresh.sync_projection) {
                (Some(before), Some(after)) if before.len() == after.len()
                    && expected.sync_maps.len() == after.len() && fresh.sync_maps.len() == after.len() => {
                    for (i, (old, new)) in before.iter_mut().zip(after).enumerate() {
                        if old.frame.is_some() && new.frame.is_none() {
                            if expected.sync_maps[i].title != fresh.sync_maps[i].title
                                || expected.sync_maps[i].status != fresh.sync_maps[i].status { return false; }
                            old.frame = None;
                            expected.sync_maps[i].detail.clone_from(&fresh.sync_maps[i].detail);
                        }
                    }
                }
                (None, None) => {}
                _ => return false,
            }
            expected.observation_index = -1;
            expected.selected_evidence = None;
            // Clearing a selection can expose an existing recheck receipt. Never install it here.
            if !expected.extra.contains_key("can_recheck") && fresh.can_recheck() {
                expected.extra.insert("can_recheck".into(), Value::Bool(true));
            }
        }
        expected.status.clone_from(&fresh.status);
        expected.status_code = fresh.status_code;
        expected == *fresh
    }

    pub(super) fn sync_expired_same(&self, fresh: &Self) -> bool {
        if fresh.status_code != StatusCode::SyncExpired || fresh.sync_index != -1
            || self.mapping_read_only() || fresh.mapping_read_only()
            || !self.verified || !fresh.verified || !self.can_configure || !fresh.can_configure
            || self.busy || fresh.busy || self.paused || fresh.paused
            || !self.stop_jobs.is_empty() || !fresh.stop_jobs.is_empty()
            || self.extra.get("review_stage").and_then(Value::as_u64) != Some(0)
            || fresh.extra.get("review_stage").and_then(Value::as_u64) != Some(0)
            || ["confirmation", "job", "job_control", "preview_job", "size_job", "storage_request",
                "ingested", "review_only", "verified_proposals"]
                .iter().any(|key| fresh.extra.contains_key(*key))
            || ["review_token", "review_kind", "review_path", "review_detail"].iter()
                .any(|key| fresh.extra.get(*key).and_then(Value::as_str) != Some(""))
            || !self.extra.get("analysis_counts").is_some_and(valid_sync_counts)
            || !fresh.extra.get("analysis_counts").is_some_and(valid_sync_counts)
            || self.extra.get("can_recheck").is_some_and(|v| v.as_bool() != Some(true))
            || self.sync_index < 0 || !self.sync_projection_valid() || !fresh.sync_projection_valid()
        { return false; }
        let mut expected = self.clone();
        expected.status.clone_from(&fresh.status);
        expected.status_code = fresh.status_code;
        expected.sync_index = -1;
        expected == *fresh
    }

    pub(super) fn same_sync_content(&self, fresh: &Self) -> bool {
        match (&self.sync_projection, &fresh.sync_projection) {
            (Some(a), Some(b)) => a.len() == b.len() && a.iter().zip(b).all(|(x,y)|
                x.id == y.id && x.source == y.source && x.target == y.target && x.kind == y.kind
                    && x.anchors == y.anchors && x.interval == y.interval && x.frame == y.frame),
            (None, None) => self.sync_maps == fresh.sync_maps,
            _ => false,
        }
    }

    pub(super) fn sync_estimate_lines(&self, clip: &str, at: u64, lang: i32) -> String {
        let Some(rows) = &self.sync_projection else { return String::new(); };
        let mut text = String::new();
        let mut count = 0;
        for p in rows.iter().filter(|p| p.kind == SyncKind::Estimate && (p.source == clip || p.target == clip)) {
            if count == 3 { break; }
            let (Some([a, b]), Some([lo, hi])) = (p.anchors, p.interval) else { continue; };
            let delta = i128::from(b) - i128::from(a);
            let source_at = if p.source == clip { i128::from(at) } else { i128::from(at) - delta };
            if source_at < i128::from(lo) || source_at >= i128::from(hi) { continue; }
            count += 1;
            let label = crate::messages::tr(lang, "Time mapping estimate (unverified)", "Time mapping estimate (unverified)",
                "時間對映估算（未核實）", "時間對映估算（未核實）", "时间映射估算（未核实）");
            text.push_str(&format!(" · {label} ({}) · {} {source_at} ms ↔ {} {} ms",
                p.id, sync_word(lang, "source"), sync_word(lang, "target"), source_at + delta));
        }
        text
    }


    pub fn parse(value: Value) -> Option<Self> {
        let v: Self = serde_json::from_value(value).ok()?;
        if v.reference_pending < -1
            || (!v.reference_suggestion.is_empty()
                && (v.reference_pending <= 0 || !reference_name(&v.reference_suggestion)))
            || (v.reference_pending != 0 && (v.can_delete_original
                || v.storage_items.iter().any(|r| r.references.parse::<u64>().is_ok())))
            || !v.verified || !v.position.is_finite() || !(0.0..=1.0).contains(&v.position)
            || !v.progress.is_finite() || !(0.0..=1.0).contains(&v.progress)
            || [v.clips.len(), v.masks.len(), v.observations.len(), v.configurations.len(),
                v.catalog.len(), v.sync_maps.len(), v.storage_items.len()].iter().any(|n| *n > 4096)
            || v.clips.len() > 256 || v.masks.len() > 64 || v.moments.len() > 256 || v.storage_items.len() != v.clips.len()
            || v.storage_recoveries.len() > 4096 || v.stop_jobs.len() > 256
            || v.storage_recoveries.iter().any(|r| !hex(&r.id, 32))
            || v.stop_jobs.iter().any(|j| !hex(&j.job_id, 32))
            || v.storage_recoveries.iter().enumerate().any(|(i, r)| v.storage_recoveries[..i].iter().any(|p| p.id == r.id))
            || v.stop_jobs.iter().enumerate().any(|(i, j)| v.stop_jobs[..i].iter().any(|p| p.job_id == j.job_id))
            || !index_ok(v.clip_index, v.clips.len()) || !index_ok(v.mask_index, v.masks.len())
            || !index_ok(v.observation_index, v.observations.len()) || !index_ok(v.configuration_index, v.configurations.len())
            || !index_ok(v.catalog_index, v.catalog.len()) || !index_ok(v.sync_index, v.sync_maps.len())
            || !index_ok(v.storage_index, v.storage_items.len())
            || v.storage_items.iter().zip(&v.clips).any(|(r, c)| !r.delete_token.is_empty() || !hex(&r.title, 32)
                || !hex(&r.clip_sha256, 64) || r.path != c.path || r.path.len() > 4096 || r.size.len() > 128 || r.references.len() > 128)
            || v.storage_items.iter().enumerate().any(|(i, r)| v.storage_items[..i].iter().any(|p| p.title == r.title))
            || v.extra.keys().any(|k| !matches!(k.as_str(), "job" | "job_control" | "confirmation" | "ingested" | "storage_request"
                | "analysis_counts" | "preview_job" | "preview_at_ms" | "size_job" | "area_revision" | "catalog_query" | "game_selected" | "selected_configuration_id"
                | "selected_catalog_id" | "selected_catalog_kind" | "selected_binding_id" | "selected_card_id"
                | "selected_object_id" | "review_stage" | "review_kind" | "review_token" | "review_path"
                | "review_detail" | "prediction" | "can_recheck" | "review_only" | "verified_proposals"))
        { return None; }
        if !v.sync_projection_valid() || (v.status_code == StatusCode::MappingReadOnly && !v.mapping_read_only_valid()) { return None; }
        if !v.moments.is_empty() {
            let (clip, _) = v.selected()?;
            let start = super::milliseconds(&clip.start)?;
            let end = super::milliseconds(&clip.end)?;
            if !v.region_authorized || v.moments.iter().any(|m| !m.valid_for(start, end))
                || v.moments.windows(2).any(|w| w[0].frame_ms >= w[1].frame_ms) { return None; }
        }
        if v.observations.iter().any(|r| !hex(&r.title, 32))
            || v.observations.iter().enumerate().any(|(i, r)| v.observations[..i].iter().any(|p| p.title == r.title))
            || !v.evidence_consistent()
        { return None; }
        if v.extra.get("size_job").is_some_and(|raw|
            !serde_json::from_value::<SizeJob>(raw.clone()).is_ok_and(|j| j.valid()))
        { return None; }
        // OpenAI-Codex_RecheckHostAH: Optional recheck fields are affirmative only.
        if ["can_recheck", "review_only"].iter().any(|key|
            v.extra.get(*key).is_some_and(|value| value.as_bool() != Some(true)))
            || (v.can_recheck() && (v.busy || v.paused || !v.stop_jobs.is_empty()
                || v.extra.contains_key("confirmation")
                || !matches!(v.status_code, StatusCode::Ready | StatusCode::Analyzed | StatusCode::AnnotationExists)))
            || (v.review_only() && !matches!(v.status_code, StatusCode::Running | StatusCode::Analyzed))
        { return None; }
        if let Some(raw) = v.extra.get("verified_proposals") {
            let ids = raw.as_array()?;
            if !v.review_only() || v.status_code != StatusCode::Analyzed
                || v.extra.get("ingested").and_then(Value::as_u64) != Some(0) || ids.len() > 48
                || ids.iter().enumerate().any(|(i, id)| !id.as_str().is_some_and(|s| hex(s, 32))
                    || ids[..i].contains(id))
            { return None; }
        }
        Some(v)
    }

    // A malformed historical mapping is inspectable without granting any operation.
    fn mapping_read_only_valid(&self) -> bool {
        self.status_code == StatusCode::MappingReadOnly && self.verified
            && MAPPING_READ_ONLY_WORDS.contains(&self.status.as_str())
            && !self.sync_maps.is_empty() && self.observations.is_empty() && self.observation_index == -1
            && self.selected_evidence.is_none() && self.moments.is_empty() && self.region_summary.is_empty()
            && !self.region_authorized && !self.busy && !self.paused && self.stop_jobs.is_empty()
            && self.storage_recoveries.is_empty()
            && !self.can_edit && !self.can_analyze && !self.can_pause && !self.can_resume
            && !self.can_cancel && !self.can_review && !self.can_configure && !self.can_transfer
            && !self.can_relink && !self.can_unlink && !self.can_clear_cache && !self.can_delete_original
            && self.progress == 0.0 && self.progress_label.is_empty()
            && self.extra.get("review_stage").and_then(Value::as_u64) == Some(0)
            && ["review_kind", "review_token", "review_path", "review_detail"].iter()
                .all(|k| self.extra.get(*k).and_then(Value::as_str) == Some(""))
            && self.extra.iter().all(|(key, value)| match key.as_str() {
                "review_stage" | "review_kind" | "review_token" | "review_path" | "review_detail" => true,
                "analysis_counts" => value.is_null(),
                "area_revision" => value.as_u64().is_some(),
                "game_selected" => value.as_bool() == Some(true),
                "catalog_query" | "selected_configuration_id" | "selected_catalog_id" | "selected_catalog_kind"
                | "selected_binding_id" | "selected_card_id" | "selected_object_id" =>
                    value.as_str().is_some_and(|s| s.len() <= 4096),
                _ => false,
            })
    }

    pub(super) fn mapping_read_only(&self) -> bool { self.status_code == StatusCode::MappingReadOnly }

    pub(super) fn mapping_action(&self, action: &str, value: &str) -> bool {
        self.mapping_read_only() && match action {
            "refresh" | "leave" => value.is_empty(),
            "select-sync" => value.parse::<usize>().ok().is_some_and(|i|
                i < self.sync_maps.len() && i.to_string() == value),
            _ => false,
        }
    }

    pub(super) fn can_recheck(&self) -> bool { self.extra.get("can_recheck").and_then(Value::as_bool) == Some(true) }
    pub(super) fn review_only(&self) -> bool { self.extra.get("review_only").and_then(Value::as_bool) == Some(true) }

    /// A selected receipt must describe the same visible row and selected clip.
    pub(super) fn evidence_consistent(&self) -> bool {
        if self.observation_index == -1 { return self.selected_evidence.is_none(); }
        let Some(row) = usize::try_from(self.observation_index).ok().and_then(|i| self.observations.get(i)) else { return false; };
        let Some((_, clip)) = self.selected() else { return false; };
        self.selected_evidence.as_ref().is_some_and(|e|
            e.valid() && e.proposal_id == row.title && e.clip_id == clip.title)
    }

    pub(super) fn paint_sync(&self, ui: &DeskWindow, proof: Option<(&str, u64)>) {
        let lang = ui.global::<Desk>().get_lang();
        let rows = self.sync_ui_rows(lang, proof);
        ui.global::<Studio>().set_v_sync_maps(slint::ModelRc::new(slint::VecModel::from(rows.iter().map(|r|
            VideoEntry { title:r.title.as_str().into(), detail:r.detail.as_str().into(), status:r.status.as_str().into() }
        ).collect::<Vec<_>>())));
    }

    pub(super) fn paint_moments(ui: &DeskWindow, moments: &[Moment]) {
        Self::paint_moments_with_cues(ui, moments, &[]);
    }

    pub(super) fn paint_moments_with_cues(ui: &DeskWindow, moments: &[Moment], cues: &[LocalCue]) {
        Self::paint_moments_with_sync(ui, moments, cues, &[]);
    }

    pub(super) fn paint_moments_with_sync(ui: &DeskWindow, moments: &[Moment],
        cues: &[LocalCue], details: &[String]) {
        let lang = ui.global::<Desk>().get_lang();
        // Mismatched batches never attach a cue to another row.
        let aligned = cues.len() == moments.len();
        ui.global::<Studio>().set_v_moments(slint::ModelRc::new(slint::VecModel::from(
            moments.iter().enumerate().map(|(i, m)| {
                let mut row = m.row(lang, if aligned { cues[i] } else { LocalCue::NoHistory });
                if let Some(detail) = details.get(i).filter(|s| !s.is_empty()) {
                    row.detail = format!("{}{}", row.detail, detail).into();
                }
                row
            }).collect::<Vec<_>>())));
    }

    pub(super) fn clear_evidence(ui: &DeskWindow) {
        let s = ui.global::<Studio>();
        s.set_v_observation_index(-1); s.set_v_evidence_description("".into());
        s.set_v_can_review(false); s.set_v_can_confirm(false); s.set_v_can_correct(false);
    }

    /// A recovery is actionable only for the selected, identified clip.
    pub(super) fn recovery_choice(&self) -> Option<&Recovery> {
        if self.mapping_read_only() || self.manual_recovery_required || self.storage_recoveries.len() != 1 { return None; }
        let index = usize::try_from(self.storage_index).ok()?;
        let row = self.storage_items.get(index)?;
        let clip = self.clips.get(index)?;
        let recovery = self.storage_recoveries.first()?;
        (storage_identity(row) && row.path == clip.path && hex(&recovery.id, 32)
            && recovery.state.wire().is_some()).then_some(recovery)
    }

    pub(super) fn recovery_manual(&self) -> bool {
        self.manual_recovery_required || (!self.storage_recoveries.is_empty() && self.recovery_choice().is_none())
    }

    pub(super) fn cleanup_allowed(&self) -> bool {
        !self.mapping_read_only() && self.reference_pending == 0 && !self.recovery_manual() && self.storage_recoveries.is_empty()
    }

    pub(super) fn clear_reference(ui: &DeskWindow) {
        let s = ui.global::<Studio>();
        s.set_v_reference_pending(-1); s.set_v_reference_suggestion("".into());
    }

    pub(super) fn paint_recovery(&self, ui: &DeskWindow) {
        if self.mapping_read_only() {
            // OpenAI-Codex_ReadOnlyMapAK: A manual notice never exposes a recovery ticket.
            let s = ui.global::<Studio>();
            s.set_v_recovery_id("".into()); s.set_v_recovery_state("".into());
            s.set_v_recovery_manual(self.manual_recovery_required);
            return;
        }
        let s = ui.global::<Studio>();
        let choice = self.recovery_choice();
        s.set_v_recovery_id(choice.map_or("", |r| r.id.as_str()).into());
        s.set_v_recovery_state(choice.and_then(|r| r.state.wire()).unwrap_or("").into());
        s.set_v_recovery_manual(self.recovery_manual());
    }

    pub(super) fn clear_recovery(ui: &DeskWindow) {
        let s = ui.global::<Studio>();
        s.set_v_recovery_id("".into()); s.set_v_recovery_state("".into()); s.set_v_recovery_manual(false);
    }

    pub fn selected(&self) -> Option<(&Clip, &Storage)> {
        let i = usize::try_from(self.clip_index).ok()?;
        Some((self.clips.get(i)?, self.storage_items.get(i)?))
    }

    /// Refresh only capabilities after a lease release. Never replace selections,
    /// drafts, preview state, or confirmation data with a background response.
    pub(super) fn update_availability(&mut self, fresh: &Self) -> bool {
        fn selection(v: &View) -> Option<(&str, &str, &str, &str, &str)> {
            v.selected().map(|(clip, row)| (clip.path.as_str(), clip.start.as_str(),
                clip.end.as_str(), row.title.as_str(), row.clip_sha256.as_str()))
        }
        if self.mapping_read_only() || fresh.mapping_read_only()
            || !fresh.verified || fresh.busy || fresh.paused || !fresh.stop_jobs.is_empty()
            || fresh.status_code != StatusCode::Ready || fresh.extra.contains_key("confirmation")
            || fresh.extra.get("review_stage").and_then(Value::as_i64) != Some(0)
            || fresh.can_pause || fresh.can_resume || fresh.can_cancel
            || self.clip_index != fresh.clip_index || self.storage_index != fresh.storage_index
            || self.observation_index != fresh.observation_index || self.observations != fresh.observations
            || self.selected_evidence != fresh.selected_evidence || self.moments != fresh.moments
            || !self.same_sync_content(fresh)
            || self.reference_pending != fresh.reference_pending || self.reference_suggestion != fresh.reference_suggestion
            || selection(self) != selection(fresh)
            || self.region_authorized != fresh.region_authorized
            || self.extra.get("area_revision") != fresh.extra.get("area_revision")
            || self.region_summary != fresh.region_summary
            || self.storage_recoveries != fresh.storage_recoveries
            || self.manual_recovery_required != fresh.manual_recovery_required
        { return false; }
        self.busy = fresh.busy; self.paused = fresh.paused;
        self.can_edit = fresh.can_edit; self.can_analyze = fresh.can_analyze;
        self.can_pause = fresh.can_pause; self.can_resume = fresh.can_resume;
        self.can_cancel = fresh.can_cancel; self.can_review = fresh.can_review;
        self.can_configure = fresh.can_configure; self.can_transfer = fresh.can_transfer;
        self.can_relink = fresh.can_relink; self.can_unlink = fresh.can_unlink;
        self.can_clear_cache = fresh.can_clear_cache; self.can_delete_original = fresh.can_delete_original;
        self.status = fresh.status.clone(); self.status_code = fresh.status_code;
        self.progress_label = fresh.progress_label.clone(); self.progress = fresh.progress;
        if fresh.can_recheck() { self.extra.insert("can_recheck".into(), Value::Bool(true)); }
        else { self.extra.remove("can_recheck"); }
        true
    }

    // OpenAI-Codex_VideoLocaleAG: Repaint generated labels only when the language changes.
    // Keep selection indices, user fields, evidence and permissions untouched.
    pub fn paint_locale(&self, ui: &DeskWindow) {
        let s = ui.global::<Studio>();
        let lang = ui.global::<Desk>().get_lang();
        // OpenAI-Codex_StorageLocaleAP: Repaint generated values without changing selection or authority.
        s.set_v_storage_items(slint::ModelRc::new(slint::VecModel::from(self.storage_items.iter().map(|r| VideoStorageItem {
            title: r.title.as_str().into(), path: r.path.as_str().into(), clip_sha256: r.clip_sha256.as_str().into(),
            size: storage_label(&r.size, lang).into(), references: storage_label(&r.references, lang).into(),
            delete_token: "".into(),
        }).collect::<Vec<_>>())));
        s.set_v_clips(slint::ModelRc::new(slint::VecModel::from(self.clips.iter().enumerate().map(|(i, r)| VideoClip {
            title: numbered_label(&r.title, CLIP_WORDS, i, lang).into(), path: r.path.as_str().into(),
            start: r.start.as_str().into(), end: r.end.as_str().into(),
            status: status_label(&r.status, &CLIP_STATUSES, lang).into(),
        }).collect::<Vec<_>>())));
        s.set_v_masks(slint::ModelRc::new(slint::VecModel::from(self.masks.iter().enumerate().map(|(i, r)| VideoEntry {
            title: numbered_label(&r.title, MASK_WORDS, i, lang).into(),
            detail: r.detail.as_str().into(), status: r.status.as_str().into(),
        }).collect::<Vec<_>>())));
        s.set_v_sync_maps(slint::ModelRc::new(slint::VecModel::from(self.sync_rows(lang, false).iter().map(|r| VideoEntry {
            title: r.title.as_str().into(), detail: r.detail.as_str().into(), status: r.status.as_str().into(),
        }).collect::<Vec<_>>())));
        s.set_v_observations(slint::ModelRc::new(slint::VecModel::from(self.observations.iter().map(|r| VideoEntry {
            title: r.title.as_str().into(), detail: r.detail.as_str().into(),
            status: status_label(&r.status, &REVIEW_STATUSES, lang).into(),
        }).collect::<Vec<_>>())));
    }

    pub fn paint(&self, ui: &DeskWindow) {
        let s = ui.global::<Studio>();
        let model = |rows: &[Entry]| slint::ModelRc::new(slint::VecModel::from(rows.iter().map(|r| VideoEntry {
            title: r.title.as_str().into(), detail: r.detail.as_str().into(), status: r.status.as_str().into(),
        }).collect::<Vec<_>>()));
        self.paint_locale(ui);
        s.set_v_configurations(model(&self.configurations)); s.set_v_catalog(model(&self.catalog));
        s.set_v_clip_index(self.clip_index); s.set_v_mask_index(self.mask_index);
        s.set_v_observation_index(self.observation_index); s.set_v_configuration_index(self.configuration_index);
        let evidence = self.selected_evidence.as_ref().filter(|_| self.evidence_consistent());
        s.set_v_evidence_description(evidence.map_or("", |e| e.description.as_str()).into());
        // OpenAI-Codex_ReviewAuthorityAC: The host verifies the receipt before enabling review.
        s.set_v_can_review(false); s.set_v_can_confirm(false);
        s.set_v_can_correct(false);
        s.set_v_catalog_index(self.catalog_index); s.set_v_sync_index(self.sync_index); s.set_v_storage_index(self.storage_index);
        s.set_v_position(self.position); s.set_v_time_label(self.time_label.as_str().into());
        s.set_v_region_summary(self.region_summary.as_str().into()); s.set_v_region_authorized(self.region_authorized);
        s.set_v_status(self.status.as_str().into()); s.set_v_progress_label(self.progress_label.as_str().into());
        s.set_v_progress(self.progress); s.set_v_verified(true);
        s.set_v_game_selected(true);
        if let Some(revision) = self.extra.get("area_revision").and_then(Value::as_i64) {
            s.set_v_area_revision(i32::try_from(revision).unwrap_or(0));
        }
        s.set_v_can_recheck(false);
        s.set_v_can_edit(self.can_edit); s.set_v_can_analyze(self.can_analyze);
        s.set_v_can_compose(false); s.set_v_can_predict(false); s.set_v_prediction_current(false);
        s.set_v_can_configure(self.can_configure); s.set_v_can_transfer(self.can_transfer); s.set_v_can_relink(self.can_relink);
        let known = usize::try_from(self.storage_index).ok().and_then(|i| self.storage_items.get(i)).is_some_and(storage_known);
        self.paint_recovery(ui);
        s.set_v_reference_pending(self.reference_pending);
        s.set_v_reference_suggestion(self.reference_suggestion.as_str().into());
        s.set_v_can_unlink(known && self.cleanup_allowed() && self.can_unlink);
        s.set_v_can_clear_cache(known && self.cleanup_allowed() && self.can_clear_cache);
        s.set_v_can_delete_original(known && self.cleanup_allowed() && self.can_delete_original);
    }
}

#[cfg(test)]
mod video_locale_tests {
    // OpenAI-Codex_StorageLocaleAP: Placeholders never become storage authority.
    #[test]
    fn storage_placeholders_follow_language_without_granting_access() {
        use super::{storage_label, storage_known, Storage};
        for lang in [0, 1, 2, 3, 4, 0] {
            let expected = if lang < 2 { "Unknown" } else { "未知" };
            for placeholder in ["", "Unknown", "未知"] {
                assert_eq!(storage_label(placeholder, lang), expected);
            }
            for number in ["0", "123456", "18446744073709551615"] {
                assert_eq!(storage_label(number, lang), number);
            }
            let mut row = Storage { title: "a".repeat(32), path: "synthetic".into(),
                clip_sha256: "b".repeat(64), size: "123".into(), references: "1".into(),
                delete_token: String::new() };
            assert!(storage_known(&row));
            for invalid in ["", "Unknown", "未知", "01", "0", "not-a-count", "18446744073709551616"] {
                row.references = invalid.into();
                assert!(!storage_known(&row));
                if !matches!(invalid, "" | "Unknown" | "未知") {
                    assert_eq!(storage_label(invalid, lang), invalid);
                }
            }
        }
    }

    use super::{numbered_label, status_label, CLIP_WORDS, MASK_WORDS, CLIP_STATUSES, REVIEW_STATUSES};

    #[test]
    fn generated_labels_follow_language_and_keep_identity() {
        for (lang, clip, mask, authorized, pending) in [
            (0, "Clip 2", "Mask 1", "Authorized", "Pending review"),
            (1, "Clip 2", "Mask 1", "Authorised", "Pending review"),
            (2, "片段 2", "遮罩 1", "已授權", "待審閱"),
            (3, "片段 2", "遮罩 1", "已授權", "待檢視"),
            (4, "片段 2", "遮罩 1", "已授权", "待审阅"),
            (0, "Clip 2", "Mask 1", "Authorized", "Pending review"),
        ] {
            assert_eq!(numbered_label("Clip 2", CLIP_WORDS, 1, lang), clip);
            assert_eq!(numbered_label("遮罩 1", MASK_WORDS, 0, lang), mask);
            assert_eq!(status_label("Authorised", &CLIP_STATUSES, lang), authorized);
            assert_eq!(status_label("待檢視", &REVIEW_STATUSES, lang), pending);
            for value in ["My Clip 2", "Clip 02", "Clip 3", "/private/Clip 2"] {
                assert_eq!(numbered_label(value, CLIP_WORDS, 1, lang), value);
            }
            assert_eq!(status_label("custom status", &REVIEW_STATUSES, lang), "custom status");
        }
        assert_eq!(status_label("已拒絕", &REVIEW_STATUSES, 1), "Rejected");
        assert_eq!(status_label("Corrected", &REVIEW_STATUSES, 3), "已修正");
    }
}

#[cfg(test)]
mod scene_cue_rows {
    use super::{LocalCue, Moment};
    use super::super::video_features::{CenterTrace, PatchCue, PatchCues, RegionCue};

    #[test]
    fn trace_preserves_local_cues_and_localizes_the_estimate() {
        let moment = Moment { frame_ms: 500, start_ms: 0, end_ms: 1000, change_milli: 25, dx: None, dy: None };
        let motion = RegionCue { dx_px: 8, dy_px: -8, change_milli: 125, elapsed_ms: 40 };
        let patches = PatchCues([Some(PatchCue { grid_x: 2, grid_y: 3, motion }), None]);
        let trace = CenterTrace { anchor: 4, first_ms: 400, at_ms: 500, frames: 3, dx_px: 0, dy_px: -8 };
        for (lang, title, axes) in [
            (0, "Texture movement estimate", "right/down positive"),
            (1, "Texture movement estimate", "right/down positive"),
            (2, "紋理移動估計", "向右／下為正"),
            (3, "紋理移動估算", "向右／下為正"),
            (4, "纹理移动估计", "向右／下为正"),
        ] {
            let base = moment.row(lang, LocalCue::Patches(Some(motion), patches));
            let row = moment.row(lang, LocalCue::Trace(Some(motion), patches, trace));
            assert_eq!(base.title, row.title);
            assert_eq!(base.status, row.status);
            assert!(row.detail.as_str().starts_with(base.detail.as_str()));
            for text in [title, axes, "(6, 6)", "400→500 ms", "3", "+0", "-8"] {
                assert!(row.detail.as_str().contains(text));
            }
            let unknown = moment.row(lang, LocalCue::Trace(None, patches, trace));
            assert!(unknown.detail.as_str().contains(title));
            assert!(unknown.detail.as_str().contains("(2, 3)"));
        }
        let corner = CenterTrace { anchor: 0, ..trace };
        assert!(moment.row(0, LocalCue::Trace(None, PatchCues::default(), corner)).detail.as_str().contains("(3, 3)"));
        let invalid = CenterTrace { anchor: 9, ..trace };
        assert_eq!(moment.row(0, LocalCue::Trace(None, PatchCues::default(), invalid)).detail,
            moment.row(0, LocalCue::Patches(None, PatchCues::default())).detail);
        let zero = CenterTrace { dx_px: 0, dy_px: 0, ..trace };
        assert!(moment.row(0, LocalCue::Trace(None, PatchCues::default(), zero)).detail.as_str().contains("dx +0 / dy +0"));
        for bad in [CenterTrace { at_ms: 499, ..trace }, CenterTrace { frames: 2, ..trace },
            CenterTrace { first_ms: 501, ..trace }, CenterTrace { first_ms: 499, ..trace }] {
            assert_eq!(moment.row(0, LocalCue::Trace(Some(motion), patches, bad)).detail,
                moment.row(0, LocalCue::Patches(Some(motion), patches)).detail);
        }
    }

    #[test]
    fn trace_directions_match_selector_and_keep_grid_and_displacement() {
        let moment = Moment { frame_ms: 500, start_ms: 0, end_ms: 1000, change_milli: 25, dx: None, dy: None };
        let trace = CenterTrace { anchor: 4, first_ms: 400, at_ms: 500, frames: 3, dx_px: 10, dy_px: -8 };
        let labels = [
            ("Top left", "Top left", "左上", 3, 3),
            ("Top", "Top", "上方", 6, 3),
            ("Top right", "Top right", "右上", 9, 3),
            ("Left", "Left", "左方", 3, 6),
            ("Center", "Centre", "中央", 6, 6),
            ("Right", "Right", "右方", 9, 6),
            ("Bottom left", "Bottom left", "左下", 3, 9),
            ("Bottom", "Bottom", "下方", 6, 9),
            ("Bottom right", "Bottom right", "右下", 9, 9),
        ];
        for (anchor, (us, gb, zh, x, y)) in labels.into_iter().enumerate() {
            for (lang, direction, grid) in [
                (0, us, "Start grid (0-based)"), (1, gb, "Start grid (0-based)"),
                (2, zh, "起點格子（從 0 起）"), (3, zh, "起點格子（由 0 起）"),
                (4, zh, "起点格子（从 0 起）"),
            ] {
                let t = CenterTrace { anchor: anchor as u8, ..trace };
                let row = moment.row(lang, LocalCue::Trace(None, PatchCues::default(), t));
                let detail = row.detail.as_str();
                assert!(detail.contains(&format!("{direction} · {grid}: ({x}, {y})")));
                assert!(detail.contains("400→500 ms"));
                assert!(detail.contains("dx +10 / dy -8"));
            }
        }
        for anchor in [9, 255] {
            let invalid = CenterTrace { anchor, ..trace };
            assert_eq!(moment.row(0, LocalCue::Trace(None, PatchCues::default(), invalid)).detail,
                moment.row(0, LocalCue::Patches(None, PatchCues::default())).detail);
        }
    }

    #[test]
    fn patches_are_localized_and_do_not_change_the_moment() {
        let moment = Moment { frame_ms:500, start_ms:0, end_ms:1000, change_milli:25, dx:None, dy:None };
        let motion = RegionCue { dx_px:8, dy_px:-8, change_milli:125, elapsed_ms:40 };
        let patches = PatchCues([Some(PatchCue { grid_x:2, grid_y:3, motion }), None]);
        for (lang, label, disclaimer) in [
            (0, "Local patch estimate", "It does not identify a person or object."),
            (1, "Local patch estimate", "It does not identify a person or object."),
            (2, "局部區塊估計", "無法識別人物或物件。"),
            (3, "局部區塊估算", "無法識別人物或物件。"),
            (4, "局部区块估计", "无法识别人物或物体。"),
        ] {
            let plain = moment.row(lang, LocalCue::Unknown);
            let row = moment.row(lang, LocalCue::Patches(None, patches));
            assert_eq!(plain.title, row.title); assert_eq!(plain.status, row.status);
            for text in [label, disclaimer, "(2, 3)", "460→500 ms", "+8", "-8"] {
                assert!(row.detail.as_str().contains(text));
            }
            assert!(!plain.detail.as_str().contains(label));
        }
        let invalid = PatchCues([Some(PatchCue { grid_x:2, grid_y:3,
            motion:RegionCue { elapsed_ms:501, ..motion } }), None]);
        assert_eq!(moment.row(0, LocalCue::Unknown).detail,
            moment.row(0, LocalCue::Patches(None, invalid)).detail);
    }

    #[test]
    fn local_details_are_optional_and_localized() {
        let moment = Moment { frame_ms:500, start_ms:0, end_ms:1000, change_milli:25, dx:None, dy:None };
        let cue = RegionCue { dx_px:8, dy_px:-8, change_milli:125, elapsed_ms:40 };
        for (lang, estimate, unknown) in [
            (0, "Central region estimate", "Central region cannot be confirmed"),
            (1, "Central region estimate", "Central region cannot be confirmed"),
            (2, "中央區域估計", "無法確認中央區域"),
            (3, "中央區域估算", "無法確認中央區域"),
            (4, "中央区域估计", "无法确认中央区域"),
        ] {
            let base = moment.row(lang, LocalCue::NoHistory);
            let shown = moment.row(lang, LocalCue::Estimate(cue));
            let missing = moment.row(lang, LocalCue::Unknown);
            assert!(!base.detail.as_str().contains(estimate));
            assert!(shown.detail.as_str().contains(estimate));
            assert!(shown.detail.as_str().contains("460→500 ms"));
            assert!(shown.detail.as_str().contains("+8"));
            assert!(shown.detail.as_str().contains("-8"));
            assert!(missing.detail.as_str().ends_with(unknown));
            assert_eq!(base.title, shown.title);
            assert_eq!(base.status, shown.status);
        }
        for (lang, disclaimer) in [
            (0, "It does not identify a person or object."),
            (1, "It does not identify a person or object."),
            (2, "無法識別人物或物件。"), (3, "無法識別人物或物件。"), (4, "无法识别人物或物体。"),
        ] {
            assert!(moment.row(lang, LocalCue::Estimate(cue)).detail.as_str().contains(disclaimer));
            assert!(!moment.row(lang, LocalCue::NoHistory).detail.as_str().contains(disclaimer));
        }
        let invalid = RegionCue { elapsed_ms:501, ..cue };
        assert!(moment.row(0, LocalCue::Estimate(invalid)).detail.as_str()
            .ends_with("Central region cannot be confirmed"));
    }
}
