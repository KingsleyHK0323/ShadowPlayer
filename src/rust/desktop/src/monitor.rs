//! Explicitly authorized, local-only Monitor controller and bounded frame analysis.
//! OpenAI-Codex_Capture
//! OpenAI-Codex_FrameAge
//! OpenAI-Codex_VisualCapture
//! OpenAI-Codex_VisualAuthorization
//! OpenAI-Codex_MonitorStatus
//! OpenAI-Codex_DirectionIntegration
//! OpenAI-Codex_DirectionRevocation
//! OpenAI-Codex_FrameAnalysis
//! OpenAI-Codex_LiveStatus
//! OpenAI-Codex_RateTruthW
//! OpenAI-Codex_MonitorScopeAP
//! OpenAI-Codex_SourceCode04
//! OpenAI-Codex_main_regression

use crate::cadence::{Cadence, Due, Rates, Stats};
use crate::messages::tr;
use crate::shell::v3_runtime::{InputLease, RuntimeBus, RuntimeError};
use crate::worker::Worker;
use crate::{Desk, DeskWindow};
use serde_json::{json, Value};
use slint::ComponentHandle;
use std::sync::{mpsc, Arc};
use std::time::{Duration, Instant};

// Request start is a conservative lower bound on capture time. A single
// capture allows initial engine/window setup; live previews expire sooner.
const LIVE_MAX_AGE_NS: u64 = 250_000_000;
const ONCE_MAX_AGE_NS: u64 = 10_000_000_000;

// OpenAI-Codex_MonitorConsentAH: Describe the actual capture and local processing order.
fn authorization_detail(lang: i32) -> slint::SharedString {
    tr(lang,
        "Capture briefly reads the full selected window locally, then crops and masks it. Review the region and masks. Stop or focus loss revokes access.",
        "Capture briefly reads the full selected window locally, then crops and masks it. Review the region and masks. Stop or focus loss revokes access.",
        "擷取會先在本機暫讀完整所選視窗，再裁切及施加遮罩。請檢查範圍及遮罩。停止或失焦會撤銷存取。",
        "擷取會先在本機暫讀完整所選視窗，再裁切及套用遮罩。請檢查範圍及遮罩。停止或失焦會撤銷存取。",
        "捕获会先在本机暂读完整所选窗口，再裁剪并应用遮罩。请检查范围和遮罩。停止或失焦会撤销访问。")
}

fn frame_max_age(once: bool) -> u64 {
    if once { ONCE_MAX_AGE_NS } else { LIVE_MAX_AGE_NS }
}

fn frame_fresh(started_ns: u64, now_ns: u64, once: bool) -> bool {
    now_ns.checked_sub(started_ns).is_some_and(|age| age <= frame_max_age(once))
}

// A displayed still is usable only for the request that produced it.
fn single_frame_current(started: Option<u64>, displayed: Option<u64>, now: u64) -> bool {
    matches!((started, displayed), (Some(a), Some(b)) if a == b && frame_fresh(a, now, true))
}

#[path = "bar_reader.rs"]
mod bar_reader;
#[path = "digit_reader.rs"]
mod digit_reader;
#[path = "visual_project.rs"]
mod visual_project;
#[path = "direction.rs"]
mod direction;

// OpenAI-Codex_FrameProbeHook: expose synthetic analysis measurements to tests only.
#[cfg(test)]
#[path = "frame_metrics.rs"]
mod frame_metrics;
use bar_reader::BarReader;
use digit_reader::DigitReader;
use visual_project::{VisualFrame, VisualProject};
use direction::{DirectionFrame, DirectionGate};

// OpenAI-Codex_Readback

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Rect { x: u32, y: u32, w: u32, h: u32 }

impl Rect {
    fn valid(self, w: u32, h: u32) -> bool {
        self.w > 0 && self.h > 0 && self.x < w && self.y < h
            && self.w <= w - self.x && self.h <= h - self.y
    }
    fn value(self) -> Value { json!([self.x, self.y, self.w, self.h]) }
    fn intersect(self, other: Self) -> Option<Self> {
        let x = self.x.max(other.x);
        let y = self.y.max(other.y);
        let r = (self.x + self.w).min(other.x + other.w);
        let b = (self.y + self.h).min(other.y + other.h);
        (x < r && y < b).then_some(Self { x, y, w: r.saturating_sub(x), h: b.saturating_sub(y) })
    }
}

fn parse_rect(value: &str, width: u32, height: u32) -> Option<Rect> {
    let mut parts = value.split(',');
    let mut next = || {
        let s = parts.next()?;
        if s.is_empty() || !s.bytes().all(|b| b.is_ascii_digit()) { return None; }
        s.parse::<u32>().ok()
    };
    let rect = Rect { x: next()?, y: next()?, w: next()?, h: next()? };
    if parts.next().is_some() || !rect.valid(width, height) { return None; }
    Some(rect)
}

// Selection coordinates are in the displayed, reduced image. Round outward
// when mapping to the authorized region so a mask never loses edge pixels.
fn project_to_source(r: Rect, image: (u32, u32), source: (u32, u32)) -> Option<Rect> {
    let (iw, ih) = image;
    let (sw, sh) = source;
    if !r.valid(iw, ih) || sw == 0 || sh == 0 { return None; }
    let floor = |n: u32, a: u32, b: u32| (u64::from(n) * u64::from(a) / u64::from(b)) as u32;
    let ceil = |n: u32, a: u32, b: u32| {
        ((u64::from(n) * u64::from(a) + u64::from(b) - 1) / u64::from(b)) as u32
    };
    let x = floor(r.x, sw, iw);
    let y = floor(r.y, sh, ih);
    let right = ceil(r.x + r.w, sw, iw);
    let bottom = ceil(r.y + r.h, sh, ih);
    Some(Rect { x, y, w: right - x, h: bottom - y })
}

fn projected_mask(r: Rect, source: (u32, u32), image: (u32, u32)) -> Option<Rect> {
    project_to_source(r, source, image)
}

#[derive(Clone, Copy, Default, Debug, PartialEq, Eq)]
struct Cell { pixels: u64, changed: u64, intensity: u64 }

#[derive(Debug)]
struct Analysis {
    rgb: Arc<Vec<u8>>,
    key: Cell,
    grid: Option<Vec<Cell>>,
    compared: bool,
}

// Fixed messages only. Labels, paths and numeric results are never translated.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum MonitorText {
    ContextChanged,
    Emergency,
    WindowMode,
    LibraryMode,
    NoGame,
    CaptureUnavailable,
    AccessEnded,
    ScopeChanged,
    SourceChanged,
    RevokedList,
    Revoked,
    SingleExpired,
    LiveExpired,
    LiveResumed,
    Authorized,
    Listing,
    NoSources,
    SourcesListed,
    WindowSelected,
    DirectionRefused,
    DirectionUnknown,
    ReleaseUncertain,
    DirectionWaiting,
    VisualConsumed,
    Ready,
    Stopped,
    FocusLost,
    ReadRefused,
    Taught,
}
impl MonitorText {
    fn words(self) -> [&'static str; 5] {
        match self {
            Self::ContextChanged => ["Game or window context changed. Access ended. Select the source and review permission again.", "Game or window context changed. Access ended. Select the source and review permission again.", "遊戲或視窗情境已變更，存取已停止。請重新選取來源並檢閱授權。", "遊戲或視窗情境已變更，存取已停止。請重新選取來源並檢閱授權。", "游戏或窗口情境已更改，访问已停止。请重新选择来源并查看授权。"],
            Self::Emergency => ["Emergency stop is active. Unlock it before requesting new access.", "Emergency stop is active. Unlock it before requesting new access.", "緊急停止已啟用。解除後須重新要求授權。", "緊急停止已啟用。解除後須重新要求授權。", "紧急停止已启用。解除后须重新请求授权。"],
            Self::WindowMode => ["Window-only mode. Choose and verify the actual window yourself.", "Window-only mode. Choose and verify the actual window yourself.", "僅視窗模式。請自行選取並核對實際視窗。", "僅視窗模式。請自行選取並核對實際視窗。", "仅窗口模式。请自行选择并核对实际窗口。"],
            Self::LibraryMode => ["Library context selected. Verify the game in the chosen window before granting access.", "Library context selected. Verify the game in the chosen window before granting access.", "已選遊戲庫情境。授權前請核對所選視窗內的遊戲。", "已選遊戲庫情境。授權前請核對所選視窗內的遊戲。", "已选择游戏库情境。授权前请核对所选窗口内的游戏。"],
            Self::NoGame => ["No valid library game is selected. Select a game in the library or use window-only mode.", "No valid library game is selected. Select a game in the library or use window-only mode.", "尚未選取有效的遊戲庫項目。請先選取遊戲，或使用僅視窗模式。", "尚未選取有效的遊戲庫項目。請先選取遊戲，或使用僅視窗模式。", "尚未选择有效的游戏库项目。请先选择游戏，或使用仅窗口模式。"],
            Self::CaptureUnavailable => ["Capture is unavailable. Access ended. Check the window and platform support before authorizing again.", "Capture is unavailable. Access ended. Check the window and platform support before authorising again.", "無法擷取，存取已停止。請檢查視窗及平台支援，再重新授權。", "無法擷取，存取已停止。請檢查視窗及平台支援，再重新授權。", "无法捕获，访问已停止。请检查窗口及平台支持，再重新授权。"],
            Self::AccessEnded => ["Monitor access ended. List sources and review permission again.", "Monitor access ended. List sources and review permission again.", "監控存取已停止。請重新列出來源並檢閱授權。", "監控存取已停止。請重新列出來源並檢閱授權。", "监控访问已停止。请重新列出来源并查看授权。"],
            Self::SourceChanged => ["The window source changed. Select it again and review the region, masks and permission.", "The window source changed. Select it again and review the region, masks and permission.", "視窗來源已變更。請重新選取並檢查範圍、遮罩及授權。", "視窗來源已變更。請重新選取並檢查範圍、遮罩及授權。", "窗口来源已更改。请重新选择并检查范围、遮罩及授权。"],
            Self::ScopeChanged => ["Scope changed. List sources, select the window and review permission again.", "Scope changed. List sources, select the window and review permission again.", "範圍已變更。請重新列出來源、選取視窗並檢閱授權。", "範圍已變更。請重新列出來源、選取視窗並檢閱授權。", "范围已更改。请重新列出来源、选择窗口并查看授权。"],
            Self::RevokedList => ["Access revoked. List sources to choose another window.", "Access revoked. List sources to choose another window.", "已撤銷存取。請重新列出來源以選取其他視窗。", "已撤銷存取。請重新列出來源以選取其他視窗。", "已撤销访问。请重新列出来源以选择其他窗口。"],
            Self::Revoked => ["Access revoked.", "Access revoked.", "已撤銷存取。", "已撤銷存取。", "已撤销访问。"],
            Self::SingleExpired => ["The single frame expired. Capture another frame when ready.", "The single frame expired. Capture another frame when ready.", "單幀已逾期。準備好後請重新擷取。", "單幀已逾期。準備好後請重新擷取。", "单帧已过期。准备好后请重新捕获。"],
            Self::LiveExpired => ["Frame expired. Waiting for a fresh frame.", "Frame expired. Waiting for a fresh frame.", "影格已逾期。正在等候新影格。", "影格已逾期。正在等候新影格。", "帧已过期。正在等待新帧。"],
            Self::LiveResumed => ["Fresh frame received. Monitoring resumed.", "Fresh frame received. Monitoring resumed.", "已收到新影格。監控已恢復。", "已收到新影格。監控已恢復。", "已收到新帧。监控已恢复。"],
            Self::Authorized => ["Access authorized. Capture only when requested.", "Access authorised. Capture only when requested.", "已授權。只在要求時擷取。", "已授權。只在要求時擷取。", "已授权。仅在请求时捕获。"],
            Self::Listing => ["Listing visible sources…", "Listing visible sources…", "正在列出可見來源…", "正在列出可見來源…", "正在列出可见来源…"],
            Self::NoSources => ["No visible sources found. Open the target window, then list sources again.", "No visible sources found. Open the target window, then list sources again.", "找不到可見來源。請開啟目標視窗，再重新列出來源。", "找不到可見來源。請開啟目標視窗，再重新列出來源。", "未找到可见来源。请打开目标窗口，再重新列出来源。"],
            Self::SourcesListed => ["Sources listed. Select a window, then review and authorize it.", "Sources listed. Select a window, then review and authorise it.", "已列出來源。請選取視窗，再檢閱並授權。", "已列出來源。請選取視窗，再檢閱並授權。", "已列出来源。请选择窗口，再查看并授权。"],
            Self::DirectionRefused => ["Direction was not sent. Capture a new single frame before trying again.", "Direction was not sent. Capture a new single frame before trying again.", "方向要求未送出。再次嘗試前請擷取新單幀。", "方向要求未送出。再次嘗試前請擷取新單幀。", "方向请求未发送。再次尝试前请捕获新单帧。"],
            Self::VisualConsumed => ["This still was used. Capture another single frame before a direction or visual request.", "This still was used. Capture another single frame before a direction or visual request.", "此單幀已使用。要求方向或視覺讀值前，請重新擷取單幀。", "此單幀已使用。要求方向或視覺讀值前，請重新擷取單幀。", "此单帧已使用。请求方向或视觉读值前，请重新捕获单帧。"],
            Self::DirectionWaiting => ["Direction requested. Waiting for the receipt; access is revoked.", "Direction requested. Waiting for the receipt; access is revoked.", "已要求方向輸入。正在等候回條；存取已撤銷。", "已要求方向輸入。正在等候回條；存取已撤銷。", "已请求方向输入。正在等待回执，访问已撤销。"],
            Self::DirectionUnknown => ["Direction outcome is unknown. Check the target before making a new request.", "Direction outcome is unknown. Check the target before making a new request.", "方向結果不明。提出新要求前請檢查目標。", "方向結果不明。提出新要求前請檢查目標。", "方向结果不明。发出新请求前请检查目标。"],
            Self::ReleaseUncertain => ["Access ended, but input release could not be confirmed. Check the target and release any held input before requesting access again.", "Access ended, but input release could not be confirmed. Check the target and release any held input before requesting access again.", "存取已停止，但無法確認輸入已釋放。請檢查目標並放開任何仍按住的輸入，再重新要求授權。", "存取已停止，但無法確認輸入已釋放。請檢查目標並放開任何仍按住的輸入，再重新要求授權。", "访问已停止，但无法确认输入已释放。请检查目标并松开任何仍按住的输入，再重新请求授权。"],
            Self::WindowSelected => ["Window selected. Review the scope before authorizing access.", "Window selected. Review the scope before authorising access.", "已選取視窗。請先檢閱範圍，再授權存取。", "已選取視窗。請先檢閱範圍，再授權存取。", "已选择窗口。请先查看范围，再授权访问。"],
            Self::Ready => ["Ready.", "Ready.", "已就緒。", "已就緒。", "已就绪。"],
            Self::Stopped => ["Stopped.", "Stopped.", "已停止。", "已停止。", "已停止。"],
            Self::FocusLost => ["Paused and access revoked after focus loss.", "Paused and access revoked after focus loss.", "失去焦點，已暫停並撤銷存取。", "失去焦點，已暫停並撤銷存取。", "失去焦点，已暂停并撤销访问。"],
            Self::ReadRefused => ["Cannot read reliably. Capture a new single frame, then select and teach the complete bar or digit strip.", "Cannot read reliably. Capture a new single frame, then select and teach the complete bar or digit strip.", "無法可靠讀取。請重新擷取單幀，再選取完整進度條或數字列教學。", "無法可靠讀取。請重新擷取單幀，再選取完整進度條或數字列教學。", "无法可靠读取。请重新捕获单帧，再选择完整进度条或数字条教学。"],
            Self::Taught => ["Sample taught. Capture another single frame before reading.", "Sample taught. Capture another single frame before reading.", "已教導樣本。讀值前請再擷取一張單幀。", "已教導樣本。讀值前請再擷取一張單幀。", "已教学样本。读值前请再捕获一张单帧。"],
        }
    }
    fn render(self, lang: i32) -> slint::SharedString {
        let w = self.words();
        tr(lang, w[0], w[1], w[2], w[3], w[4])
    }
    fn matches(self, text: &str) -> bool {
        self.words().iter().any(|word| *word == text)
    }
    fn from_reading(text: &str) -> Option<Self> {
        [Self::ReadRefused, Self::Taught, Self::SingleExpired]
            .into_iter().find(|message| message.matches(text))
    }
}

// A completed live measurement remains current for at most two seconds.
const RATE_FRESH_NS: u64 = 2_000_000_000;

#[derive(Default)]
struct RateTruth {
    completed_ns: Option<u64>,
}

impl RateTruth {
    fn record(&mut self, measured: bool, stats: Stats, now_ns: u64) -> bool {
        let valid = measured && stats.key_count > 0 && stats.full_count > 0
            && stats.full_count <= stats.key_count && stats.key_count <= stats.received
            && stats.key_hz.is_finite() && stats.full_hz.is_finite()
            && stats.key_hz > 0.0 && stats.full_hz > 0.0
            && stats.key_hz <= f64::from(f32::MAX) && stats.full_hz <= f64::from(f32::MAX);
        self.completed_ns = valid.then_some(now_ns);
        valid
    }

    fn expire(&mut self, now_ns: u64) -> bool {
        if self.completed_ns.is_some_and(|completed|
            now_ns.checked_sub(completed).is_none_or(|age| age >= RATE_FRESH_NS))
        {
            self.completed_ns = None;
            return true;
        }
        false
    }
}

// Reuse the displayed numeric snapshot without advancing the clock or cadence.
struct ReportInfo {
    stats: Stats,
    measured: bool,
    rates: Rates,
    key: Cell,
    compared: bool,
    grid: Option<Vec<Cell>>,
    frame_gaps: u64,
    paint_skips: u64,
    preview_expired: u64,
}
impl ReportInfo {
    fn render(&self, lang: i32) -> slint::SharedString {
        let baseline = if self.compared {
            tr(lang, "Compared with previous frame", "Compared with previous frame",
                "已與前一幀比較", "已與前一幀比較", "已与前一帧比较")
        } else {
            tr(lang, "Baseline frame", "Baseline frame", "基準幀", "基準幀", "基准帧")
        };
        let labels = tr(lang, "Target key/full analysis; completed key/full analysis; skipped (cadence/source/abandoned); display coalesced",
            "Target key/full analysis; completed key/full analysis; skipped (cadence/source/abandoned); display coalesced",
            "目標關鍵／完整分析；已完成關鍵／完整分析；略過（節奏／來源／中止）；合併顯示",
            "目標關鍵／完整分析；已完成關鍵／完整分析；略過（節奏／來源／中止）；合併顯示",
            "目标关键／完整分析；已完成关键／完整分析；跳过（节奏／来源／中止）；合并显示");
        let summary = tr(lang, "Center changed/visible and difference sum; last full grid changed/visible/difference sum",
            "Centre changed/visible and difference sum; last full grid changed/visible/difference sum",
            "中央變動／可見及差值總和；網格變動／可見／差值總和",
            "中央變動／可見及差值總和；網格變動／可見／差值總和",
            "中央变化／可见及差值总和；网格变化／可见／差值总和");
        let grid = self.grid.as_ref().map(|cells| cells.iter()
            .map(|c| format!("{}/{}/{}", c.changed, c.pixels, c.intensity))
            .collect::<Vec<_>>().join(" ")).unwrap_or_default();
        let cadence_skips = self.stats.skipped.saturating_sub(self.stats.source_dropped)
            .saturating_sub(self.stats.abandoned).saturating_sub(self.stats.expired);
        let expired = tr(lang, "Expired analysis / previews", "Expired analysis / previews",
            "逾期分析／預覽", "逾期分析／預覽", "过期分析／预览");
        let measurement = if self.measured {
            format!("{:.1}/{:.1} Hz", self.stats.key_hz, self.stats.full_hz)
        } else {
            tr(lang, "No recent rate measurement", "No recent rate measurement",
                "沒有近期速率量測", "沒有近期速率量測", "没有近期速率测量").to_string()
        };
        format!("{}\n{}: {}/{} Hz; {}; {}/{}/{}; {}\n{}: {}/{}\n{}: {}/{} / {}; {}",
            baseline, labels, self.rates.key, self.rates.full, measurement,
            cadence_skips, self.stats.source_dropped.saturating_add(self.frame_gaps), self.stats.abandoned,
            self.paint_skips, expired, self.stats.expired, self.preview_expired, summary,
            self.key.changed, self.key.pixels, self.key.intensity, grid).into()
    }
}
enum MonitorInfo {
    Report(ReportInfo),
    Expired { analysis: u64, previews: u64 },
}
impl MonitorInfo {
    fn render(&self, lang: i32) -> slint::SharedString {
        match self {
            Self::Report(report) => report.render(lang),
            Self::Expired { analysis, previews } => {
                let label = tr(lang, "Expired analysis / previews", "Expired analysis / previews",
                    "逾期分析／預覽", "逾期分析／預覽", "过期分析／预览");
                format!("{label}: {analysis}/{previews}").into()
            }
        }
    }
    fn matches(&self, text: &str) -> bool {
        (0..5).any(|lang| self.render(lang).as_str() == text)
    }
}


fn nibble(b: u8) -> Option<u8> {
    match b {
        b'0'..=b'9' => Some(b - b'0'),
        b'a'..=b'f' => Some(b - b'a' + 10),
        b'A'..=b'F' => Some(b - b'A' + 10),
        _ => None,
    }
}

fn rgb_len(width: u32, height: u32, source: (u32, u32), masks: &[Rect]) -> Option<usize> {
    if width == 0 || height == 0 || width > 960 || height > 540
        || source.0 == 0 || source.1 == 0 || masks.len() > 64
        || masks.iter().any(|r| !r.valid(source.0, source.1))
    { return None; }
    (width as usize).checked_mul(height as usize)?.checked_mul(3)
}

// OpenAI-Codex_FrameAnalysis: preserve the legacy hex entry point for stills.
fn analyze(hex: &str, width: u32, height: u32, source: (u32, u32),
    masks: &[Rect], previous: Option<&[u8]>, due: Due) -> Option<Analysis>
{
    let bytes = rgb_len(width, height, source, masks)?;
    if hex.len() != bytes.checked_mul(2)? { return None; }
    let mut rgb = Vec::with_capacity(bytes);
    for pair in hex.as_bytes().chunks_exact(2) {
        rgb.push((nibble(pair[0])? << 4) | nibble(pair[1])?);
    }
    analyze_rgb(rgb, width, height, source, masks, previous, due)
}

// A span lies in one grid cell and on one side of the key boundary.
fn span_cell(rgb: &[u8], previous: Option<&[u8]>, start: usize, end: usize) -> Cell {
    let mut cell = Cell { pixels: ((end - start) / 3) as u64, ..Cell::default() };
    if let Some(old) = previous {
        for (pixel, prior) in rgb[start..end].chunks_exact(3).zip(old[start..end].chunks_exact(3)) {
            let delta = pixel[0].abs_diff(prior[0])
                .max(pixel[1].abs_diff(prior[1])).max(pixel[2].abs_diff(prior[2]));
            cell.changed += if delta > 16 { 1 } else { 0 };
            cell.intensity += u64::from(delta);
        }
    }
    cell
}

fn add_cell(to: &mut Cell, cell: Cell) {
    to.pixels += cell.pixels;
    to.changed += cell.changed;
    to.intensity += cell.intensity;
}

fn analyze_span(rgb: &[u8], previous: Option<&[u8]>, width: u32, y: u32,
    mut x: u32, end: u32, cols: u32, row: usize, key_range: Option<(u32, u32)>,
    key: &mut Cell, mut grid: Option<&mut [Cell]>)
{
    while x < end {
        let mut right = end;
        let col = if grid.is_some() {
            let col = ((x + 1) * cols - 1) / width;
            right = right.min((col + 1) * width / cols);
            col as usize
        } else { 0 };
        let in_key = key_range.is_some_and(|(left, right)| x >= left && x < right);
        if let Some((left, key_right)) = key_range {
            if x < left { right = right.min(left); }
            else if x < key_right { right = right.min(key_right); }
        }
        let start_byte = ((y * width + x) * 3) as usize;
        let end_byte = ((y * width + right) * 3) as usize;
        let cell = span_cell(rgb, previous, start_byte, end_byte);
        if in_key { add_cell(key, cell); }
        if let Some(ref mut cells) = grid { add_cell(&mut cells[row * cols as usize + col], cell); }
        x = right;
    }
}

fn analyze_rgb(mut rgb: Vec<u8>, width: u32, height: u32, source: (u32, u32),
    masks: &[Rect], previous: Option<&[u8]>, due: Due) -> Option<Analysis>
{
    let bytes = rgb_len(width, height, source, masks)?;
    if rgb.len() != bytes { return None; }
    let masks: Vec<_> = masks.iter().filter_map(|&r| projected_mask(r, source, (width, height))).collect();
    // Preserve blacked-out previews while excluding masked pixels from counts.
    for r in &masks {
        for y in r.y..r.y + r.h {
            let start = ((y * width + r.x) * 3) as usize;
            let end = start + (r.w * 3) as usize;
            rgb[start..end].fill(0);
        }
    }
    let previous = previous.filter(|p| p.len() == bytes);
    let cols = width.min(8);
    let rows = height.min(6);
    let mut grid = due.full.then(|| vec![Cell::default(); (cols * rows) as usize]);
    let mut key = Cell::default();
    let (x0, x1, y0, y1) = if due.full { (0, width, 0, height) }
        else if due.key { (width / 4, width - width / 4, height / 4, height - height / 4) }
        else { (0, 0, 0, 0) };
    for y in y0..y1 {
        let row = (((y + 1) * rows - 1) / height) as usize;
        let key_range = (due.key && y >= height / 4 && y < height - height / 4)
            .then_some((width / 4, width - width / 4));
        if masks.is_empty() {
            analyze_span(&rgb, previous, width, y, x0, x1, cols, row, key_range,
                &mut key, grid.as_deref_mut());
            continue;
        }
        // Merge at most 64 row intervals without a full-frame exclusion bitmap.
        let mut intervals = [(0u32, 0u32); 64];
        let mut count = 0;
        for r in &masks {
            if y >= r.y && y < r.y + r.h {
                intervals[count] = (r.x, r.x + r.w);
                count += 1;
            }
        }
        intervals[..count].sort_unstable();
        let mut cursor = x0;
        for &(left, right) in &intervals[..count] {
            if left >= x1 { break; }
            if left > cursor {
                analyze_span(&rgb, previous, width, y, cursor, left.min(x1), cols, row, key_range,
                    &mut key, grid.as_deref_mut());
            }
            cursor = cursor.max(right).min(x1);
            if cursor == x1 { break; }
        }
        if cursor < x1 {
            analyze_span(&rgb, previous, width, y, cursor, x1, cols, row, key_range,
                &mut key, grid.as_deref_mut());
        }
    }
    Some(Analysis { rgb: Arc::new(rgb), key, grid, compared: previous.is_some() })
}

enum FramePixels { Hex(String), Rgb(Vec<u8>) }



struct Job {
    generation: u64,
    frame: u64,
    started_ns: u64,
    pixels: FramePixels,
    size: (u32, u32),
    source: (u32, u32),
    masks: Vec<Rect>,
    previous: Option<Arc<Vec<u8>>>,
    due: Due,
}

struct Done { generation: u64, frame: u64, started_ns: u64, due: Due, result: Option<Analysis> }

#[derive(Default)]
struct Analyzer {
    sender: Option<mpsc::SyncSender<Job>>,
    receiver: Option<mpsc::Receiver<Done>>,
    pending: bool,
}

impl Analyzer {
    fn submit(&mut self, job: Job) -> bool {
        if self.pending { return false; }
        if self.sender.is_none() {
            let (tx, rx) = mpsc::sync_channel::<Job>(1);
            let (out, results) = mpsc::sync_channel(1);
            if std::thread::Builder::new().name("shadowplayer-monitor-analysis".into()).spawn(move || {
                while let Ok(job) = rx.recv() {
                    let previous = job.previous.as_deref().map(Vec::as_slice);
                    let result = match job.pixels {
                        FramePixels::Hex(hex) => analyze(&hex, job.size.0, job.size.1, job.source,
                            &job.masks, previous, job.due),
                        FramePixels::Rgb(rgb) => analyze_rgb(rgb, job.size.0, job.size.1, job.source,
                            &job.masks, previous, job.due),
                    };
                    if out.send(Done { generation: job.generation, frame: job.frame,
                        started_ns: job.started_ns, due: job.due, result }).is_err() { break; }
                }
            }).is_err() { return false; }
            self.sender = Some(tx);
            self.receiver = Some(results);
        }
        if self.sender.as_ref().is_some_and(|tx| tx.try_send(job).is_ok()) {
            self.pending = true;
            true
        } else { false }
    }

    fn poll(&mut self) -> Option<Done> {
        if !self.pending { return None; }
        match self.receiver.as_ref()?.try_recv() {
            Ok(done) => { self.pending = false; Some(done) }
            Err(mpsc::TryRecvError::Empty) => None,
            Err(mpsc::TryRecvError::Disconnected) => {
                self.pending = false;
                self.release();
                Some(Done { generation: 0, frame: 0, started_ns: 0, due: Due::default(), result: None })
            }
        }
    }

    fn release(&mut self) {
        // Keep the receiver until the sole in-flight job has returned.
        self.sender.take();
        if !self.pending { self.receiver.take(); }
    }
}

// Capture requests have their own generation. This epoch changes only on a
// new authorization, so a selection can survive another still in the same scope.
#[derive(Default)]
struct AuthorizationGeneration {
    last: u64,
    active: Option<u64>,
}

impl AuthorizationGeneration {
    fn grant(&mut self) -> bool {
        let Some(next) = self.last.checked_add(1) else {
            self.active = None;
            return false;
        };
        self.last = next;
        self.active = Some(next);
        true
    }

    fn revoke(&mut self) {
        self.active = None;
    }

    fn current(&self) -> Option<u64> {
        self.active
    }
}

// Scope IDs stay in memory and never enter the displayed source model.
fn source_list(value: &Value) -> Option<(Vec<String>, Vec<String>)> {
    let object = value.as_object()?;
    if object.len() != 2 { return None; }
    let names = object.get("sources")?.as_array()?;
    let ids = object.get("scope_ids")?.as_array()?;
    if names.len() != ids.len() || names.len() > 128 { return None; }
    let mut out_names = Vec::with_capacity(names.len());
    let mut out_ids = Vec::with_capacity(ids.len());
    for (name, id) in names.iter().zip(ids) {
        let name = name.as_str()?;
        let id = id.as_str()?;
        if name.is_empty() || name.len() > 2048 || id.len() != 64
            || !id.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
            || out_names.iter().any(|n| n == name) || out_ids.iter().any(|i| i == id)
        { return None; }
        out_names.push(name.to_owned());
        out_ids.push(id.to_owned());
    }
    Some((out_names, out_ids))
}

fn matching_source(names: &[String], ids: &[String], name: &str, id: &str) -> Option<usize> {
    if name.is_empty() || id.is_empty() || names.len() != ids.len() { return None; }
    names.iter().zip(ids).position(|(n, i)| n == name && i == id)
}

fn authorization_identity(value: &Value, name: &str, id: &str) -> bool {
    !name.is_empty() && !id.is_empty() && value.as_object().is_some_and(|o| o.len() == 4)
        && value.get("name").and_then(Value::as_str) == Some(name)
        && value.get("scope_id").and_then(Value::as_str) == Some(id)
}

#[derive(Default)]
struct Scope {
    name: String,
    scope_id: String,
    region: Option<Rect>,
    masks: Vec<Rect>,
    size: Option<(u32, u32)>,
}

// OpenAI-Codex_SourceCode04: library identity and OS window identity are separate.
// A library selection cannot prove which game is currently inside a window.
#[derive(Clone, Debug, PartialEq, Eq)]
struct GameContext {
    key: String,
    name: String,
}

impl GameContext {
    fn from_desk(ui: &DeskWindow) -> Self {
        let desk = ui.global::<Desk>();
        Self { key: desk.get_game_key().to_string(), name: desk.get_game_name().to_string() }
    }

    fn valid(&self) -> bool {
        !self.key.is_empty() && self.key.len() <= 512 && !self.key.chars().any(char::is_control)
            && !self.name.trim().is_empty() && self.name.chars().count() <= 256
            && !self.name.chars().any(char::is_control)
    }
}

// A receipt can be displayed only for its original context. This never authorizes input.
fn receipt_context_matches(original: &GameContext, current: &GameContext, emergency: bool) -> bool {
    !emergency && original == current
}

// A stamp identifies the displayed single capture without retaining pixels in a prompt.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct ReadingStamp {
    generation: u64,
    frame: u64,
    serial: u64,
}

#[derive(Clone, Debug, PartialEq, Eq)]
enum TeachSpec {
    Bar(Rect, u8),
    Digits(Rect, String),
}

fn teach_spec(op: &str, value: &str, size: (u32, u32)) -> Option<TeachSpec> {
    if value.len() > 64 { return None; }
    let parts: Vec<_> = value.split(',').collect();
    if parts.len() != 5 { return None; }
    let rect = parse_rect(&parts[..4].join(","), size.0, size.1)?;
    match op {
        "bar-teach" => {
            let dir = match parts[4] { "0" => 0, "1" => 1, "2" => 2, "3" => 3, _ => return None };
            Some(TeachSpec::Bar(rect, dir))
        }
        "digits-teach" if (1..=8).contains(&parts[4].len())
            && parts[4].bytes().all(|b| b.is_ascii_digit()) =>
            Some(TeachSpec::Digits(rect, parts[4].to_owned())),
        _ => None,
    }
}

#[derive(Default)]
struct Readers {
    bar: BarReader,
    digits: DigitReader,
    displayed: Option<ReadingStamp>,
    pending: Option<(ReadingStamp, TeachSpec)>,
    serial: u64,
    bar_frame: Option<u64>,
}

impl Readers {
    fn clear_calibration(&mut self) {
        // Frame serials must not be reused when only a reader is cleared.
        *self = Self { serial: self.serial, ..Self::default() };
    }

    fn hide_frame(&mut self) {
        self.displayed = None;
        self.pending = None;
    }

    fn display(&mut self, generation: u64, frame: u64) -> bool {
        let Some(serial) = self.serial.checked_add(1) else { return false };
        self.serial = serial;
        self.displayed = Some(ReadingStamp { generation, frame, serial });
        self.pending = None;
        true
    }

    fn arm(&mut self, stamp: ReadingStamp, spec: TeachSpec) {
        self.pending = Some((stamp, spec));
    }

    fn confirm(&mut self, stamp: ReadingStamp, spec: &TeachSpec) -> bool {
        if self.pending.as_ref().is_some_and(|(s, p)| *s == stamp && p == spec) {
            self.pending = None;
            true
        } else { false }
    }
}

#[derive(Clone, Copy)]
enum Request { Sources(u64), Authorize(u64), Frame(u64, u64, bool), Visual(u64) }

struct Preview {
    generation: u64,
    started_ns: u64,
    size: (u32, u32),
    rgb: Arc<Vec<u8>>,
}

// A reply may use the consumed identity, but never a changed or expired frame.
fn visual_reply_current(expected: &VisualFrame, current: Option<&VisualFrame>) -> bool {
    current == Some(expected)
}

// A consumed still remains available to validate its own reply, never to submit again.
fn still_available(displayed: Option<ReadingStamp>, consumed: Option<ReadingStamp>) -> bool {
    displayed.is_some() && displayed != consumed
}

// Confirmation never extends the displayed frame lifetime or transfers to another frame.
fn direction_confirmation_current(expected: &DirectionFrame, current: Option<&DirectionFrame>, age: Option<Duration>) -> bool {
    current == Some(expected) && age.is_some_and(|elapsed| elapsed < Duration::from_secs(10))
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum RuntimeState { Current, Busy, Invalid }

fn runtime_state(expected: Option<u64>, observed: Result<u64, RuntimeError>) -> RuntimeState {
    match (expected, observed) {
        (Some(a), Ok(b)) if a == b => RuntimeState::Current,
        (Some(_), Err(RuntimeError::Busy)) => RuntimeState::Busy,
        _ => RuntimeState::Invalid,
    }
}

pub struct Monitor {
    worker: Worker,
    analyzer: Analyzer,
    rates: Rates,
    cadence: Cadence,
    rate_truth: RateTruth,
    origin: Instant,
    generation: u64,
    authorization: AuthorizationGeneration,
    request: Option<(u64, Request)>,
    sources: Vec<String>,
    source_ids: Vec<String>,
    authorization_prompt: Option<(u64, String, String)>,
    index: Option<usize>,
    scope: Scope,
    game_context: Option<GameContext>,
    library_context: bool,
    authorized: bool,
    live: bool,
    once: bool,
    details: bool,
    image_size: Option<(u32, u32)>,
    previous: Option<((u32, u32), Arc<Vec<u8>>)>,
    previous_started_ns: Option<u64>,
    displayed_started_ns: Option<u64>,
    displayed_stamp: Option<ReadingStamp>,
    visual: VisualProject,
    direction: DirectionGate,
    direction_prompt: Option<(DirectionFrame, Instant)>,
    // Keep receipt identity independent of capture, which is cleared on focus loss.
    receipt_context: Option<GameContext>,
    direction_drain: Option<(Instant, bool, u64)>,
    runtime: Option<RuntimeBus>,
    runtime_generation: Option<u64>,
    input_lease: Option<InputLease>,
    release_uncertain: bool,
    pending_visual: Option<VisualFrame>,
    consumed_still: Option<ReadingStamp>,
    pending_preview: Option<Preview>,
    last_preview_ns: Option<u64>,
    displayed_capture_ns: Option<u64>,
    preview_expired: u64,
    waiting_fresh: bool,
    last_grid: Option<Vec<Cell>>,
    info: Option<MonitorInfo>,
    frame_gaps: u64,
    paint_skips: u64,
    last_frame: Option<u64>,
    readers: Readers,
}

impl Default for Monitor {
    fn default() -> Self {
        let rates = Rates::default();
        Self {
            worker: Worker::default(), analyzer: Analyzer::default(), rates,
            cadence: Cadence::new(rates), rate_truth: RateTruth::default(), origin: Instant::now(), generation: 0,
            authorization: AuthorizationGeneration::default(),
            request: None, sources: Vec::new(), source_ids: Vec::new(), authorization_prompt: None,
            index: None, scope: Scope::default(), game_context: None, library_context: false,
            authorized: false, live: false, once: false, details: false,
            image_size: None, previous: None, previous_started_ns: None, displayed_started_ns: None,
            displayed_stamp: None,
            visual: VisualProject::default(), direction: DirectionGate::default(), direction_prompt: None, receipt_context: None, direction_drain: None,
            runtime: None, runtime_generation: None, input_lease: None, release_uncertain: false,
            pending_visual: None, consumed_still: None, pending_preview: None, last_preview_ns: None,
            displayed_capture_ns: None, preview_expired: 0, waiting_fresh: false,
            last_grid: None, info: None, frame_gaps: 0, paint_skips: 0, last_frame: None,
            readers: Readers::default(),
        }
    }
}

impl Monitor {
    fn runtime_state(&self) -> RuntimeState {
        match self.runtime.as_ref() {
            Some(bus) => runtime_state(self.runtime_generation, bus.generation()),
            None => RuntimeState::Invalid,
        }
    }

    fn bind_runtime(&mut self) -> Result<(), RuntimeError> {
        if self.input_lease.is_some() { return Err(RuntimeError::Busy); }
        let bus = RuntimeBus::open()?;
        let generation = bus.generation()?;
        self.runtime = Some(bus);
        self.runtime_generation = Some(generation);
        Ok(())
    }

    fn acquire_direction(&mut self) -> Result<u64, RuntimeError> {
        if self.input_lease.is_some() { return Err(RuntimeError::Busy); }
        let generation = self.runtime_generation.ok_or(RuntimeError::InvalidState)?;
        let bus = self.runtime.as_ref().ok_or(RuntimeError::Unavailable)?;
        if bus.generation()? != generation { return Err(RuntimeError::InvalidState); }
        let lease = bus.try_acquire_input()?;
        if !lease.is_current(bus)? || bus.generation()? != generation {
            return Err(RuntimeError::InvalidState);
        }
        self.input_lease = Some(lease);
        Ok(generation)
    }

    fn runtime_busy(ui: &DeskWindow) {
        crate::messages::publish_status(ui, |lang| tr(lang,
            "Input ownership is temporarily busy. No new request was sent.",
            "Input ownership is temporarily busy. No new request was sent.",
            "輸入所有權暫時忙碌。未送出新請求。", "輸入所有權暫時忙碌。未送出新請求。",
            "输入所有权暂时繁忙。未发送新请求。"));
    }

    fn runtime_message(ui: &DeskWindow) {
        crate::messages::publish_status(ui, |lang| tr(lang,
            "Stop generation changed or input ownership is unavailable. Review and authorize again after the prior request is released.",
            "Stop generation changed or input ownership is unavailable. Review and authorise again after the prior request is released.",
            "停止世代已變更或無法確認輸入所有權。先確認先前請求已釋放，再重新檢閱及授權。",
            "停止世代已變更或無法確認輸入所有權。請先確認先前請求已釋放，再重新檢閱及授權。",
            "停止代次已变更或无法确认输入所有权。请先确认先前请求已释放，再重新查看及授权。"));
    }

    fn context_current(&self, ui: &DeskWindow) -> bool {
        !ui.global::<Desk>().get_emergency()
            && self.game_context.as_ref().is_some_and(|context| {
                *context == GameContext::from_desk(ui) && (!self.library_context || context.valid())
            })
    }

    /// Revoke only monitor-owned state. Keep the bounded receipt channel alive
    /// when a direction request may already have reached the target.
    pub fn revoke_context(&mut self, ui: &DeskWindow) {
        let owned_prompt = self.authorization_prompt.is_some() || self.direction_prompt.is_some();
        self.invalidate(ui, true);
        self.scope = Scope::default();
        if owned_prompt { ui.global::<Desk>().set_confirming(false); }
        if ui.global::<Desk>().get_page() == 1 {
            Self::message(ui, if ui.global::<Desk>().get_emergency() {
                MonitorText::Emergency
            } else { MonitorText::ContextChanged });
        }
    }

    fn now(&self) -> u64 {
        self.origin.elapsed().as_nanos().min(u128::from(u64::MAX)) as u64
    }

    pub fn cancel_direction_prompt(&mut self, ui: &DeskWindow) {
        if self.direction_prompt.take().is_some() {
            self.direction.cancel();
            ui.global::<Desk>().set_confirming(false);
        }
    }

    pub fn cancel_direction(&mut self, ui: &DeskWindow) {
        self.cancel_direction_prompt(ui);
        self.direction.cancel();
        if self.direction_drain.is_some() { self.worker.revoke_direction(); }
    }

    fn invalidate(&mut self, ui: &DeskWindow, clear_sources: bool) {
        self.cancel_direction(ui);
        self.invalidate_capture(ui, clear_sources);
    }

    fn clear_rate(&mut self, ui: &DeskWindow) {
        self.rate_truth = RateTruth::default();
        let desk = ui.global::<Desk>();
        desk.set_rate_fresh(false);
        desk.set_actual_key(0.0);
        desk.set_actual_full(0.0);
        if matches!(self.info.as_ref(), Some(MonitorInfo::Report(report)) if report.measured) {
            if self.info.as_ref().is_some_and(|info| info.matches(desk.get_info().as_str())) {
                desk.set_info("".into());
            }
            self.info = None;
        }
    }

    // A submitted direction owns its worker until the bounded receipt is drained.
    fn invalidate_capture(&mut self, ui: &DeskWindow, clear_sources: bool) {
        self.authorization_prompt = None;
        self.runtime_generation = None;
        self.game_context = None;
        self.clear_rate(ui);
        self.visual.invalidate(ui);
        self.pending_visual = None;
        self.consumed_still = None;
        self.displayed_started_ns = None;
        self.displayed_stamp = None;
        self.clear_readers(ui);
        self.generation = self.generation.saturating_add(1);
        self.authorization.revoke();
        self.cadence.stop();
        self.authorized = false;
        self.live = false;
        self.once = false;
        self.previous = None;
        self.previous_started_ns = None;
        self.pending_preview = None;
        self.last_preview_ns = None;
        self.displayed_capture_ns = None;
        self.preview_expired = 0;
        self.waiting_fresh = false;
        self.last_grid = None;
        self.info = None;
        self.frame_gaps = 0;
        self.paint_skips = 0;
        self.image_size = None;
        self.last_frame = None;
        if self.direction_drain.is_none() { self.worker.cancel(); }
        self.request = None;
        self.analyzer.release();
        let desk = ui.global::<Desk>();
        desk.set_authorized(false);
        desk.set_preview(slint::Image::default());
        desk.set_running(false);
        desk.set_actual_key(0.0);
        desk.set_actual_full(0.0);
        desk.set_info("".into());
        if clear_sources {
            self.sources.clear();
            self.source_ids.clear();
            self.index = None;
            desk.set_sources(slint::ModelRc::new(slint::VecModel::from(Vec::<slint::SharedString>::new())));
            desk.set_source_index(-1);
            desk.set_target_name("".into());
        }
    }

    fn message(ui: &DeskWindow, message: MonitorText) {
        crate::messages::publish_status(ui, |lang| message.render(lang));
    }

    pub fn refresh_language(&self, ui: &DeskWindow) {
        self.visual.refresh_language(ui);
        let desk = ui.global::<Desk>();
        if desk.get_page() != 1 { return; }
        let lang = desk.get_lang();
        if let Some(message) = MonitorText::from_reading(desk.get_reading_result().as_str()) {
            desk.set_reading_result(message.render(lang));
        }
        if let Some(info) = self.info.as_ref() {
            if info.matches(desk.get_info().as_str()) { desk.set_info(info.render(lang)); }
        }
    }

    fn failed(&mut self, ui: &DeskWindow) {
        self.invalidate(ui, true);
        Self::message(ui, MonitorText::AccessEnded);
        ui.global::<Desk>().set_error(true);
    }

    fn submit(&mut self, op: &str, params: Value, kind: Request) -> bool {
        if self.request.is_some() || self.worker.busy() { return false; }
        match self.worker.submit(op, params) {
            Ok(id) => { self.request = Some((id, kind)); true }
            Err(_) => false,
        }
    }

    pub fn configure(&mut self, key: u16, full: u16) -> bool {
        let Ok(rates) = Rates::new(key, full) else { return false };
        if self.authorized || self.live || self.once || self.busy() { return false; }
        self.rates = rates;
        self.cadence = Cadence::new(rates);
        true
    }

    pub fn busy(&self) -> bool {
        self.worker.busy() || self.analyzer.pending || self.visual.busy() || self.direction.busy()
    }

    // The shell must keep ticking for still-frame expiry without marking the UI busy.
    pub fn needs_tick(&self) -> bool {
        self.busy() || self.displayed_started_ns.is_some() || self.direction_prompt.is_some()
            || self.rate_truth.completed_ns.is_some() || self.game_context.is_some()
            || self.input_lease.is_some()
    }

    pub fn stop(&mut self, ui: &DeskWindow) {
        self.invalidate(ui, true);
        self.scope = Scope::default();
    }

    pub fn direction_pending(&self) -> bool {
        self.direction.busy() || self.direction_drain.is_some()
    }

    pub fn focus_lost(&mut self, ui: &DeskWindow) {
        // A submitted request may still need its paired release. Keep only its receipt.
        self.cancel_direction_prompt(ui);
        self.direction.hide_result();
        self.invalidate_capture(ui, true);
        self.scope = Scope::default();
    }

    fn clear_readers(&mut self, ui: &DeskWindow) {
        self.readers.clear_calibration();
        let desk = ui.global::<Desk>();
        desk.set_reading_ready(false);
        desk.set_reading_result("".into());
    }

    fn hide_reading_frame(&mut self, ui: &DeskWindow) {
        self.consumed_still = None;
        self.displayed_started_ns = None;
        self.displayed_stamp = None;
        self.readers.hide_frame();
        let desk = ui.global::<Desk>();
        desk.set_reading_ready(false);
        desk.set_reading_result("".into());
    }

    // The existing preview owns the pixels. The confirmation stores only a
    // stamp and the selection; scope changes invalidate all reader state.
    fn frame_context(&self, ui: &DeskWindow, stamp: ReadingStamp) -> Option<(ReadingStamp, (u32, u32), Vec<Rect>)> {
        let (size, rgb) = self.previous.as_ref()?;
        let source = self.scope.size?;
        if !self.authorized || self.live || self.once || ui.global::<Desk>().get_page() != 1
            || !single_frame_current(self.previous_started_ns, self.displayed_started_ns, self.now())
            || stamp.generation != self.generation || Some(stamp.frame) != self.last_frame
            || Some(*size) != self.image_size || rgb.len() != (size.0 as usize) * (size.1 as usize) * 3
        { return None; }
        let masks = self.scope.masks.iter().map(|&r| projected_mask(r, source, *size))
            .collect::<Option<Vec<_>>>()?;
        Some((stamp, *size, masks))
    }

    fn direction_frame(&self, ui: &DeskWindow) -> Option<DirectionFrame> {
        if !still_available(self.displayed_stamp, self.consumed_still) { return None; }
        let frame = self.visual_frame(ui)?;
        Some(DirectionFrame { generation: frame.generation, frame: frame.frame, serial: frame.serial,
            width: frame.width, height: frame.height, name: self.scope.name.clone() })
    }

    fn direction_action(&mut self, ui: &DeskWindow, direction: &str, confirmed: bool) {
        let desk = ui.global::<Desk>();
        if desk.get_page() != 1 || self.live || self.once || self.busy() || self.request.is_some() {
            if confirmed { self.cancel_direction_prompt(ui); }
            return;
        }
        if !confirmed && self.displayed_stamp.is_some() && !still_available(self.displayed_stamp, self.consumed_still) {
            Self::message(ui, MonitorText::VisualConsumed);
            return;
        }
        let current = self.direction_frame(ui);
        if !confirmed {
            if let Some(frame) = current {
                if self.direction.prepare(ui, frame.clone(), direction) {
                    self.direction_prompt = Some((frame, Instant::now()));
                }
            }
            return;
        }
        let prompt = self.direction_prompt.take();
        let valid = prompt.as_ref().is_some_and(|(frame, opened)| direction_confirmation_current(
            frame, current.as_ref(), Instant::now().checked_duration_since(*opened)));
        let params = if valid { current.as_ref().and_then(|frame| self.direction.confirm(frame, direction)) } else { None };
        let Some(params) = params else {
            self.direction.cancel();
            Self::message(ui, MonitorText::DirectionRefused);
            return;
        };
        // The stop generation was bound at authorization, never at submission.
        // Ownership is held through the exact receipt or confirmed worker shutdown.
        match self.acquire_direction() {
            Ok(_) => (),
            Err(RuntimeError::Busy) => {
                self.direction.cancel();
                Self::runtime_busy(ui);
                return;
            }
            Err(_) => {
                self.direction.cancel();
                self.invalidate_capture(ui, true);
                Self::runtime_message(ui);
                return;
            }
        }
        // Submit only to the current worker, then transfer that same worker to the gate.
        let submitted = match (self.input_lease.as_ref(), self.runtime.as_ref()) {
            (Some(lease), Some(bus)) => self.worker.submit_direction(params, lease, bus),
            _ => Err("runtime_unavailable"),
        };
        let submission_failed = submitted.is_err();
        let transferred = match submitted {
            Ok(id) => {
                let worker = std::mem::take(&mut self.worker);
                if let Err(worker) = self.direction.wait(worker, id) {
                    // The request may already be in flight. Drain without resubmitting or cancelling it.
                    worker.revoke_direction();
                    self.worker = worker;
                    self.direction_drain = Some((Instant::now(), false, id));
                    self.direction.cancel();
                    false
                } else { true }
            }
            Err(_) => {
                self.input_lease = None;
                self.direction.cancel();
                false
            }
        };
        let context = self.game_context.clone();
        self.invalidate_capture(ui, true);
        // A submitted request remains bound to its game until its receipt drains.
        if transferred || self.direction_drain.is_some() {
            self.receipt_context = context.clone();
            self.game_context = context;
        }
        self.scope = Scope::default();
        Self::message(ui, if submission_failed { MonitorText::DirectionRefused }
            else if transferred { MonitorText::DirectionWaiting } else { MonitorText::DirectionUnknown });
    }

    fn reading_context(&self, ui: &DeskWindow) -> Option<(ReadingStamp, (u32, u32), Vec<Rect>)> {
        self.frame_context(ui, self.readers.displayed?)
    }

    // Clearing bar or digit calibration must not consume the visual frame.
    // Only projected mask bounds and frame identity leave the monitor controller.
    fn visual_frame(&self, ui: &DeskWindow) -> Option<VisualFrame> {
        let (stamp, (width, height), masks) = self.frame_context(ui, self.displayed_stamp?)?;
        Some(VisualFrame {
            generation: self.authorization.current()?, frame: stamp.frame, serial: stamp.serial, width, height,
            masks: masks.iter().map(|r| [r.x, r.y, r.x + r.w, r.y + r.h]).collect(),
        })
    }

    fn expire_displayed_still(&mut self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        if self.readers.pending.is_some() && desk.get_confirming() {
            desk.set_confirming(false);
        }
        self.previous = None;
        self.previous_started_ns = None;
        self.pending_preview = None;
        self.last_grid = None;
        self.last_preview_ns = None;
        self.hide_reading_frame(ui);
        desk.set_preview(slint::Image::default());
        desk.set_reading_result(MonitorText::SingleExpired.render(desk.get_lang()));
        Self::message(ui, MonitorText::SingleExpired);
    }

    fn reading_refused(&mut self, ui: &DeskWindow) {
        self.clear_readers(ui);
        let desk = ui.global::<Desk>();
        desk.set_reading_result(MonitorText::ReadRefused.render(desk.get_lang()));
    }

    fn reading_action(&mut self, ui: &DeskWindow, op: &str, value: &str, confirmed: bool) {
        if op == "readers-clear" {
            if value.is_empty() { self.clear_readers(ui); }
            return;
        }
        let Some((stamp, size, masks)) = self.reading_context(ui) else {
            // A late confirmation must never clear a newer selection or calibration.
            if !confirmed { self.reading_refused(ui); }
            return;
        };
        let desk = ui.global::<Desk>();
        if op == "bar-teach" || op == "digits-teach" {
            let Some(spec) = teach_spec(op, value, size) else {
                if !confirmed { self.reading_refused(ui); }
                return;
            };
            let rect = match &spec { TeachSpec::Bar(r, _) | TeachSpec::Digits(r, _) => *r };
            if masks.iter().any(|&mask| rect.intersect(mask).is_some()) {
                if !confirmed { self.reading_refused(ui); }
                return;
            }
            if !confirmed {
                let lang = desk.get_lang();
                desk.set_prompt(tr(lang, "Confirm reading sample?", "Confirm reading sample?",
                    "確認讀值樣本？", "確認讀值樣本？", "确认读值样本？"));
                let detail = match &spec {
                    TeachSpec::Bar(_, _) => tr(lang,
                        "Confirm the fill start and background end in this direction. No new capture is started.",
                        "Confirm the fill start and background end in this direction. No new capture is started.",
                        "請確認此方向的起點為填滿色、終點為背景色。不會開始新擷取。",
                        "請確認此方向的起點為填滿色、終點為背景色。不會開始新擷取。",
                        "请确认此方向的起点为填充色、终点为背景色。不会开始新捕获。"),
                    TeachSpec::Digits(_, _) => tr(lang,
                        "Confirm the exact digits shown in the selected strip. No new capture is started.",
                        "Confirm the exact digits shown in the selected strip. No new capture is started.",
                        "請確認所選數字列顯示的完整數字。不會開始新擷取。",
                        "請確認所選數字列顯示的完整數字。不會開始新擷取。",
                        "请确认所选数字条显示的完整数字。不会开始新捕获。"),
                };
                self.readers.arm(stamp, spec);
                desk.set_prompt_detail(format!("{}\n{}", detail, value).into());
                desk.set_confirm_label(tr(lang, "Teach", "Teach", "教學", "教學", "教学"));
                desk.set_confirming(true);
                return;
            }
            if !self.readers.confirm(stamp, &spec) { return; }
            let Some((_, frame)) = self.previous.as_ref() else { return };
            let rgb = frame.as_slice();
            let mask_boxes: Vec<_> = masks.iter().map(|r| [r.x, r.y, r.w, r.h]).collect();
            let result = match spec {
                TeachSpec::Bar(r, direction) => self.readers.bar.calibrate(
                    rgb, size.0, size.1, [r.x, r.y, r.w, r.h], &mask_boxes, direction, true
                ).map(|_| { self.readers.bar_frame = Some(stamp.serial); }),
                TeachSpec::Digits(r, digits) => self.readers.digits.teach(
                    rgb, size.0, size.1, [r.x, r.y, r.w, r.h], &mask_boxes,
                    &digits, true, stamp.serial),
            };
            if result.is_err() { self.reading_refused(ui); }
            else {
                desk.set_reading_result(MonitorText::Taught.render(desk.get_lang()));
            }
            return;
        }
        if !value.is_empty() || confirmed { return; }
        self.readers.pending = None;
        desk.set_reading_result("".into());
        let Some((_, frame)) = self.previous.as_ref() else { return };
        let rgb = frame.as_slice();
        let mask_boxes: Vec<_> = masks.iter().map(|r| [r.x, r.y, r.w, r.h]).collect();
        let result = match op {
            "bar-read" if self.readers.bar_frame.is_some_and(|n| stamp.serial > n) =>
                self.readers.bar.read(rgb, size.0, size.1, &mask_boxes)
                    .map(|n| format!("{}.{:01}%", n / 10, n % 10)),
            "digits-read" => self.readers.digits.read(rgb, size.0, size.1, &mask_boxes, stamp.serial),
            _ => Err("frame"),
        };
        match result {
            Ok(text) => desk.set_reading_result(text.into()),
            Err(_) => self.reading_refused(ui),
        }
    }

    fn prompt(&self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        let lang = desk.get_lang();
        desk.set_prompt(tr(lang, "Authorize this window?", "Authorise this window?",
            "授權此視窗？", "授權此視窗？", "授权此窗口？"));
        let detail = authorization_detail(lang);
        let rect = |r: Rect| format!("{},{},{},{}", r.x, r.y, r.w, r.h);
        let region = self.scope.region.map(rect).unwrap_or_else(|| {
            tr(lang, "Full window", "Full window", "完整視窗", "完整視窗", "完整窗口").to_string()
        });
        let masks = self.scope.masks.iter().copied().map(rect).collect::<Vec<_>>().join("; ");
        let labels = tr(lang, "Region / masks (x,y,width,height)", "Region / masks (x,y,width,height)",
            "範圍／遮罩（x,y,寬,高）", "範圍／遮罩（x,y,寬,高）", "范围／遮罩（x,y,宽,高）");
        let context = if self.library_context {
            let label = tr(lang, "Selected library game", "Selected library game", "所選遊戲庫項目", "所選遊戲庫項目", "所选游戏库项目");
            let name = self.game_context.as_ref().map_or("", |c| c.name.as_str());
            format!("{label}: {name}")
        } else {
            tr(lang, "Window-only mode", "Window-only mode", "僅視窗模式", "僅視窗模式", "仅窗口模式").to_string()
        };
        let target = tr(lang, "Actual capture window", "Actual capture window", "實際擷取視窗", "實際擷取視窗", "实际捕获窗口");
        let warning = tr(lang,
            "Verify the game inside this window yourself. Window identity cannot identify a game inside a browser or emulator. Revoke before switching games or tabs.",
            "Verify the game inside this window yourself. Window identity cannot identify a game inside a browser or emulator. Revoke before switching games or tabs.",
            "請自行核對視窗內的遊戲。視窗識別無法確認瀏覽器或模擬器內的遊戲。切換遊戲或分頁前請撤銷授權。",
            "請自行核對視窗內的遊戲。視窗識別無法確認瀏覽器或模擬器內的遊戲。切換遊戲或分頁前請撤銷授權。",
            "请自行核对窗口内的游戏。窗口识别无法确认浏览器或模拟器内的游戏。切换游戏或标签页前请撤销授权。");
        desk.set_prompt_detail(format!("{context}\n{target}: {}\n{warning}\n{detail}\n{labels}: {region} / {masks}", self.scope.name).into());
        desk.set_confirm_label(tr(lang, "Authorize", "Authorise", "授權", "授權", "授权"));
        desk.set_confirming(true);
    }

    fn start_capture(&mut self, ui: &DeskWindow, live: bool) {
        if !self.authorized || self.busy() || self.live || self.once { return; }
        self.clear_rate(ui);
        if live {
            self.consumed_still = None;
            self.visual.invalidate(ui);
            self.pending_visual = None;
            self.clear_readers(ui);
            self.displayed_started_ns = None;
            self.displayed_stamp = None;
        } else { self.hide_reading_frame(ui); }
        self.generation = self.generation.saturating_add(1);
        self.cadence.start(self.generation, self.now());
        self.last_frame = None;
        self.previous = None;
        self.previous_started_ns = None;
        self.last_grid = None;
        self.frame_gaps = 0;
        self.paint_skips = 0;
        self.preview_expired = 0;
        self.waiting_fresh = false;
        self.pending_preview = None;
        self.last_preview_ns = None;
        self.displayed_capture_ns = None;
        ui.global::<Desk>().set_preview(slint::Image::default());
        self.live = live;
        self.once = !live;
        ui.global::<Desk>().set_running(live);
        let request = Request::Frame(self.generation, self.now(), live);
        let op = if live { "monitor_frame_rgb" } else { "monitor_still" };
        if !self.submit(op, json!({}), request) {
            self.failed(ui);
        }
    }

    // Change scope only after converting from the last displayed image. The
    // previous engine is cancelled before any further capture can be issued.
    fn change_scope(&mut self, ui: &DeskWindow, kind: &str, value: &str) {
        if !self.authorized { return; }
        let (Some(image), Some(size)) = (self.image_size, self.scope.size) else { return };
        let Some(rect) = parse_rect(value, image.0, image.1)
            .and_then(|r| project_to_source(r, image, size)) else { return };
        if kind == "mask" {
            if self.scope.masks.len() >= 64 { return; }
            self.scope.masks.push(rect);
        } else {
            let old = self.scope.region.unwrap_or(Rect { x: 0, y: 0, w: size.0, h: size.1 });
            let next = Rect { x: old.x + rect.x, y: old.y + rect.y, w: rect.w, h: rect.h };
            let masks = self.scope.masks.iter().filter_map(|m| {
                let global = Rect { x: old.x + m.x, y: old.y + m.y, ..*m };
                global.intersect(next).map(|i| Rect { x: i.x - next.x, y: i.y - next.y, ..i })
            }).collect();
            self.scope.region = Some(next);
            self.scope.masks = masks;
            self.scope.size = Some((rect.w, rect.h));
        }
        // Cancelling the bridge releases its frozen targets as well. Require a
        // fresh explicit listing and selection before the next authorization.
        self.invalidate(ui, true);
        Self::message(ui, MonitorText::ScopeChanged);
    }

    pub fn handle(&mut self, ui: &DeskWindow, op: &str, value: &str, confirmed: bool) -> bool {
        if self.runtime_generation.is_some() {
            match self.runtime_state() {
                RuntimeState::Current => (),
                RuntimeState::Busy if !matches!(op, "revoke" | "monitor-target-changed") => {
                    Self::runtime_busy(ui);
                    return true;
                }
                RuntimeState::Busy => (),
                RuntimeState::Invalid => {
                    self.revoke_context(ui);
                    Self::runtime_message(ui);
                    return true;
                }
            }
        }
        if op == "monitor-target-changed" && value.is_empty() {
            self.revoke_context(ui);
            return true;
        }
        if matches!(op, "monitor-context-window" | "monitor-context-library") && value.is_empty() {
            if ui.global::<Desk>().get_emergency() { Self::message(ui, MonitorText::Emergency); return true; }
            let context = GameContext::from_desk(ui);
            let library = op == "monitor-context-library";
            self.invalidate(ui, true);
            self.scope = Scope::default();
            self.library_context = library;
            Self::message(ui, if library && !context.valid() { MonitorText::NoGame }
                else if library { MonitorText::LibraryMode } else { MonitorText::WindowMode });
            return true;
        }
        if self.game_context.is_some() && !self.context_current(ui) {
            self.revoke_context(ui);
            return true;
        }
        if ui.global::<Desk>().get_emergency() {
            if matches!(op, "sources" | "source" | "authorize" | "capture" | "monitor-direction"
                | "region" | "mask" | "revoke") || op.starts_with("visual-") {
                Self::message(ui, MonitorText::Emergency);
                return true;
            }
        }
        if op == "monitor-direction" {
            self.direction_action(ui, value, confirmed);
            return true;
        }
        if op.starts_with("visual-") {
            let desk = ui.global::<Desk>();
            if desk.get_page() != 1 || desk.get_confirming() || self.live || self.once
                || self.busy() || self.request.is_some()
            { return true; }
            if matches!(op, "visual-add" | "visual-read" | "visual-key-left" | "visual-key-right") && self.displayed_stamp.is_some()
                && !still_available(self.displayed_stamp, self.consumed_still)
            {
                Self::message(ui, MonitorText::VisualConsumed);
                return true;
            }
            // Keep the original identity for validating the in-flight feature reply.
            let frame = self.visual_frame(ui);
            if let Some(params) = self.visual.handle(ui, op, value, confirmed, frame.as_ref()) {
                // The child may request one feature only after explicit confirmation.
                let Some(frame) = frame else { self.visual.invalidate(ui); return true };
                if !confirmed || !matches!(op, "visual-add" | "visual-read" | "visual-key-left" | "visual-key-right") {
                    self.visual.invalidate(ui);
                    return true;
                }
                self.consumed_still = self.displayed_stamp;
                desk.set_visual_fresh(false);
                Self::message(ui, MonitorText::VisualConsumed);
                self.pending_visual = Some(frame);
                if !self.submit("monitor_visual_feature", params, Request::Visual(self.generation)) {
                    self.pending_visual = None;
                    self.visual.invalidate(ui);
                }
            }
            return true;
        }
        if !matches!(op, "sources" | "source" | "authorize" | "revoke" | "details"
            | "region" | "mask" | "capture" | "bar-teach" | "digits-teach"
            | "bar-read" | "digits-read" | "readers-clear") { return false; }
        let desk = ui.global::<Desk>();
        if op == "readers-clear" { self.reading_action(ui, op, value, confirmed); return true; }
        if desk.get_page() != 1 { return true; }
        match op {
            "bar-teach" | "digits-teach" | "bar-read" | "digits-read" =>
                self.reading_action(ui, op, value, confirmed),
            "sources" if value.is_empty() => {
                self.invalidate(ui, true);
                let context = GameContext::from_desk(ui);
                if self.library_context && !context.valid() {
                    self.scope = Scope::default();
                    Self::message(ui, MonitorText::NoGame);
                    return true;
                }
                self.game_context = Some(context);
                if !self.submit("monitor_sources", json!({"scope_ids": true}), Request::Sources(self.generation)) {
                    self.failed(ui);
                } else { Self::message(ui, MonitorText::Listing); }
            }
            "source" => {
                let index = if !value.is_empty() && value.bytes().all(|b| b.is_ascii_digit()) {
                    value.parse::<usize>().ok()
                } else { None };
                if let Some(index) = index.filter(|i| *i < self.sources.len()) {
                    if self.authorized || self.busy() {
                        self.stop(ui);
                        Self::message(ui, MonitorText::RevokedList);
                        return true;
                    }
                    self.authorization_prompt = None;
                    let name = self.sources[index].clone();
                    let Some(id) = self.source_ids.get(index) else { self.failed(ui); return true };
                    if self.scope.name != name || self.scope.scope_id != *id {
                        self.scope = Scope { name: name.clone(), scope_id: id.clone(), ..Scope::default() };
                    }
                    self.index = Some(index);
                    desk.set_source_index(index as i32);
                    desk.set_target_name(name.into());
                    Self::message(ui, MonitorText::WindowSelected);
                }
            }
            "authorize" if value.is_empty() && !self.authorized && !self.busy() => {
                if let Some(index) = self.index.filter(|i| *i < self.sources.len()) {
                    if self.scope.name != self.sources[index]
                        || self.source_ids.get(index) != Some(&self.scope.scope_id) { return true; }
                    let identity = (self.generation, self.scope.name.clone(), self.scope.scope_id.clone());
                    if !confirmed {
                        match self.bind_runtime() {
                            Ok(()) => (),
                            Err(RuntimeError::Busy) => { Self::runtime_busy(ui); return true; }
                            Err(_) => { Self::runtime_message(ui); return true; }
                        }
                        self.authorization_prompt = Some(identity);
                        self.prompt(ui);
                    } else {
                        if self.authorization_prompt.take().as_ref() != Some(&identity) { return true; }
                        if self.runtime_state() != RuntimeState::Current {
                            self.invalidate(ui, true);
                            Self::runtime_message(ui);
                            return true;
                        }
                        let params = json!({"index": index, "scope_id": self.scope.scope_id,
                            "region": self.scope.region.map(Rect::value),
                            "masks": self.scope.masks.iter().copied().map(Rect::value).collect::<Vec<_>>(),
                            "confirmed": true});
                        if !self.submit("monitor_authorize", params, Request::Authorize(self.generation)) {
                            self.failed(ui);
                        }
                    }
                }
            }
            "revoke" if value.is_empty() => {
                self.stop(ui);
                Self::message(ui, MonitorText::Revoked);
            }
            "details" if value.is_empty() => {
                self.details = !self.details;
                desk.set_details(self.details);
            }
            "region" | "mask" => self.change_scope(ui, op, value),
            "capture" if value == "once" || value == "live" => self.start_capture(ui, value == "live"),
            _ => {}
        }
        true
    }

    fn expired_frame(&mut self, ui: &DeskWindow) {
        self.clear_rate(ui);
        self.previous = None;
        self.previous_started_ns = None;
        self.pending_preview = None;
        self.last_grid = None;
        self.last_preview_ns = None;
        self.displayed_capture_ns = None;
        self.hide_reading_frame(ui);
        let desk = ui.global::<Desk>();
        desk.set_preview(slint::Image::default());
        let info = MonitorInfo::Expired { analysis: self.cadence.stats(self.now()).expired, previews: self.preview_expired };
        desk.set_info(info.render(desk.get_lang()));
        self.info = Some(info);
        if self.once {
            self.once = false;
            self.cadence.stop();
            self.analyzer.release();
            Self::message(ui, MonitorText::SingleExpired);
        } else if self.live {
            self.waiting_fresh = true;
            Self::message(ui, MonitorText::LiveExpired);
        }
    }

    fn paint(&mut self, ui: &DeskWindow, immediate: bool) -> bool {
        // Coalesce display work without extending the capture's lifetime.
        let now = self.now();
        if !immediate && self.last_preview_ns.is_some_and(|t| now.saturating_sub(t) < 33_000_000) {
            return false;
        }
        let Some(preview) = self.pending_preview.take() else { return false };
        if !self.authorized || preview.generation != self.generation
            || ui.global::<Desk>().get_page() != 1 { return false; }
        if !frame_fresh(preview.started_ns, now, immediate) {
            self.preview_expired = self.preview_expired.saturating_add(1);
            self.expired_frame(ui);
            return false;
        }
        let (w, h) = preview.size;
        let mut buffer = slint::SharedPixelBuffer::<slint::Rgb8Pixel>::new(w, h);
        buffer.make_mut_bytes().copy_from_slice(&preview.rgb);
        // Copying the pixels can itself take time. Recheck before submission.
        let submitted_ns = self.now();
        if !frame_fresh(preview.started_ns, submitted_ns, immediate) {
            self.preview_expired = self.preview_expired.saturating_add(1);
            self.expired_frame(ui);
            return false;
        }
        ui.global::<Desk>().set_preview(slint::Image::from_rgb8(buffer));
        self.last_preview_ns = Some(submitted_ns);
        self.displayed_capture_ns = if immediate { None } else { Some(preview.started_ns) };
        if self.waiting_fresh {
            self.waiting_fresh = false;
            Self::message(ui, MonitorText::LiveResumed);
        }
        true
    }

    fn report(&mut self, ui: &DeskWindow, stats: Stats, result: &Analysis, measured: bool) {
        let now = self.now();
        let measured = self.rate_truth.record(measured, stats, now);
        if !measured { self.clear_rate(ui); }
        let desk = ui.global::<Desk>();
        if measured {
            desk.set_actual_key(stats.key_hz as f32);
            desk.set_actual_full(stats.full_hz as f32);
        }
        desk.set_rate_fresh(measured);
        let info = MonitorInfo::Report(ReportInfo {
            stats, measured, rates: self.rates, key: result.key, compared: result.compared,
            grid: self.last_grid.clone(), frame_gaps: self.frame_gaps,
            paint_skips: self.paint_skips, preview_expired: self.preview_expired,
        });
        desk.set_info(info.render(desk.get_lang()));
        self.info = Some(info);
    }

    pub fn tick(&mut self, ui: &DeskWindow) {
        if self.runtime_generation.is_some() && self.runtime_state() == RuntimeState::Invalid {
            self.revoke_context(ui);
            Self::runtime_message(ui);
        }
        if self.input_lease.as_ref().is_some_and(|lease|
            !matches!(self.runtime.as_ref(), Some(bus)
                if matches!(lease.is_current(bus), Ok(true) | Err(RuntimeError::Busy))))
        {
            // Do not drop the lease while the worker may still owe a release.
            self.cancel_direction(ui);
        }
        if self.game_context.is_some() && !self.context_current(ui) {
            self.revoke_context(ui);
        }
        let now = self.now();
        if self.rate_truth.expire(now) { self.clear_rate(ui); }
        if let Some((frame, opened)) = self.direction_prompt.as_ref() {
            let current = self.direction_frame(ui);
            let age = Instant::now().checked_duration_since(*opened);
            if !ui.global::<Desk>().get_confirming() || !direction_confirmation_current(frame, current.as_ref(), age) {
                self.cancel_direction_prompt(ui);
            }
        }
        // Receipt identity survives capture invalidation but never grants access.
        let receipt_current = self.receipt_context.as_ref().is_some_and(|context| {
            receipt_context_matches(context, &GameContext::from_desk(ui), ui.global::<Desk>().get_emergency())
        });
        if self.receipt_context.is_some() && !receipt_current {
            self.cancel_direction(ui);
            self.receipt_context = None;
        }
        // Poll independently of capture authorization, including after a focus change.
        if let Some((outcome, visible)) = self.direction.poll() {
            if outcome == direction::Outcome::Unknown {
                self.release_uncertain = true;
                Self::message(ui, MonitorText::ReleaseUncertain);
                ui.global::<Desk>().set_error(true);
            } else {
                self.input_lease = None;
                let desk = ui.global::<Desk>();
                if visible && receipt_current && desk.get_page() == 1 && !desk.get_confirming() {
                    DirectionGate::publish_outcome(ui, outcome);
                }
            }
            self.receipt_context = None;
        }
        if let Some((started, revoked, id)) = self.direction_drain.as_mut() {
            // Revoke at the receipt deadline, but never close an active paired release.
            // The worker request has its own bounded deadline and returns on expiry.
            if !*revoked && started.elapsed() >= Duration::from_secs(5) {
                self.worker.revoke_direction();
                *revoked = true;
            }
            if let Some(reply) = self.worker.poll() {
                if direction::receipt_released(*id, reply) { self.input_lease = None; }
                else {
                    self.release_uncertain = true;
                    Self::message(ui, MonitorText::ReleaseUncertain);
                    ui.global::<Desk>().set_error(true);
                }
                self.worker.close();
                self.worker = Worker::default();
                self.direction_drain = None;
                self.receipt_context = None;
            } else { return; }
        }
        if self.release_uncertain && crate::worker::wait_for_engine_shutdown(Duration::ZERO) {
            self.input_lease = None;
            self.release_uncertain = false;
        }
        if !self.direction_pending() && !self.authorized && self.request.is_none()
            && self.sources.is_empty()
        {
            self.game_context = None;
        }
        if self.runtime_generation.is_none() || self.runtime_state() != RuntimeState::Busy {
            self.tick_inner(ui);
        }
        let frame = self.visual_frame(ui);
        self.visual.tick(ui, frame.as_ref());
        if self.consumed_still.is_some() && self.consumed_still == self.displayed_stamp {
            ui.global::<Desk>().set_visual_fresh(false);
        }
    }

    fn tick_inner(&mut self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        if self.displayed_started_ns.is_some()
            && !single_frame_current(self.previous_started_ns, self.displayed_started_ns, self.now())
        {
            self.expire_displayed_still(ui);
        }
        if desk.get_page() != 1 && (self.authorized || self.request.is_some() || self.live || self.once || self.visual.busy()) {
            self.stop(ui);
        }
        if let Some(reply) = self.worker.poll() {
            if let Some((id, kind)) = self.request.take() {
                if id != reply.id { self.failed(ui); return; }
                let expects_rgb = matches!(kind, Request::Frame(_, _, true)) && reply.result.is_ok();
                if reply.frame_rgb.is_some() != expects_rgb { self.failed(ui); return; }
                let frame_rgb = reply.frame_rgb;
                let generation = match kind { Request::Sources(g) | Request::Authorize(g) | Request::Frame(g, _, _) | Request::Visual(g) => g };
                if generation == self.generation && desk.get_page() == 1 {
                    let mut value = match reply.result {
                        Ok(value) => value,
                        Err(code) => {
                            self.failed(ui);
                            if code == "source_changed" {
                                Self::message(ui, MonitorText::SourceChanged);
                            } else if matches!(code.as_str(), "capture_failed" | "unsupported" | "unavailable") {
                                Self::message(ui, MonitorText::CaptureUnavailable);
                            }
                            return;
                        }
                    };
                    match kind {
                        Request::Sources(_) => {
                            let Some((names, ids)) = source_list(&value) else { self.failed(ui); return };
                            let had_scope = !self.scope.name.is_empty();
                            let selected = matching_source(&names, &ids, &self.scope.name, &self.scope.scope_id);
                            if had_scope && selected.is_none() { self.scope = Scope::default(); }
                            self.sources = names;
                            self.source_ids = ids;
                            self.index = selected;
                            let model = self.sources.iter().map(|s| slint::SharedString::from(s.as_str())).collect::<Vec<_>>();
                            desk.set_sources(slint::ModelRc::new(slint::VecModel::from(model)));
                            desk.set_source_index(selected.map_or(-1, |i| i as i32));
                            desk.set_target_name(if selected.is_some() { self.scope.name.as_str().into() } else { "".into() });
                            desk.set_error(false);
                            Self::message(ui, if had_scope && selected.is_none() { MonitorText::SourceChanged }
                                else if self.sources.is_empty() { MonitorText::NoSources } else { MonitorText::SourcesListed });
                        }
                        Request::Authorize(_) => {
                            if self.runtime_state() != RuntimeState::Current {
                                self.invalidate(ui, true);
                                Self::runtime_message(ui);
                                return;
                            }
                            let name = value.get("name").and_then(Value::as_str);
                            let w = value.get("width").and_then(Value::as_u64).and_then(|n| u32::try_from(n).ok());
                            let h = value.get("height").and_then(Value::as_u64).and_then(|n| u32::try_from(n).ok());
                            let (Some(w), Some(h)) = (w, h) else { self.failed(ui); return };
                            if !authorization_identity(&value, &self.scope.name, &self.scope.scope_id)
                                || name != Some(self.scope.name.as_str()) || w == 0 || h == 0
                                || w > 8192 || h > 8192 || u64::from(w) * u64::from(h) > 16_000_000
                                || self.scope.region.is_some_and(|r| (r.w, r.h) != (w, h))
                                || self.scope.masks.iter().any(|r| !r.valid(w, h))
                            { self.failed(ui); return; }
                            if !self.authorization.grant() { self.failed(ui); return; }
                            self.scope.size = Some((w, h));
                            self.authorized = true;
                            desk.set_authorized(true);
                            desk.set_error(false);
                            Self::message(ui, MonitorText::Authorized);
                        }
                        Request::Visual(_) => {
                            let expected = self.pending_visual.take();
                            let current = self.visual_frame(ui);
                            match expected {
                                Some(expected) if visual_reply_current(&expected, current.as_ref()) => {
                                    if !self.visual.accept_feature(ui, &expected, value) {
                                        self.failed(ui);
                                        return;
                                    }
                                }
                                _ => self.visual.invalidate(ui),
                            }
                        }
                        Request::Frame(_, started_ns, live_request) => {
                            if !self.authorized || !(self.live || self.once) { return; }
                            let w = value.get("width").and_then(Value::as_u64).and_then(|v| u32::try_from(v).ok());
                            let h = value.get("height").and_then(Value::as_u64).and_then(|v| u32::try_from(v).ok());
                            let frame = value.get("frame").and_then(Value::as_u64);
                            let (Some(w), Some(h), Some(frame), Some(source)) = (w, h, frame, self.scope.size)
                                else { self.failed(ui); return };
                            if w == 0 || h == 0 || w > 960 || h > 540 || frame == 0
                                || self.last_frame.is_some_and(|last| frame <= last)
                            { self.failed(ui); return; }
                            if self.image_size.is_some_and(|size| size != (w, h)) {
                                self.visual.invalidate(ui);
                                self.pending_visual = None;
                                self.hide_reading_frame(ui);
                            }
                            let pixels = if live_request {
                                let Some(rgb) = frame_rgb else { self.failed(ui); return };
                                if !value.as_object().is_some_and(|v| v.len() == 3)
                                    || frame >= (1u64 << 53) || rgb.len() != (w as usize) * (h as usize) * 3
                                { self.failed(ui); return; }
                                FramePixels::Rgb(rgb)
                            } else {
                                let hex = value.as_object_mut().and_then(|obj| obj.remove("rgb"))
                                    .and_then(|v| if let Value::String(s) = v { Some(s) } else { None });
                                let Some(hex) = hex else { self.failed(ui); return };
                                FramePixels::Hex(hex)
                            };
                            if let Some(last) = self.last_frame {
                                self.frame_gaps = self.frame_gaps.saturating_add(frame.saturating_sub(last).saturating_sub(1));
                            }
                            let now = self.now();
                            let due = self.cadence.observe_captured(self.generation, frame, started_ns, now,
                                frame_max_age(self.once));
                            self.last_frame = Some(frame);
                            if !frame_fresh(started_ns, now, self.once) {
                                self.expired_frame(ui); return;
                            }
                            if !due.key {
                                if self.once { self.once = false; self.cadence.stop(); }
                            } else {
                                let previous = self.previous.as_ref().filter(|(size, _)| *size == (w, h)
                                    && self.previous_started_ns.is_some_and(|t| frame_fresh(t, started_ns, self.once)))
                                    .map(|(_, rgb)| Arc::clone(rgb));
                                let job = Job { generation: self.generation, frame, started_ns, pixels, size: (w, h),
                                    source, masks: self.scope.masks.clone(), previous, due };
                                if !self.analyzer.submit(job) { self.failed(ui); return; }
                                self.image_size = Some((w, h));
                            }
                        }
                    }
                }
            }
        }
        if let Some(done) = self.analyzer.poll() {
            if done.generation == 0 {
                if self.authorized { self.failed(ui); } else { self.analyzer.release(); }
                return;
            }
            if done.generation == self.generation && self.authorized && desk.get_page() == 1 {
                if !frame_fresh(done.started_ns, self.now(), self.once) {
                    if !self.cadence.expire(self.generation, done.frame) { self.failed(ui); return; }
                    self.expired_frame(ui); return;
                }
                let Some(result) = done.result else { self.failed(ui); return };
                if !self.cadence.complete(self.generation, done.frame, done.due.key, done.due.full) {
                    self.failed(ui); return;
                }
                let Some((w, h)) = self.image_size else { self.failed(ui); return };
                if self.pending_preview.is_some() { self.paint_skips = self.paint_skips.saturating_add(1); }
                self.pending_preview = Some(Preview { generation: self.generation, started_ns: done.started_ns,
                    size: (w, h), rgb: Arc::clone(&result.rgb) });
                self.previous = Some(((w, h), Arc::clone(&result.rgb)));
                self.previous_started_ns = Some(done.started_ns);
                if let Some(grid) = result.grid.as_ref() { self.last_grid = Some(grid.clone()); }
                let once = self.once;
                let painted = self.paint(ui, once);
                // A deferred preview remains queued; a discarded one must not report stale results.
                if !painted && self.pending_preview.is_none() { return; }
                if once {
                    if !painted { return; }
                    if self.pending_preview.is_some() || !self.readers.display(self.generation, done.frame) {
                        self.failed(ui); return;
                    }
                    self.displayed_started_ns = Some(done.started_ns);
                    self.displayed_stamp = self.readers.displayed;
                    desk.set_reading_ready(true);
                    desk.set_reading_result("".into());
                }
                let now = self.now();
                let report = self.cadence.take_stats(now);
                if once || report.is_some() {
                    let mut stats = report.unwrap_or_else(|| self.cadence.stats(now));
                    // A single capture has no meaningful frequency.
                    if once { stats.key_hz = 0.0; stats.full_hz = 0.0; }
                    self.report(ui, stats, &result, !once);
                }
                if once {
                    self.once = false;
                    self.cadence.stop();
                    self.analyzer.release();
                }
            } else if !self.authorized {
                self.analyzer.release();
            }
        }
        // A previously submitted live image must not remain visible indefinitely
        // when capture or analysis stalls. Single captures remain available for reading.
        if self.authorized && self.live && self.displayed_capture_ns
            .is_some_and(|started| !frame_fresh(started, self.now(), false))
        {
            self.displayed_capture_ns = None;
            self.last_preview_ns = None;
            self.preview_expired = self.preview_expired.saturating_add(1);
            self.clear_rate(ui);
            if self.pending_preview.is_none() {
                self.previous = None; self.previous_started_ns = None; self.last_grid = None;
            }
            desk.set_preview(slint::Image::default());
            self.waiting_fresh = true;
            Self::message(ui, MonitorText::LiveExpired);
        }
        if self.authorized && self.pending_preview.is_some() { self.paint(ui, false); }
        if self.live && self.authorized && !self.busy() && self.request.is_none()
            && self.cadence.next_delay_ns(self.now()) == Some(0)
        {
            let request = Request::Frame(self.generation, self.now(), true);
            if !self.submit("monitor_frame_rgb", json!({}), request) { self.failed(ui); }
        }
    }
}

impl Drop for Monitor {
    fn drop(&mut self) {
        self.direction.cancel();
        self.worker.revoke_direction();
        if let Some(lease) = self.input_lease.take() {
            // A detached supervisor may still owe a paired release. Keep the
            // process-owned lock until exit when no reliable receipt exists.
            std::mem::forget(lease);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reading_translation_does_not_reclassify_status_or_user_digits() {
        for message in [MonitorText::ReadRefused, MonitorText::Taught, MonitorText::SingleExpired] {
            for text in message.words() {
                assert_eq!(MonitorText::from_reading(text), Some(message));
            }
        }
        for status in [MonitorText::Ready, MonitorText::Stopped, MonitorText::FocusLost] {
            for text in status.words() {
                assert_eq!(MonitorText::from_reading(text), None);
            }
        }
        assert_eq!(MonitorText::from_reading("0017"), None);
    }

    #[test]
    fn receipt_context_rejects_game_source_changes_and_emergency() {
        let original = GameContext { key: "game/source-a".into(), name: "Game".into() };
        let other = GameContext { key: "game/source-b".into(), ..original.clone() };
        assert!(receipt_context_matches(&original, &original, false));
        assert!(!receipt_context_matches(&original, &other, false));
        assert!(!receipt_context_matches(&original, &original, true));
    }

    #[test]
    fn runtime_generation_distinguishes_busy_from_stop() {
        assert_eq!(runtime_state(Some(7), Ok(7)), RuntimeState::Current);
        assert_eq!(runtime_state(Some(7), Ok(8)), RuntimeState::Invalid);
        assert_eq!(runtime_state(Some(7), Err(RuntimeError::Busy)), RuntimeState::Busy);
        assert_eq!(runtime_state(Some(7), Err(RuntimeError::Unavailable)), RuntimeState::Invalid);
        assert_eq!(runtime_state(Some(7), Err(RuntimeError::InvalidState)), RuntimeState::Invalid);
        assert_eq!(runtime_state(None, Ok(7)), RuntimeState::Invalid);
    }

    #[test]
    fn source_identity_requires_aligned_unique_lowercase_ids() {
        let a = "a".repeat(64);
        let b = "b".repeat(64);
        let good = json!({"sources": ["Window A", "Window B"], "scope_ids": [a, b]});
        let (names, ids) = source_list(&good).unwrap();
        assert_eq!(matching_source(&names, &ids, "Window A", &a), Some(0));
        assert_eq!(matching_source(&names, &ids, "Window A", &b), None);
        assert_eq!(matching_source(&names, &ids, "Window B", &a), None);
        assert_eq!(matching_source(&names, &ids, "", ""), None);
        for bad in [
            json!({"sources": ["A"]}),
            json!({"sources": ["A"], "scope_ids": []}),
            json!({"sources": ["A"], "scope_ids": ["A".repeat(64)]}),
            json!({"sources": ["A"], "scope_ids": ["a".repeat(63)]}),
            json!({"sources": ["A", "A"], "scope_ids": [a, b]}),
            json!({"sources": ["A", "B"], "scope_ids": [a, a]}),
            json!({"sources": [""], "scope_ids": [a]}),
            json!({"sources": ["A"], "scope_ids": [a], "extra": null}),
        ] { assert!(source_list(&bad).is_none()); }
        assert!(source_list(&json!({"sources": [], "scope_ids": []})).is_some());
    }

    #[test]
    fn authorization_reply_binds_both_name_and_source_identity() {
        let id = "a".repeat(64);
        let other = "b".repeat(64);
        let reply = json!({"name": "Window", "width": 640, "height": 480, "scope_id": id});
        assert!(authorization_identity(&reply, "Window", &id));
        assert!(!authorization_identity(&reply, "Window", &other));
        assert!(!authorization_identity(&reply, "Other", &id));
        assert!(!authorization_identity(&json!({"name": "Window", "width": 640, "height": 480}), "Window", &id));
        assert!(!authorization_identity(&json!({"name": "Window", "width": 640, "height": 480, "scope_id": null}), "Window", &id));
    }
    #[test]
    fn authorization_detail_explains_full_window_before_local_crop_and_masks() {
        let terms = [
            ["full selected window", "locally", "crops and masks", "focus loss"],
            ["full selected window", "locally", "crops and masks", "focus loss"],
            ["完整所選視窗", "本機", "裁切及施加遮罩", "失焦"],
            ["完整所選視窗", "本機", "裁切及套用遮罩", "失焦"],
            ["完整所选窗口", "本机", "裁剪并应用遮罩", "失焦"],
        ];
        for (lang, words) in terms.iter().enumerate() {
            let detail = authorization_detail(lang as i32).to_string();
            for &word in words { assert!(detail.contains(word)); }
            assert!(detail.find(words[0]).unwrap() < detail.find(words[2]).unwrap());
        }
    }


    #[test]
    fn rate_truth_requires_completed_live_measurements_and_expires_without_resuming() {
        let stats = Stats { key_count: 60, full_count: 30, received: 60,
            key_hz: 60.0, full_hz: 30.0, ..Stats::default() };
        let mut truth = RateTruth::default();
        assert!(!truth.expire(0));
        assert!(!truth.record(false, stats, 1));
        for invalid in [
            Stats { key_count: 0, ..stats },
            Stats { full_count: 0, ..stats },
            Stats { full_count: 61, ..stats },
            Stats { received: 59, ..stats },
            Stats { key_hz: f64::NAN, ..stats },
            Stats { full_hz: f64::INFINITY, ..stats },
            Stats { full_hz: -1.0, ..stats },
        ] {
            assert!(!truth.record(true, invalid, 2));
            assert!(!truth.expire(3));
        }
        assert!(truth.record(true, stats, 10));
        assert!(!truth.expire(10 + RATE_FRESH_NS - 1));
        assert!(truth.expire(10 + RATE_FRESH_NS));
        assert!(!truth.expire(20 + RATE_FRESH_NS));
        assert!(truth.record(true, stats, 30 + RATE_FRESH_NS));
        assert!(truth.expire(29 + RATE_FRESH_NS)); // A clock rollback invalidates the sample.
        assert!(truth.record(true, stats, 40 + RATE_FRESH_NS));
        truth = RateTruth::default();
        assert!(!truth.expire(50 + RATE_FRESH_NS));
    }

    #[test]
    fn visual_reply_requires_the_same_frame_and_masks_after_consumption() {
        let frame = VisualFrame { generation: 1, frame: 2, serial: 3, width: 32, height: 24,
            masks: vec![[0, 0, 4, 4]] };
        assert!(visual_reply_current(&frame, Some(&frame)));
        assert!(!visual_reply_current(&frame, None));
        for changed in [VisualFrame { generation: 2, ..frame.clone() },
            VisualFrame { serial: 4, ..frame.clone() }, VisualFrame { frame: 5, ..frame.clone() },
            VisualFrame { masks: vec![], ..frame.clone() }] {
            assert!(!visual_reply_current(&frame, Some(&changed)));
        }
    }

    #[test]
    fn consumed_still_cannot_be_reused_but_does_not_change_reply_identity() {
        let first = ReadingStamp { generation: 1, frame: 2, serial: 3 };
        let next = ReadingStamp { generation: 2, frame: 3, serial: 4 };
        assert!(!still_available(None, None));
        assert!(still_available(Some(first), None));
        assert!(!still_available(Some(first), Some(first)));
        let displayed = Some(first);
        let consumed = displayed;
        assert!(!still_available(displayed, consumed));
        assert_eq!(displayed, Some(first)); // Reply validation retains the displayed identity.
        assert!(still_available(Some(next), Some(first)));
        assert!(!still_available(None, Some(first)));
    }

    #[test]
    fn direction_confirmation_requires_the_same_current_still() {
        let frame = DirectionFrame { generation: 1, frame: 2, serial: 3, width: 20, height: 10, name: "Target".into() };
        assert!(direction_confirmation_current(&frame, Some(&frame), Some(Duration::from_millis(9999))));
        assert!(!direction_confirmation_current(&frame, Some(&frame), Some(Duration::from_secs(10))));
        assert!(!direction_confirmation_current(&frame, Some(&frame), None));
        assert!(!direction_confirmation_current(&frame, None, Some(Duration::ZERO)));
        for changed in [DirectionFrame { generation: 2, ..frame.clone() }, DirectionFrame { frame: 4, ..frame.clone() },
            DirectionFrame { serial: 4, ..frame.clone() }, DirectionFrame { name: "Other".into(), ..frame.clone() }] {
            assert!(!direction_confirmation_current(&frame, Some(&changed), Some(Duration::ZERO)));
        }
    }

    #[test]
    fn visual_authorization_survives_capture_requests_but_not_revocation() {
        let mut authorization = AuthorizationGeneration::default();
        let mut readers = Readers::default();
        assert_eq!(authorization.current(), None);
        assert!(authorization.grant());
        let epoch = authorization.current().unwrap();
        assert!(readers.display(10, 1));
        let first = readers.displayed.unwrap();
        readers.hide_frame();
        assert_eq!(authorization.current(), Some(epoch));
        readers.clear_calibration();
        assert!(readers.display(11, 2));
        let second = readers.displayed.unwrap();
        assert_ne!(first.generation, second.generation);
        assert!(second.serial > first.serial);
        assert_eq!(authorization.current(), Some(epoch));
        authorization.revoke();
        assert_eq!(authorization.current(), None);
        assert!(authorization.grant());
        assert!(authorization.current().unwrap() > epoch);
    }

    #[test]
    fn exhausted_visual_authorization_fails_closed() {
        let mut authorization = AuthorizationGeneration { last: u64::MAX, active: Some(u64::MAX) };
        assert!(!authorization.grant());
        assert_eq!(authorization.current(), None);
        assert_eq!(authorization.last, u64::MAX);
    }

    #[test]
    fn displayed_still_requires_the_same_request_and_a_current_clock() {
        assert!(single_frame_current(Some(100), Some(100), 100 + ONCE_MAX_AGE_NS));
        assert!(!single_frame_current(Some(100), Some(100), 101 + ONCE_MAX_AGE_NS));
        assert!(!single_frame_current(Some(100), Some(100), 99));
        assert!(!single_frame_current(Some(100), Some(101), 101));
        assert!(!single_frame_current(Some(100), None, 100));
        assert!(!single_frame_current(None, None, 100));
    }

    #[test]
    fn frame_age_limits_include_the_boundary_and_reject_clock_rollback() {
        assert!(frame_fresh(100, 100 + LIVE_MAX_AGE_NS, false));
        assert!(!frame_fresh(100, 101 + LIVE_MAX_AGE_NS, false));
        assert!(!frame_fresh(101, 100, false));
        assert!(!frame_fresh(100, 101 + LIVE_MAX_AGE_NS, false));
        assert!(frame_fresh(100, 101 + LIVE_MAX_AGE_NS, true));
        assert!(frame_fresh(100, 100 + ONCE_MAX_AGE_NS, true));
        assert!(!frame_fresh(100, 101 + ONCE_MAX_AGE_NS, true));
        assert!(!frame_fresh(101, 100, true));
    }

    #[test]
    fn rectangles_round_outward_without_swapping_axes() {
        let r = parse_rect("1,2,2,3", 5, 7).unwrap();
        assert_eq!(project_to_source(r, (5, 7), (13, 19)),
            Some(Rect { x: 2, y: 5, w: 6, h: 9 }));
        assert!(parse_rect("4,0,2,1", 5, 7).is_none());
        assert!(parse_rect("-1,0,1,1", 5, 7).is_none());
        assert!(parse_rect("0,0,1,1,2", 5, 7).is_none());
    }

    #[test]
    fn masks_and_non_divisible_grid_use_visible_pixels_only() {
        let due = Due { key: true, full: true };
        let old = vec![0; 5 * 3 * 3];
        let hex = "ff0000".repeat(15);
        let masks = [Rect { x: 0, y: 0, w: 1, h: 3 }];
        let result = analyze(&hex, 5, 3, (5, 3), &masks, Some(&old), due).unwrap();
        let grid = result.grid.unwrap();
        assert_eq!(grid.len(), 15);
        assert_eq!(grid.iter().map(|c| c.pixels).sum::<u64>(), 12);
        assert_eq!(grid.iter().map(|c| c.changed).sum::<u64>(), 12);
        assert_eq!(grid.iter().map(|c| c.intensity).sum::<u64>(), 12 * 255);
        assert_eq!(grid[0].pixels, 0);
        assert!(result.compared);
    }

    #[test]
    fn first_frame_and_bad_data_do_not_claim_changes() {
        let due = Due { key: true, full: false };
        let result = analyze("101010", 1, 1, (1, 1), &[], None, due).unwrap();
        assert!(!result.compared);
        assert_eq!(result.key.changed, 0);
        assert!(result.grid.is_none());
        assert!(analyze("gg0000", 1, 1, (1, 1), &[], None, due).is_none());
        assert!(analyze("0000", 1, 1, (1, 1), &[], None, due).is_none());
        assert!(analyze("", 961, 1, (961, 1), &[], None, due).is_none());
    }

    #[test]
    fn delta_threshold_is_strict_and_masks_project_outward() {
        let due = Due { key: true, full: true };
        let old = vec![0; 6];
        let result = analyze("101010111111", 2, 1, (4, 1), &[], Some(&old), due).unwrap();
        let grid = result.grid.unwrap();
        assert_eq!(grid[0].changed, 0);
        assert_eq!(grid[1].changed, 1);
        assert_eq!(projected_mask(Rect { x: 1, y: 0, w: 1, h: 1 }, (4, 1), (2, 1)),
            Some(Rect { x: 0, y: 0, w: 1, h: 1 }));
    }
}

#[cfg(test)]
mod reading_tests {
    use super::*;

    #[test]
    fn selections_require_exact_ascii_and_preserve_leading_zeroes() {
        assert!(matches!(teach_spec("digits-teach", "0,0,40,8,0012", (40, 8)),
            Some(TeachSpec::Digits(_, s)) if s == "0012"));
        assert!(teach_spec("digits-teach", "0,0,40,8,１２", (40, 8)).is_none());
        assert!(teach_spec("bar-teach", "0,0,40,8,4", (40, 8)).is_none());
        assert!(teach_spec("bar-teach", "0,0,41,8,0", (40, 8)).is_none());
    }

    #[test]
    fn confirmation_is_one_shot_and_bound_to_the_displayed_frame() {
        let mut readers = Readers::default();
        assert!(readers.display(2, 7));
        let stamp = readers.displayed.unwrap();
        let spec = teach_spec("bar-teach", "0,0,40,8,0", (40, 8)).unwrap();
        readers.arm(stamp, spec.clone());
        let other = teach_spec("bar-teach", "0,0,40,8,1", (40, 8)).unwrap();
        assert!(!readers.confirm(stamp, &other));
        assert!(!readers.confirm(ReadingStamp { generation: 3, ..stamp }, &spec));
        assert!(readers.confirm(stamp, &spec));
        assert!(!readers.confirm(stamp, &spec));
        readers.arm(stamp, spec.clone());
        readers.hide_frame();
        assert!(readers.display(3, 8));
        assert!(!readers.confirm(readers.displayed.unwrap(), &spec));
    }

    #[test]
    fn confirmed_bar_uses_distinct_single_frames() {
        let mut rgb = vec![0u8; 40 * 8 * 3];
        for y in 0..8 {
            for x in 0..40 {
                let i = (y * 40 + x) * 3;
                rgb[i..i + 3].copy_from_slice(if x < 20 { &[240, 32, 16] } else { &[8, 16, 32] });
            }
        }
        let mut readers = Readers::default();
        assert!(readers.display(1, 10));
        let stamp = readers.displayed.unwrap();
        let spec = teach_spec("bar-teach", "0,0,40,8,0", (40, 8)).unwrap();
        readers.arm(stamp, spec.clone());
        assert!(readers.confirm(stamp, &spec));
        assert_eq!(readers.bar.calibrate(&rgb, 40, 8, [0, 0, 40, 8], &[], 0, true), Ok(500));
        readers.bar_frame = Some(stamp.serial);
        assert!(!readers.bar_frame.is_some_and(|n| stamp.serial > n));
        readers.hide_frame();
        assert!(readers.display(2, 11));
        assert!(readers.displayed.unwrap().serial > readers.bar_frame.unwrap());
        assert_eq!(readers.bar.read(&rgb, 40, 8, &[]), Ok(500));
    }
}

// OpenAI-Codex_FrameAnalysis: compare against a per-pixel reference.
#[cfg(test)]
mod analysis_reference_tests {
    use super::*;

    fn reference(mut rgb: Vec<u8>, width: u32, height: u32, source: (u32, u32),
        masks: &[Rect], previous: Option<&[u8]>, due: Due) -> (Vec<u8>, Cell, Option<Vec<Cell>>, bool)
    {
        let previous = previous.filter(|p| p.len() == rgb.len());
        let cols = width.min(8);
        let rows = height.min(6);
        let mut grid = due.full.then(|| vec![Cell::default(); (cols * rows) as usize]);
        let mut key = Cell::default();
        for y in 0..height {
            for x in 0..width {
                let hidden = masks.iter().any(|r| {
                    let left = u64::from(r.x) * u64::from(width) / u64::from(source.0);
                    let top = u64::from(r.y) * u64::from(height) / u64::from(source.1);
                    let right = (u64::from(r.x + r.w) * u64::from(width)
                        + u64::from(source.0) - 1) / u64::from(source.0);
                    let bottom = (u64::from(r.y + r.h) * u64::from(height)
                        + u64::from(source.1) - 1) / u64::from(source.1);
                    u64::from(x) >= left && u64::from(x) < right
                        && u64::from(y) >= top && u64::from(y) < bottom
                });
                let i = ((y * width + x) * 3) as usize;
                if hidden { rgb[i..i + 3].fill(0); continue; }
                let delta = previous.map_or(0, |old| {
                    (0..3).map(|c| rgb[i + c].abs_diff(old[i + c])).max().unwrap_or(0)
                });
                let cell = Cell { pixels: 1, changed: if delta > 16 { 1 } else { 0 },
                    intensity: u64::from(delta) };
                if due.key && x >= width / 4 && x < width - width / 4
                    && y >= height / 4 && y < height - height / 4
                { add_cell(&mut key, cell); }
                if let Some(ref mut cells) = grid {
                    let col = (0..cols).find(|&c| x >= c * width / cols && x < (c + 1) * width / cols).unwrap();
                    let row = (0..rows).find(|&r| y >= r * height / rows && y < (r + 1) * height / rows).unwrap();
                    add_cell(&mut cells[(row * cols + col) as usize], cell);
                }
            }
        }
        (rgb, key, grid, previous.is_some())
    }

    #[test]
    fn raw_and_hex_match_pixel_reference_for_projected_overlapping_masks() {
        let cases = [
            (5, 3, (13, 11), vec![Rect { x: 1, y: 2, w: 5, h: 4 }, Rect { x: 4, y: 3, w: 5, h: 4 }]),
            (17, 11, (30, 22), vec![Rect { x: 3, y: 1, w: 8, h: 9 }, Rect { x: 8, y: 4, w: 15, h: 12 }]),
            (1, 1, (7, 9), vec![Rect { x: 6, y: 8, w: 1, h: 1 }]),
            (9, 7, (9, 7), vec![]),
        ];
        for (width, height, source, masks) in cases {
            let bytes = (width * height * 3) as usize;
            let rgb: Vec<u8> = (0..bytes).map(|i| ((i * 37 + 19) % 256) as u8).collect();
            let old: Vec<u8> = (0..bytes).map(|i| ((i * 13 + 2) % 256) as u8).collect();
            let hex: String = rgb.iter().map(|b| format!("{b:02x}")).collect();
            for previous in [None, Some(old.as_slice()), Some(&old[..1])] {
                for due in [Due { key: true, full: true }, Due { key: true, full: false },
                    Due { key: false, full: true }, Due::default()]
                {
                    let expected = reference(rgb.clone(), width, height, source, &masks, previous, due);
                    let owned = rgb.clone();
                    let address = owned.as_ptr();
                    let raw = analyze_rgb(owned, width, height, source, &masks, previous, due).unwrap();
                    assert_eq!(raw.rgb.as_ptr(), address);
                    let legacy = analyze(&hex, width, height, source, &masks, previous, due).unwrap();
                    for result in [raw, legacy] {
                        assert_eq!(result.rgb.as_ref(), &expected.0);
                        assert_eq!(result.key, expected.1);
                        assert_eq!(result.grid, expected.2);
                        assert_eq!(result.compared, expected.3);
                    }
                }
            }
        }
    }

    #[test]
    fn library_context_requires_a_complete_bounded_identity() {
        let context = |key: &str, name: &str| GameContext {
            key: key.to_owned(), name: name.to_owned(),
        };
        assert!(context("game/source", "Example").valid());
        assert!(!context("", "Example").valid());
        assert!(!context("game/source", " ").valid());
        assert!(!context("game\nsource", "Example").valid());
        assert!(!context("game/source", &"x".repeat(257)).valid());
        assert_ne!(context("game/source", "Example"), context("other/source", "Example"));
    }

    #[test]
    fn rejects_bad_dimensions_masks_and_rgb_length() {
        let due = Due { key: true, full: true };
        assert!(analyze_rgb(vec![0; 2], 1, 1, (1, 1), &[], None, due).is_none());
        assert!(analyze_rgb(vec![0; 3], 0, 1, (1, 1), &[], None, due).is_none());
        assert!(analyze_rgb(vec![0; 3], 1, 1, (0, 1), &[], None, due).is_none());
        assert!(analyze_rgb(vec![0; 3], 1, 1, (1, 1), &[Rect { x: 1, y: 0, w: 1, h: 1 }], None, due).is_none());
        assert!(analyze_rgb(vec![], 961, 1, (961, 1), &[], None, due).is_none());
    }
}
