//! Hosted synthetic Studio layout and keyboard probe. Never included in product bundles.
//! OpenAI-Codex_StudioLayoutQA
//! OpenAI-Codex_studio_probe_u
//! OpenAI-Codex_restore_entry_probe_y
//! OpenAI-Codex_StudioScreensAA
//! OpenAI-Codex_StudioScreensAA_Timing
//! OpenAI-Codex_StudioScreensAA_PreAction
//! OpenAI-Codex_ReviewVisibilityAD
//! OpenAI-Codex_ProbeMomentAG
//! OpenAI-Codex_KnowledgeLocaleAI
//! OpenAI-Codex_StudioFontAJ
//! OpenAI-Codex_EmptyLabelsProbeAK
//! OpenAI-Codex_StudioShortProofAM
//! OpenAI-Codex_FocusReviewAP
//! OpenAI-Codex_AnnotationProbeAQ
//! OpenAI-Codex_AnnotationProofAS
//! OpenAI-Codex_FocusProbeAX

use slint::platform::WindowEvent;
use slint::{ComponentHandle, LogicalSize, Model, Timer, TimerMode};
use std::cell::RefCell;
use std::collections::{HashMap, VecDeque};
use std::io::{BufWriter, Write};
use std::rc::Rc;
use std::time::{Duration, Instant};

slint::include_modules!();

const LANGUAGES: [&str; 5] = ["en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"];
const VIEWS: [&str; 12] = [
    "no-game", "game-editor", "knowledge-review", "video-delete-review",
    "video-delete-final", "migration-form", "migration-review", "knowledge-confirm",
    "settings-custom-rates", "video-batch-draft", "video-authorized-area", "video-manual-annotation",
];
const GAME: &str = "0123456789abcdef0123456789abcdef";
const TOKEN: &str = "synthetic-ticket";
const CONTROL_ID: &str = "synthetic-control";
const CONTROL_TITLE: &str = "Synthetic control · 合成控制";

#[derive(Clone, Copy)]
struct Case { wide: bool, lang: usize, view: usize }

impl Case {
    fn size(self) -> (u32, u32) {
        if self.wide { (1200, 760) } else { (720, 480) }
    }
}

fn cases() -> VecDeque<Case> {
    let mut result = VecDeque::new();
    for wide in [false, true] {
        for lang in 0..LANGUAGES.len() {
            for view in 0..VIEWS.len() {
                result.push_back(Case { wide, lang, view });
            }
        }
    }
    result
}

// OpenAI-Codex_AnnotationProbeAY
// OpenAI-Codex_ProbeFixBB
// OpenAI-Codex_AnnotationSeekAZ: Report only fixed categories, never catalog contents.
fn annotation_link_failure(ui: &DeskWindow) -> Option<&'static str> {
    let studio = ui.global::<Studio>();
    let desk = ui.global::<Desk>();
    let catalog = studio.get_v_catalog();
    if studio.get_tab() != 2 || desk.get_page() != 5 || desk.get_confirming() || desk.get_busy() {
        Some("annotation-context")
    } else if studio.get_k_game_id().as_str() != GAME || studio.get_v_draft_owner().as_str() != GAME
        || !studio.get_v_game_selected() {
        Some("annotation-owner")
    } else if !studio.get_v_verified() || !studio.get_v_can_edit()
        || !studio.get_v_region_authorized() || studio.get_v_busy()
        || studio.get_v_can_discard_draft() || studio.get_v_review_stage() != 0 {
        Some("annotation-authorization")
    } else if studio.get_v_clip_index() != 0 || studio.get_v_binding_index() != 0
        || studio.get_v_binding_label().as_str() != CONTROL_TITLE
        || studio.get_v_object_index() != -1 || studio.get_v_card_index() != -1 {
        Some("annotation-selection")
    } else if catalog.row_count() != 1 || !catalog.row_data(0).is_some_and(|row|
        row.status.as_str() == "binding_id" && row.detail.as_str() == CONTROL_ID
            && row.title.as_str() == CONTROL_TITLE) {
        Some("annotation-catalog")
    } else if !studio.get_v_can_compose() {
        Some("annotation-compose")
    } else { None }
}

fn annotation_link_current(ui: &DeskWindow) -> bool {
    annotation_link_failure(ui).is_none()
}


// Only invented display data enters Slint. No source files or real paths are opened.
fn configure(ui: &DeskWindow, case: Case) {
    let desk = ui.global::<Desk>();
    let studio = ui.global::<Studio>();
    desk.set_confirming(false);
    desk.set_busy(false);
    desk.set_consented(true);
    desk.set_profile_ready(true);
    desk.set_lang(case.lang as i32);
    desk.set_page(if case.view == 8 { 6 } else { 5 });
    desk.set_mode(if case.view == 8 { 7 } else { 1 });
    desk.set_key_rate(120);
    desk.set_full_rate(60);
    desk.set_status("".into());
    desk.set_roots(slint::ModelRc::new(slint::VecModel::from(vec!["Synthetic workspace".into()])));
    desk.set_root_index(0);
    desk.set_dirty(false);
    desk.set_record_dirty(false);
    studio.set_tab(if matches!(case.view, 5 | 6) { 0 } else if matches!(case.view, 3 | 4 | 9 | 10 | 11) { 2 } else { 1 });
    studio.set_k_game_id(if matches!(case.view, 2 | 3 | 4 | 7 | 9 | 10 | 11) { GAME } else { "" }.into());
    studio.set_k_games(slint::ModelRc::new(slint::VecModel::from(Vec::<KnowledgeGame>::new())));
    studio.set_k_editing(case.view == 1);
    studio.set_k_dirty(case.view == 1);
    // Simulate a stale backend label without translation templates.
    let stale_game_name_label = if case.lang < 2 { "遊戲名稱" } else { "Game name" };
    studio.set_k_fields(slint::ModelRc::new(slint::VecModel::from(if case.view == 1 {
        vec![KnowledgeField {
            id: "game-name".into(), label: stale_game_name_label.into(),
            kind: "text".into(), value: "合成遊戲".into(), mandatory: true, readonly: false,
            type_label: "".into(), help: "".into(), error: "".into(),
            choices: slint::ModelRc::default(),
            label_texts: slint::ModelRc::default(),
            type_texts: slint::ModelRc::default(), help_texts: slint::ModelRc::default(),
            choice_texts: slint::ModelRc::default(), choice_values: slint::ModelRc::default(),
            selected_choice: "".into(),
        }]
    } else { Vec::new() })));
    studio.set_k_can_save(case.view == 1);
    studio.set_k_reviewing(matches!(case.view, 2 | 7));
    studio.set_k_review_id(if matches!(case.view, 2 | 7) { TOKEN } else { "" }.into());
    studio.set_k_review_title(if matches!(case.view, 2 | 7) { "Synthetic review · 合成" } else { "" }.into());
    studio.set_k_can_confirm(matches!(case.view, 2 | 7));
    studio.set_v_game_selected(matches!(case.view, 3 | 4 | 9 | 10 | 11));
    studio.set_v_verified(matches!(case.view, 3 | 4 | 9 | 10 | 11));
    studio.set_v_draft_owner(if matches!(case.view, 3 | 4 | 9 | 10 | 11) { GAME } else { "" }.into());
    studio.set_v_review_stage(match case.view { 3 => 1, 4 => 2, _ => 0 });
    studio.set_v_review_kind(if matches!(case.view, 3 | 4) { "delete_source" } else { "" }.into());
    studio.set_v_review_token(if matches!(case.view, 3 | 4) { TOKEN } else { "" }.into());
    studio.set_v_review_path(if matches!(case.view, 3 | 4) { "C:/合成/片段.mp4" } else { "" }.into());
    studio.set_v_review_detail(if matches!(case.view, 3 | 4) { "Synthetic 123 bytes" } else { "" }.into());
    // These values populate existing controls without granting host capabilities.
    let video_view = matches!(case.view, 9 | 10 | 11);
    let area_view = matches!(case.view, 10 | 11);
    studio.set_v_can_edit(video_view);
    // OpenAI-Codex_AnnotationProbeAQ: Seed one valid selected link as render_links does.
    studio.set_v_catalog(slint::ModelRc::new(slint::VecModel::from(if case.view == 11 {
        vec![VideoEntry { title: CONTROL_TITLE.into(), detail: CONTROL_ID.into(), status: "binding_id".into() }]
    } else { Vec::new() })));
    studio.set_v_catalog_query("".into());
    studio.set_v_binding_index(if case.view == 11 { 0 } else { -1 });
    studio.set_v_binding_label(if case.view == 11 { CONTROL_TITLE } else { "" }.into());
    studio.set_v_object_index(-1);
    studio.set_v_object_label("".into());
    studio.set_v_card_index(-1);
    studio.set_v_card_label("".into());
    studio.set_v_can_compose(case.view == 11);
    studio.set_v_clips(slint::ModelRc::new(slint::VecModel::from(if video_view {
        vec![VideoClip {
            title: "Synthetic clip · 合成片段".into(), path: "C:/Synthetic/clip-a.mp4".into(),
            start: "0".into(), end: "10000".into(), status: "Ready".into(),
        }]
    } else { Vec::new() })));
    studio.set_v_clip_index(if area_view { 0 } else { -1 });
    studio.set_v_masks(slint::ModelRc::new(slint::VecModel::from(if area_view {
        vec![VideoEntry {
            title: "Synthetic mask · 合成遮罩".into(), detail: "20, 30, 80, 90".into(),
            status: "Included".into(),
        }]
    } else { Vec::new() })));
    studio.set_v_mask_index(if area_view { 0 } else { -1 });
    studio.set_v_batch_paths(if case.view == 9 {
        "C:/Synthetic/clip-a.mp4\nC:/Synthetic/clip-b.mp4"
    } else { "" }.into());
    studio.set_v_batch_count(if case.view == 9 { 2 } else { 0 });
    studio.set_v_batch_summary(if case.view == 9 { "Synthetic batch · 2 files" } else { "" }.into());
    studio.set_v_clip_start(if video_view { "0" } else { "" }.into());
    studio.set_v_clip_end(if video_view { "10000" } else { "" }.into());
    studio.set_v_region_left(if area_view { "0" } else { "" }.into());
    studio.set_v_region_top(if area_view { "0" } else { "" }.into());
    studio.set_v_region_right(if area_view { "640" } else { "" }.into());
    studio.set_v_region_bottom(if area_view { "480" } else { "" }.into());
    studio.set_v_region_authorized(area_view);
    studio.set_v_region_summary(if area_view { "0, 0, 640, 480 · 1 mask" } else { "" }.into());
    studio.set_v_area_revision(if area_view { 1 } else { 0 });
    // A retained synthetic moment is selectable only after the area has settled.
    let moments = if case.view == 11 {
        let (change, movement, window) = match case.lang {
            2 => ("畫面變化", "無法估算畫面整體位移", "可標註時間窗"),
            3 => ("畫面變化", "無法估算畫面整體位移", "可標註時間窗"),
            4 => ("画面变化", "无法估算画面整体位移", "可标注时间窗"),
            _ => ("Image change", "Image-wide displacement cannot be estimated", "Annotation window"),
        };
        vec![VideoEntry {
            title: "1200".into(), detail: format!("{change}: 250 / 1000 · {movement}").into(),
            status: format!("{window}: 200–2200 ms").into(),
        }]
    } else { Vec::new() };
    studio.set_v_moments(slint::ModelRc::new(slint::VecModel::from(moments)));
    studio.set_v_annotation_time("".into());
    studio.set_v_annotation_label(if case.view == 11 { "Synthetic label" } else { "" }.into());
    studio.set_v_annotation_value(if case.view == 11 { "1" } else { "" }.into());
    studio.set_m_reviewing(case.view == 6);
    studio.set_m_token(if case.view == 6 { TOKEN } else { "" }.into());
    studio.set_m_source("C:/合成/來源.sqlite3".into());
    studio.set_m_backup("C:/合成/備份.sqlite3".into());
    studio.set_m_destination("C:/合成/新建.sqlite3".into());
    let (w, h) = case.size();
    ui.window().set_size(LogicalSize::new(w as f32, h as f32));
}

// Evidence is restricted to a fresh directory on the hosted native job.
fn plain_directory(path: &std::path::Path) -> bool {
    path.is_absolute() && !path.components().any(|part| matches!(part, std::path::Component::ParentDir))
        && path.ancestors().all(|part| {
            let Ok(metadata) = std::fs::symlink_metadata(part) else { return false };
            #[cfg(windows)]
            {
                use std::os::windows::fs::MetadataExt;
                if metadata.file_attributes() & 0x400 != 0 { return false; }
            }
            metadata.is_dir() && !metadata.file_type().is_symlink()
        })
}

fn evidence_directory(scale: f32) -> Result<Option<std::path::PathBuf>, &'static str> {
    let enabled = scale == 1.0
        && std::env::var("GITHUB_ACTIONS").ok().as_deref() == Some("true")
        && std::env::var("RUNNER_ENVIRONMENT").ok().as_deref() == Some("github-hosted")
        && std::env::var("RUNNER_ARCH").ok().as_deref() == Some("X64")
        && std::env::var("GITHUB_JOB").ok().as_deref() == Some("native")
        && std::env::var("GITHUB_REPOSITORY").ok().as_deref() == Some("KingsleyHK0323/ShadowPlayer")
        && std::env::var("GITHUB_REF").ok().as_deref() == Some("refs/heads/Source_Code")
        && std::env::var("SHADOWPLAYER_STUDIO_EVIDENCE").ok().as_deref() == Some("1");
    if !enabled { return Ok(None); }
    let base = std::env::var_os("RUNNER_TEMP").map(std::path::PathBuf::from).ok_or("evidence-directory")?;
    if !plain_directory(&base) { return Err("evidence-directory"); }
    let directory = base.join("shadowplayer-studio-raw");
    let mut builder = std::fs::DirBuilder::new();
    #[cfg(unix)]
    {
        use std::os::unix::fs::DirBuilderExt;
        builder.mode(0o700);
    }
    // A pre-existing entry, including a dangling link, must never be reused.
    builder.create(&directory).map_err(|_| "evidence-directory")?;
    if !plain_directory(&directory) { return Err("evidence-directory"); }
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let mode = std::fs::symlink_metadata(&directory).map_err(|_| "evidence-directory")?.permissions().mode();
        if mode & 0o777 != 0o700 { return Err("evidence-directory"); }
    }
    Ok(Some(directory))
}

fn retained_case(case: Case) -> bool {
    matches!(case.lang, 0 | 2) || matches!(case.view, 1 | 4 | 11)
}

// Take only the synthetic Slint window snapshot after the case's final checked phase.
fn write_evidence(ui: &DeskWindow, case: Case, scale: f32, directory: &std::path::Path)
    -> Result<(), &'static str>
{
    if !plain_directory(directory) { return Err("evidence-directory"); }
    let window = ui.window();
    let actual_scale = window.scale_factor();
    if !actual_scale.is_finite() || (actual_scale - scale).abs() > 0.02 {
        return Err("evidence-scale");
    }
    let size = window.size();
    let image = window.take_snapshot().map_err(|_| "evidence-snapshot")?;
    let width = image.width() as usize;
    let height = image.height() as usize;
    let (requested_width, requested_height) = case.size();
    let pixels = image.as_slice();
    if width < 700 || width > requested_width as usize + 32
        || height < 440 || height > requested_height as usize + 32
        || width.abs_diff(size.width as usize) > 2 || height.abs_diff(size.height as usize) > 2
        || width.checked_mul(height) != Some(pixels.len())
    {
        return Err("evidence-size");
    }
    let path = directory.join(format!("studio-{}-{}-{}.ppm", case.lang, case.view, u8::from(case.wide)));
    let file = std::fs::OpenOptions::new().write(true).create_new(true)
        .open(path).map_err(|_| "evidence-file")?;
    let mut output = BufWriter::new(file);
    write!(output, "P6\n{width} {height}\n255\n").map_err(|_| "evidence-write")?;
    for pixel in pixels {
        output.write_all(&[pixel.r, pixel.g, pixel.b]).map_err(|_| "evidence-write")?;
    }
    output.flush().map_err(|_| "evidence-write")
}

// OpenAI-Codex_FocusProbeAX: Retain only the expected synthetic correction index.
fn probe_event(op: &str, value: &str) -> String {
    if op == "video-select-moment" {
        format!("{op}:{value}")
    } else if matches!(op, "video-select-observation" | "video-correct-observation") {
        if value == "0" { format!("{op}:0") } else { "invalid-correction-index".to_owned() }
    } else {
        op.to_owned()
    }
}

fn key(ui: &DeskWindow, text: &str) {
    // Events go to the actual Slint window focus chain, never to the host OS.
    ui.window().dispatch_event(WindowEvent::KeyPressed { text: text.into() });
    ui.window().dispatch_event(WindowEvent::KeyReleased { text: text.into() });
}

fn inspect(ui: &DeskWindow, case: Case, expected_scale: f32) -> Result<u64, &'static str> {
    let window = ui.window();
    let scale = window.scale_factor();
    if !scale.is_finite() || (scale - expected_scale).abs() > 0.02 { return Err("scale"); }
    let size = window.size();
    let (w, h) = case.size();
    if (size.width as f32 / scale - w as f32).abs() > 32.0
        || (size.height as f32 / scale - h as f32).abs() > 32.0 { return Err("size"); }
    let image = window.take_snapshot().map_err(|_| "snapshot")?;
    let width = image.width() as usize;
    let height = image.height() as usize;
    let pixels = image.as_slice();
    if width.abs_diff(size.width as usize) > 2 || height.abs_diff(size.height as usize) > 2
        || width.checked_mul(height) != Some(pixels.len()) { return Err("snapshot-size"); }
    // Exclude the shared navigation and footer. This is a nonblank/change check, not a golden image.
    let x0 = (if case.wide { 196.0 * scale } else { 0.0 }) as usize;
    let y0 = (if case.wide { 56.0 * scale } else { 156.0 * scale }) as usize;
    let y1 = height.saturating_sub((36.0 * scale) as usize);
    if x0 >= width || y0 >= y1 { return Err("content-area"); }
    let mut colors = [false; 4096];
    let mut count = 0usize;
    let mut hash = 14695981039346656037u64;
    let step = (width / 220).max(1);
    for y in (y0..y1).step_by(step) {
        for x in (x0..width).step_by(step) {
            let p = pixels[y * width + x];
            colors[((p.r as usize >> 4) << 8) | ((p.g as usize >> 4) << 4) | (p.b as usize >> 4)] = true;
            count += usize::from(p.a != 0);
            for channel in [p.r, p.g, p.b, p.a] {
                hash = (hash ^ u64::from(channel)).wrapping_mul(1099511628211);
            }
        }
    }
    if count < 100 || colors.iter().filter(|&&c| c).count() < 4 { return Err("content-blank"); }
    Ok(hash)
}

// OpenAI-Codex_AnnotationProofAS: Verify the focused button's rendered outline and
// interior ink. The subsequent action check establishes the target's identity.
fn annotation_frame_visible(
    bounds: (usize, usize, usize, usize),
    scale: f32,
    pixel: impl Fn(usize, usize) -> [u8; 4],
) -> bool {
    #[derive(Clone, Copy)]
    struct Band { x0: usize, x1: usize, y0: usize, y1: usize }
    fn white(p: [u8; 4]) -> bool {
        p[3] >= 240 && p[0].abs_diff(0xee) <= 16
            && p[1].abs_diff(0xf5) <= 16 && p[2].abs_diff(0xfa) <= 16
    }
    if !scale.is_finite() || scale <= 0.0 { return false; }
    let (x0, y0, x1, y1) = bounds;
    if x0 >= x1 || y0 >= y1 { return false; }
    let px = |n: f32| (n * scale).ceil() as usize;
    let min_width = px(100.0).max(1);
    let mut bands: Vec<Band> = Vec::new();
    for y in y0..y1 {
        let mut x = x0;
        while x < x1 {
            if !white(pixel(x, y)) { x += 1; continue; }
            let start = x;
            while x < x1 && white(pixel(x, y)) { x += 1; }
            if x - start < min_width { continue; }
            // Merge the two rendered border rows, allowing rounded corners.
            if let Some(band) = bands.iter_mut().rev().find(|b|
                b.y1 == y && b.x0.abs_diff(start) <= px(3.0) && b.x1.abs_diff(x) <= px(3.0))
            {
                band.y1 = y + 1;
            } else {
                bands.push(Band { x0: start, x1: x, y0: y, y1: y + 1 });
                if bands.len() > 64 { return false; }
            }
        }
    }
    let mut found = 0usize;
    for top in &bands {
        for bottom in &bands {
            if bottom.y0 <= top.y1 || bottom.y0 - top.y0 < px(40.0)
                || top.x0.abs_diff(bottom.x0) > px(3.0)
                || top.x1.abs_diff(bottom.x1) > px(3.0)
                || top.x0 <= x0 + px(2.0) || top.x1 + px(2.0) >= x1
                || top.y0 <= y0 + px(2.0) || bottom.y1 + px(2.0) >= y1
            { continue; }
            let side_top = top.y1 + px(6.0);
            let side_bottom = bottom.y0.saturating_sub(px(6.0));
            if side_top >= side_bottom { continue; }
            // The top and bottom strokes stop at the rounded corners. Find
            // continuous vertical strokes near their respective endpoints.
            let side = |lo: usize, hi: usize| -> Option<usize> {
                (lo..hi).find(|&x| {
                    let mut missing = 0usize;
                    let mut gap = 0usize;
                    for y in side_top..side_bottom {
                        let near = x.saturating_sub(px(1.0)).max(x0)
                            ..(x + px(1.0) + 1).min(x1);
                        if near.into_iter().any(|xx| white(pixel(xx, y))) { gap = 0; }
                        else {
                            missing += 1;
                            gap += 1;
                            if gap > px(2.0) { return false; }
                        }
                    }
                    missing <= (side_bottom - side_top) / 10
                })
            };
            let left = side(top.x0.saturating_sub(px(9.0)).max(x0),
                (top.x0 + px(3.0)).min(x1));
            let right = side(top.x1.saturating_sub(px(3.0)).max(x0),
                (top.x1 + px(9.0)).min(x1));
            let (Some(left), Some(right)) = (left, right) else { continue };
            let text_x0 = left + px(9.0);
            let text_x1 = right.saturating_sub(px(9.0));
            let text_y0 = top.y1 + px(6.0);
            let text_y1 = bottom.y0.saturating_sub(px(6.0));
            if text_x0 >= text_x1 || text_y0 >= text_y1 { continue; }
            let mut count = 0usize;
            let mut rows = 0usize;
            let mut min_x = text_x1;
            let mut max_x = text_x0;
            for y in text_y0..text_y1 {
                let mut row = false;
                for x in text_x0..text_x1 {
                    if white(pixel(x, y)) {
                        count += 1;
                        row = true;
                        min_x = min_x.min(x);
                        max_x = max_x.max(x);
                    }
                }
                rows += usize::from(row);
            }
            if count >= (12.0 * scale * scale).ceil() as usize
                && rows >= px(6.0) && max_x.saturating_sub(min_x) >= px(15.0)
            {
                found += 1;
                if found > 1 { return false; }
            }
        }
    }
    found == 1
}

fn annotation_target_visible(ui: &DeskWindow, case: Case, expected_scale: f32) -> Result<(), &'static str> {
    let window = ui.window();
    let scale = window.scale_factor();
    if !scale.is_finite() || (scale - expected_scale).abs() > 0.02 { return Err("annotation-scale"); }
    let size = window.size();
    let (w, h) = case.size();
    if (size.width as f32 / scale - w as f32).abs() > 32.0
        || (size.height as f32 / scale - h as f32).abs() > 32.0 { return Err("annotation-size"); }
    let image = window.take_snapshot().map_err(|_| "annotation-snapshot")?;
    let width = image.width() as usize;
    let height = image.height() as usize;
    let pixels = image.as_slice();
    if width.abs_diff(size.width as usize) > 2 || height.abs_diff(size.height as usize) > 2
        || width.checked_mul(height) != Some(pixels.len()) { return Err("annotation-size"); }
    // Match the existing Studio evidence crop: exclude shell navigation,
    // header and footer, plus the content's horizontal padding.
    let x0 = ((if case.wide { 196.0 } else { 0.0 }) * scale) as usize;
    let y0 = ((if case.wide { 56.0 } else { 156.0 }) * scale) as usize;
    let x1 = width.saturating_sub((20.0 * scale) as usize);
    let y1 = height.saturating_sub((36.0 * scale) as usize);
    if x0 >= x1 || y0 >= y1 { return Err("annotation-size"); }
    if !annotation_frame_visible((x0, y0, x1, y1), scale, |x, y| {
        let p = pixels[y * width + x];
        [p.r, p.g, p.b, p.a]
    }) { return Err("annotation-visible"); }
    Ok(())
}

// Compare only the Studio content of this Slint window. No desktop capture is used.
const REVIEW_ORIGINAL: &str = "C:/合成/片段.mp4";
const REVIEW_NARROW: &str = "C:/IIII/IIII.mp4";
const REVIEW_WIDE: &str = "C:/WWWW/WWWW.mp4";

struct PathPixels {
    width: usize,
    height: usize,
    scale: f32,
    pixels: Vec<[u8; 4]>,
}

struct PathProbe {
    original: PathPixels,
    first: Option<PathPixels>,
    focus: (bool, bool, bool, bool),
}

fn path_focus(ui: &DeskWindow) -> (bool, bool, bool, bool) {
    (ui.get_shell_focus_ready(), ui.get_language_trigger_focused(),
     ui.get_language_panel_open(), ui.get_status_panel_open())
}

fn path_context(ui: &DeskWindow, case: Case, path: &str) -> bool {
    let studio = ui.global::<Studio>();
    matches!(case.view, 3 | 4) && studio.get_v_review_stage() == (case.view - 2) as i32
        && studio.get_v_review_kind().as_str() == "delete_source"
        && studio.get_v_review_token().as_str() == TOKEN
        && studio.get_v_review_path().as_str() == path
        && !ui.global::<Desk>().get_confirming()
}

fn path_pixels(ui: &DeskWindow, case: Case, expected_scale: f32) -> Result<PathPixels, &'static str> {
    let window = ui.window();
    let scale = window.scale_factor();
    if !scale.is_finite() || (scale - expected_scale).abs() > 0.02 { return Err("path-scale"); }
    let size = window.size();
    let (w, h) = case.size();
    if (size.width as f32 / scale - w as f32).abs() > 32.0
        || (size.height as f32 / scale - h as f32).abs() > 32.0 { return Err("path-size"); }
    let image = window.take_snapshot().map_err(|_| "path-snapshot")?;
    let width = image.width() as usize;
    let height = image.height() as usize;
    let pixels = image.as_slice();
    if width.checked_mul(height) != Some(pixels.len()) { return Err("path-size"); }
    let x0 = (if case.wide { 196.0 * scale } else { 0.0 }) as usize;
    let y0 = (if case.wide { 56.0 * scale } else { 156.0 * scale }) as usize;
    let y1 = height.saturating_sub((36.0 * scale) as usize);
    if x0 >= width || y0 >= y1 { return Err("path-area"); }
    let mut content = Vec::with_capacity((width - x0) * (y1 - y0));
    for y in y0..y1 {
        for p in &pixels[y * width + x0..(y + 1) * width] {
            content.push([p.r, p.g, p.b, p.a]);
        }
    }
    Ok(PathPixels { width: width - x0, height: y1 - y0, scale, pixels: content })
}

fn pixel_delta(a: [u8; 4], b: [u8; 4]) -> u8 {
    (0..4).map(|i| a[i].abs_diff(b[i])).max().unwrap_or(0)
}

// The review path uses a warm foreground. Count changed ink, not background or
// border movement. Require both glyph height and horizontal spread at this scale.
fn path_ink(p: [u8; 4]) -> bool {
    p[3] > 0 && p[0] >= 160 && p[1] >= 100
        && u16::from(p[0]) >= u16::from(p[1]) + 12
        && u16::from(p[1]) >= u16::from(p[2]) + 18
}

fn path_difference(a: &PathPixels, b: &PathPixels) -> bool {
    if a.width != b.width || a.height != b.height || a.pixels.len() != b.pixels.len() {
        return false;
    }
    let (mut count, mut xmin, mut xmax, mut ymin, mut ymax) =
        (0usize, a.width, 0usize, a.height, 0usize);
    let mut rows = vec![false; a.height];
    let mut columns = vec![false; a.width];
    for (i, (&left, &right)) in a.pixels.iter().zip(&b.pixels).enumerate() {
        if pixel_delta(left, right) < 28 || !(path_ink(left) || path_ink(right)) { continue; }
        let (x, y) = (i % a.width, i / a.width);
        count += 1;
        xmin = xmin.min(x); xmax = xmax.max(x);
        ymin = ymin.min(y); ymax = ymax.max(y);
        rows[y] = true; columns[x] = true;
    }
    let scale = a.scale;
    count >= (18.0 * scale * scale).ceil() as usize
        && xmax.saturating_sub(xmin) >= (30.0 * scale).ceil() as usize
        && ymax.saturating_sub(ymin) >= (7.0 * scale).ceil() as usize
        && rows.iter().filter(|&&v| v).count() >= (6.0 * scale).ceil() as usize
        && columns.iter().filter(|&&v| v).count() >= (16.0 * scale).ceil() as usize
}

fn path_restored(a: &PathPixels, b: &PathPixels) -> bool {
    a.width == b.width && a.height == b.height && a.pixels.len() == b.pixels.len()
        && a.pixels.iter().zip(&b.pixels).filter(|(x, y)| pixel_delta(**x, **y) >= 28).count()
            <= (a.width * a.height / 1000).max(12)
}

// OpenAI-Codex_FocusProbeAX: Observe only the public focus and draft-presence fields.
#[derive(Clone, Copy, PartialEq, Eq)]
enum CorrectionStep {
    SeekRow, RowReply, SeekTrigger, Opened, TypedEscape, EscapeClosed, Reopened,
    SeekCancel, CancelClosed, FinalOpened, ToCancel, BackInput, ToCancelAgain, ToSave, Saved,
}

#[derive(Clone, Copy)]
enum Phase {
    Configure, Prepare(Case), PrimeArea(Case), WaitArea(Case), Inspect(Case), CheckCancel(Case), CheckConfirm(Case),
    PathFirst(Case), PathSecond(Case), PathRestored(Case), ReviewInspect(Case),
    CheckConfirmed(Case), FormInspect(Case),
    TabToEntry(Case, u8), CheckMigrationOpen(Case, u64),
    TabToMigrationPreview(Case, u8), CheckEntryTarget(Case), CheckRestoreFocus(Case), CheckRestoreTarget(Case),
    SeekLanguage(Case, u8), TabToReview(Case, u8), CheckReview(Case, u64),
    TabToAnnotation(Case, u8), CheckMoment(Case), TabToSave(Case, u8), SaveReady(Case), CheckAnnotation(Case),
    Correction(Case, CorrectionStep, u8),
    TabToTarget(Case, u8), CheckTarget(Case), CheckAreaCancel(Case),
}

// The synthetic action hook must leave the cold entry view unchanged.
fn cold_entry_unchanged(ui: &DeskWindow) -> bool {
    let desk = ui.global::<Desk>();
    let studio = ui.global::<Studio>();
    !desk.get_confirming() && !ui.get_language_panel_open() && !ui.get_status_panel_open()
        && desk.get_page() == 5 && studio.get_tab() == 1 && studio.get_k_game_id().is_empty()
        && !studio.get_k_editing() && !studio.get_k_reviewing()
}

// OpenAI-Codex_StudioShortProofAM: Hosted-only short-window interaction evidence.
// The callback is intercepted locally. No host operation or filesystem path is used.
#[derive(Clone, Copy)]
struct ShortCase { wide: bool, minimum: bool, lang: usize, scenario: u8 }

impl ShortCase {
    fn size(self) -> (u32, u32) {
        (if self.minimum { 624 } else if self.wide { 1200 } else { 640 }, 320)
    }
    fn base(self) -> Case {
        Case { wide: self.wide, lang: self.lang,
            view: match self.scenario { 2 => 4, 3 => 5, _ => 3 } }
    }
}

#[derive(Clone, Copy)]
enum ShortPhase {
    Open, ReviewStart, PathNarrow, PathWide, PathRestore, ScrollDown,
    TailChanged, TailRestore, ScrollUp, ReviewKey, ReviewConfirm, ReviewResult,
    FilesLocate(u8), FilesOpened, FilesSource, FilesFocusBackup, FilesBackup, FilesFocusDestination, FilesDestination,
    FilesSeekPreview(u8), FilesPreviewResult, FilesSeekMigrationBack(u8), FilesClose, FilesRecords,
    FilesSeekRecords(u8), FilesRecordSource,
    FilesResize, FilesResizeBack, FilesResized,
}

struct ShortProbe {
    cases: VecDeque<ShortCase>,
    current: Option<ShortCase>,
    phase: ShortPhase,
    origin: Option<PathPixels>,
    narrow: Option<PathPixels>,
    tail: Option<PathPixels>,
}

impl ShortProbe {
    fn new() -> Self {
        let mut cases = VecDeque::new();
        for wide in [false, true] {
            for lang in 0..LANGUAGES.len() {
                for scenario in 0..4 { cases.push_back(ShortCase { wide, minimum: false, lang, scenario }); }
            }
        }
        // The minimum window adds only the Files path. Other short scenarios remain unchanged.
        for lang in 0..LANGUAGES.len() {
            cases.push_back(ShortCase { wide: false, minimum: true, lang, scenario: 3 });
        }

        Self { cases, current: None, phase: ShortPhase::Open, origin: None, narrow: None, tail: None }
    }

    fn finish_case(&mut self) {
        self.current = None;
        self.phase = ShortPhase::Open;
        self.origin = None;
        self.narrow = None;
        self.tail = None;
    }
}

fn short_pixels(ui: &DeskWindow, case: ShortCase) -> Result<PathPixels, &'static str> {
    let window = ui.window();
    let scale = window.scale_factor();
    if !scale.is_finite() || (scale - 2.0).abs() > 0.02 { return Err("short-scale"); }
    let size = window.size();
    let (w, h) = case.size();
    if (size.width as f32 / scale - w as f32).abs() > 2.0
        || (size.height as f32 / scale - h as f32).abs() > 2.0 { return Err("short-size"); }
    let image = window.take_snapshot().map_err(|_| "short-snapshot")?;
    let width = image.width() as usize;
    let height = image.height() as usize;
    let pixels = image.as_slice();
    if width.abs_diff(size.width as usize) > 2 || height.abs_diff(size.height as usize) > 2
        || width.checked_mul(height) != Some(pixels.len()) { return Err("short-size"); }
    // Exclude the shared header and footer. Compare only controlled changes in this window.
    let y0 = (48.0 * scale).ceil() as usize;
    let y1 = height.saturating_sub((36.0 * scale).ceil() as usize);
    if y0 >= y1 || width == 0 { return Err("short-area"); }
    let mut content = Vec::with_capacity(width * (y1 - y0));
    for p in &pixels[y0 * width..y1 * width] { content.push([p.r, p.g, p.b, p.a]); }
    Ok(PathPixels { width, height: y1 - y0, scale, pixels: content })
}

fn short_text_changed(a: &PathPixels, b: &PathPixels) -> bool {
    if a.width != b.width || a.height != b.height || a.pixels.len() != b.pixels.len() { return false; }
    let mut rows = vec![false; a.height];
    let mut cols = vec![false; a.width];
    let mut count = 0usize;
    let ink = |p: [u8; 4]| p[3] > 0 && p[0] >= 100 && p[1] >= 120 && p[2] >= 130;
    for (i, (&left, &right)) in a.pixels.iter().zip(&b.pixels).enumerate() {
        if pixel_delta(left, right) < 28 || !(ink(left) || ink(right)) { continue; }
        rows[i / a.width] = true;
        cols[i % a.width] = true;
        count += 1;
    }
    count >= (18.0 * a.scale * a.scale).ceil() as usize
        && rows.iter().filter(|&&v| v).count() >= (5.0 * a.scale).ceil() as usize
        && cols.iter().filter(|&&v| v).count() >= (16.0 * a.scale).ceil() as usize
}

fn short_detail(tail: bool) -> String {
    let mut detail = String::new();
    for n in 0..32 { detail.push_str(&format!("Synthetic review line {n:02} · {n:04} ms\n")); }
    detail.push_str(if tail { "XXXXXXXXXXXXXXXX" } else { "HHHHHHHHHHHHHHHH" });
    detail
}

fn short_type(ui: &DeskWindow, value: &str) {
    for ch in value.chars() { key(ui, &ch.to_string()); }
}

fn short_back_tab(ui: &DeskWindow) {
    // Slint represents Backtab as U+0019. This is a window event, not an OS input.
    key(ui, "\u{0019}");
}

fn short_step(active: &Rc<RefCell<DeskWindow>>, actions: &Rc<RefCell<Vec<String>>>,
    probe: &mut ShortProbe) -> Result<bool, (&'static str, Case)>
{
    if matches!(probe.phase, ShortPhase::Open) {
        if !actions.borrow().is_empty() {
            return Err(("short-unexpected-action", Case { wide: false, lang: 0, view: 5 }));
        }
        let Some(case) = probe.cases.pop_front() else { return Ok(true); };
        let base = case.base();
        let next = DeskWindow::new().map_err(|_| ("short-window", base))?;
        next.set_windows_typography(cfg!(target_os = "windows"));
        let received = actions.clone();
        next.global::<Desk>().on_action(move |op, value| {
            let event = if matches!(op.as_str(), "video-cancel-review" | "video-confirm-review") {
                format!("{op}:{value}")
            } else { op.to_string() };
            received.borrow_mut().push(event);
        });
        configure(&next, base);
        let studio = next.global::<Studio>();
        if case.scenario == 3 {
            studio.set_m_source("".into());
            studio.set_m_backup("".into());
            studio.set_m_destination("".into());
            studio.set_r_source("".into());
        } else {
            studio.set_v_review_detail(short_detail(false).into());
        }
        let (w, h) = case.size();
        next.window().set_size(LogicalSize::new(w as f32, h as f32));
        next.show().map_err(|_| ("short-window", base))?;
        active.borrow().hide().map_err(|_| ("short-window", base))?;
        *active.borrow_mut() = next;
        probe.current = Some(case);
        probe.phase = if case.scenario == 3 { ShortPhase::FilesLocate(0) } else { ShortPhase::ReviewStart };
        return Ok(false);
    }
    let case = probe.current.ok_or(("short-state", Case { wide: false, lang: 0, view: 5 }))?;
    let base = case.base();
    let ui = active.borrow();
    let studio = ui.global::<Studio>();
    let empty = || actions.borrow().is_empty();
    let review = |path: &str| path_context(&ui, base, path);
    let err = |code| (code, base);
    let pixels = || short_pixels(&ui, case).map_err(err);
    match probe.phase {
        ShortPhase::Open => return Err(err("short-state")),
        ShortPhase::ReviewStart => {
            if !empty() || !review(REVIEW_ORIGINAL) { return Err(err("short-review-context")); }
            probe.origin = Some(pixels()?);
            studio.set_v_review_path(REVIEW_NARROW.into());
            probe.phase = ShortPhase::PathNarrow;
        }
        ShortPhase::PathNarrow => {
            if !empty() || !review(REVIEW_NARROW) { return Err(err("short-review-context")); }
            probe.narrow = Some(pixels()?);
            studio.set_v_review_path(REVIEW_WIDE.into());
            probe.phase = ShortPhase::PathWide;
        }
        ShortPhase::PathWide => {
            if !empty() || !review(REVIEW_WIDE) { return Err(err("short-review-context")); }
            if !path_difference(probe.narrow.as_ref().ok_or(err("short-state"))?, &pixels()?) {
                return Err(err("short-path-visible"));
            }
            studio.set_v_review_path(REVIEW_ORIGINAL.into());
            probe.phase = ShortPhase::PathRestore;
        }
        ShortPhase::PathRestore => {
            if !empty() || !review(REVIEW_ORIGINAL)
                || !path_restored(probe.origin.as_ref().ok_or(err("short-state"))?, &pixels()?)
            { return Err(err("short-path-restore")); }
            // The shell and its panels must not intercept the review arrows.
            if path_focus(&ui) != (false, false, false, false) {
                return Err(err("short-review-context"));
            }
            // Arrow keys stay in the review scroll area and must never invoke a button.
            for _ in 0..100 { key(&ui, "\u{f701}"); }
            probe.phase = ShortPhase::ScrollDown;
        }
        ShortPhase::ScrollDown => {
            if !empty() || !review(REVIEW_ORIGINAL) { return Err(err("short-scroll-action")); }
            let scrolled = pixels()?;
            if !short_text_changed(probe.origin.as_ref().ok_or(err("short-state"))?, &scrolled) {
                return Err(err("short-scroll-action"));
            }
            probe.tail = Some(scrolled);
            studio.set_v_review_detail(short_detail(true).into());
            probe.phase = ShortPhase::TailChanged;
        }
        ShortPhase::TailChanged => {
            if !empty() || !review(REVIEW_ORIGINAL)
                || !short_text_changed(probe.tail.as_ref().ok_or(err("short-state"))?, &pixels()?)
            { return Err(err("short-tail-visible")); }
            studio.set_v_review_detail(short_detail(false).into());
            probe.phase = ShortPhase::TailRestore;
        }
        ShortPhase::TailRestore => {
            if !empty() || !review(REVIEW_ORIGINAL)
                || !path_restored(probe.tail.as_ref().ok_or(err("short-state"))?, &pixels()?)
            { return Err(err("short-tail-restore")); }
            for _ in 0..100 { key(&ui, "\u{f700}"); }
            probe.phase = ShortPhase::ScrollUp;
        }
        ShortPhase::ScrollUp => {
            if !empty() || !review(REVIEW_ORIGINAL)
                || !path_restored(probe.origin.as_ref().ok_or(err("short-state"))?, &pixels()?)
            { return Err(err("short-scroll-restore")); }
            probe.phase = ShortPhase::ReviewKey;
        }
        ShortPhase::ReviewKey => {
            if !empty() || !review(REVIEW_ORIGINAL) { return Err(err("short-review-context")); }
            // Stage two only cancels. Never activate the final deletion control.
            if case.scenario == 1 {
                key(&ui, "\t");
                probe.phase = ShortPhase::ReviewConfirm;
            } else {
                key(&ui, "\n");
                probe.phase = ShortPhase::ReviewResult;
            }
        }
        ShortPhase::ReviewConfirm => {
            if !empty() { return Err(err("short-unexpected-action")); }
            key(&ui, "\n");
            probe.phase = ShortPhase::ReviewResult;
        }
        ShortPhase::ReviewResult => {
            let events = std::mem::take(&mut *actions.borrow_mut());
            let expected = if case.scenario == 1 { "video-confirm-review" } else { "video-cancel-review" };
            if events.len() != 1 || events[0] != format!("{expected}:{TOKEN}") {
                return Err(err("short-review-key"));
            }
            probe.finish_case();
        }
        ShortPhase::FilesLocate(n) => {
            if !empty() || studio.get_tab() != 0 { return Err(err("short-files-action")); }
            // Pages and Language are the first two actual focus targets.
            if (n == 1 && !ui.get_navigation_trigger_focused())
                || (n == 2 && !ui.get_language_trigger_focused()) { return Err(err("short-header-focus")); }
            if n >= 2 && studio.get_m_trigger_focused() {
                if studio.get_r_trigger_focused() { return Err(err("short-files-focus")); }
                probe.origin = Some(pixels()?);
                key(&ui, "\n");
                probe.phase = ShortPhase::FilesOpened;
            } else if n >= 40 {
                return Err(err("short-migration-focus"));
            } else {
                key(&ui, "\t");
                probe.phase = ShortPhase::FilesLocate(n + 1);
            }
        }
        ShortPhase::FilesOpened => {
            if !empty() || studio.get_tab() != 0 || studio.get_m_trigger_focused()
                || studio.get_r_trigger_focused()
                || !short_text_changed(probe.origin.as_ref().ok_or(err("short-state"))?, &pixels()?)
            { return Err(err("short-files-entry")); }
            // Opening the compact form focuses its source field.
            probe.origin = Some(pixels()?);
            short_type(&ui, "sourcesourcesource");
            probe.phase = ShortPhase::FilesSource;
        }
        ShortPhase::FilesSource => {
            if !empty() || studio.get_m_source().as_str() != "sourcesourcesource"
                || !studio.get_m_backup().is_empty() || !studio.get_m_destination().is_empty()
                || !short_text_changed(probe.origin.as_ref().ok_or(err("short-state"))?, &pixels()?)
            { return Err(err("short-files-source")); }
            key(&ui, "\t");
            probe.phase = ShortPhase::FilesFocusBackup;
        }
        ShortPhase::FilesFocusBackup => {
            if !empty() { return Err(err("short-files-action")); }
            probe.origin = Some(pixels()?);
            short_type(&ui, "backupbackupbackup");
            probe.phase = ShortPhase::FilesBackup;
        }
        ShortPhase::FilesBackup => {
            if !empty() || studio.get_m_source().as_str() != "sourcesourcesource"
                || studio.get_m_backup().as_str() != "backupbackupbackup" || !studio.get_m_destination().is_empty()
                || !short_text_changed(probe.origin.as_ref().ok_or(err("short-state"))?, &pixels()?)
            { return Err(err("short-files-backup")); }
            key(&ui, "\t");
            probe.phase = ShortPhase::FilesFocusDestination;
        }
        ShortPhase::FilesFocusDestination => {
            if !empty() { return Err(err("short-files-action")); }
            probe.origin = Some(pixels()?);
            short_type(&ui, "destinationdestination");
            probe.phase = ShortPhase::FilesDestination;
        }
        ShortPhase::FilesDestination => {
            if !empty() || studio.get_tab() != 0 || studio.get_m_source().as_str() != "sourcesourcesource"
                || studio.get_m_backup().as_str() != "backupbackupbackup"
                || studio.get_m_destination().as_str() != "destinationdestination"
                || !short_text_changed(probe.origin.as_ref().ok_or(err("short-state"))?, &pixels()?)
            { return Err(err("short-files-destination")); }
            probe.phase = ShortPhase::FilesSeekPreview(0);
        }
        ShortPhase::FilesSeekPreview(n) => {
            if !empty() || studio.get_tab() != 0 { return Err(err("short-files-action")); }
            if studio.get_m_preview_focused() {
                key(&ui, "\n");
                probe.phase = ShortPhase::FilesPreviewResult;
            } else if n >= 4 {
                return Err(err("short-files-entry"));
            } else {
                key(&ui, "\t");
                probe.phase = ShortPhase::FilesSeekPreview(n + 1);
            }
        }
        ShortPhase::FilesPreviewResult => {
            let events = std::mem::take(&mut *actions.borrow_mut());
            if events.len() != 1 || events[0] != "studio-migration-preview" || studio.get_tab() != 0
                || studio.get_m_reviewing() || studio.get_m_source().as_str() != "sourcesourcesource"
                || studio.get_m_backup().as_str() != "backupbackupbackup"
                || studio.get_m_destination().as_str() != "destinationdestination"
            { return Err(err("short-files-entry")); }
            // The synthetic callback intercepts the preview. Return through real focus.
            probe.phase = ShortPhase::FilesSeekMigrationBack(0);
        }
        ShortPhase::FilesSeekMigrationBack(n) => {
            if !empty() || studio.get_tab() != 0
                || studio.get_m_source().as_str() != "sourcesourcesource"
                || studio.get_m_backup().as_str() != "backupbackupbackup"
                || studio.get_m_destination().as_str() != "destinationdestination"
            { return Err(err("short-files-close")); }
            if studio.get_m_trigger_focused() {
                if studio.get_r_trigger_focused() { return Err(err("short-files-focus")); }
                key(&ui, "\n");
                probe.phase = ShortPhase::FilesClose;
            } else if n >= 40 {
                return Err(err("short-migration-back-focus"));
            } else {
                short_back_tab(&ui);
                probe.phase = ShortPhase::FilesSeekMigrationBack(n + 1);
            }
        }
        ShortPhase::FilesClose => {
            if !empty() || studio.get_tab() != 0 { return Err(err("short-files-close")); }
            // A hidden field must not receive this key after the entry regains focus.
            key(&ui, "q");
            probe.phase = ShortPhase::FilesRecords;
        }
        ShortPhase::FilesRecords => {
            if !empty() || studio.get_tab() != 0 || studio.get_m_source().as_str() != "sourcesourcesource"
                || studio.get_m_backup().as_str() != "backupbackupbackup"
                || studio.get_m_destination().as_str() != "destinationdestination"
                || !studio.get_r_source().is_empty()
            { return Err(err("short-hidden-input")); }
            probe.phase = ShortPhase::FilesSeekRecords(0);
        }
        ShortPhase::FilesSeekRecords(n) => {
            if !empty() || studio.get_tab() != 0 { return Err(err("short-records-entry")); }
            if studio.get_r_trigger_focused() {
                if studio.get_m_trigger_focused() { return Err(err("short-files-focus")); }
                key(&ui, "\n");
                probe.phase = ShortPhase::FilesRecordSource;
            } else if n >= 40 {
                return Err(err("short-records-focus"));
            } else {
                key(&ui, "\t");
                probe.phase = ShortPhase::FilesSeekRecords(n + 1);
            }
        }
        ShortPhase::FilesRecordSource => {
            if !empty() || studio.get_tab() != 0 || studio.get_m_trigger_focused()
                || studio.get_r_trigger_focused() || !studio.get_r_source().is_empty()
            { return Err(err("short-records-entry")); }
            // The records panel already focuses its source; do not Tab past it.
            probe.origin = Some(pixels()?);
            short_type(&ui, "recordsrecordsrecords");
            probe.phase = ShortPhase::FilesResize;
        }
        ShortPhase::FilesResize => {
            if !empty() || studio.get_r_source().as_str() != "recordsrecordsrecords"
                || !short_text_changed(probe.origin.as_ref().ok_or(err("short-state"))?, &pixels()?)
                || studio.get_m_source().as_str() != "sourcesourcesource" { return Err(err("short-records-source")); }
            ui.window().set_size(LogicalSize::new(720.0, 480.0));
            probe.phase = ShortPhase::FilesResizeBack;
        }
        ShortPhase::FilesResizeBack => {
            if !empty() || studio.get_m_source().as_str() != "sourcesourcesource" || studio.get_m_backup().as_str() != "backupbackupbackup"
                || studio.get_m_destination().as_str() != "destinationdestination" { return Err(err("short-draft-resize")); }
            let (w, h) = case.size();
            ui.window().set_size(LogicalSize::new(w as f32, h as f32));
            // Check the final size and draft on the next tick.
            probe.phase = ShortPhase::FilesResized;
        }
        ShortPhase::FilesResized => {
            if !empty() || studio.get_m_source().as_str() != "sourcesourcesource" || studio.get_m_backup().as_str() != "backupbackupbackup"
                || studio.get_m_destination().as_str() != "destinationdestination" || studio.get_r_source().as_str() != "recordsrecordsrecords"
            { return Err(err("short-draft-resize")); }
            let _ = pixels()?;
            probe.finish_case();
        }
    }
    Ok(false)
}

struct Probe {
    short: Option<ShortProbe>,
    short_done: bool,
    zip_checked: bool,
    cases: VecDeque<Case>,
    phase: Phase,
    english: HashMap<(bool, usize), u64>,
    previous: HashMap<(bool, usize), u64>,
    count: usize,
    evidence_count: usize,
    path_probe: Option<PathProbe>,
    settle_until: Option<Instant>,
    result: Option<Result<usize, (&'static str, Case)>>,
    started: Instant,
}

// OpenAI-Codex_ZipProofAL: Exercise the actual Desk function without submitting an action.
fn zip_action_contract(ui: &DeskWindow) -> bool {
    let desk = ui.global::<Desk>();
    let saved = (desk.get_busy(), desk.get_confirming(), desk.get_record_dirty(),
        desk.get_transfer_review(), desk.get_trained());
    let check = |mode: i32, path: &str, pending: bool| {
        desk.invoke_zip_action_ready(mode, path.into(), pending)
    };
    desk.set_busy(false);
    desk.set_confirming(false);
    desk.set_record_dirty(false);
    desk.set_transfer_review("".into());
    desk.set_trained(false);
    let ok = (|| {
        let path = "C:/合成/模型.zip";
        if !check(1, path, false) || check(1, path, true) || check(2, path, false)
            || check(0, path, false) || check(3, path, false) || check(1, "", false)
        { return false; }
        desk.set_trained(true);
        if !check(2, path, false) || !check(2, path, true) || check(2, "", false)
            || check(1, path, true)
        { return false; }
        desk.set_busy(true);
        if check(1, path, false) || check(2, path, false) { return false; }
        desk.set_busy(false);
        desk.set_confirming(true);
        if check(1, path, false) || check(2, path, false) { return false; }
        desk.set_confirming(false);
        desk.set_record_dirty(true);
        if check(1, path, false) || check(2, path, false) { return false; }
        desk.set_record_dirty(false);
        desk.set_transfer_review("synthetic".into());
        !check(1, path, false) && !check(2, path, false)
    })();
    desk.set_busy(saved.0);
    desk.set_confirming(saved.1);
    desk.set_record_dirty(saved.2);
    desk.set_transfer_review(saved.3);
    desk.set_trained(saved.4);
    ok
}

fn main() {
    // Match the existing layout probe's --scale contract. Reject local execution before creating a window.
    let mut args = std::env::args().skip(1);
    let scale = if args.next().as_deref() == Some("--scale") {
        match args.next().as_deref() {
            Some("1") => Some(1.0), Some("1.25") => Some(1.25),
            Some("1.5") => Some(1.5), Some("2") => Some(2.0), _ => None,
        }
    } else { None };
    let Some(scale) = scale.filter(|_| args.next().is_none()) else {
        println!(r#"{{"probe":"studio-layout","status":"failed","code":"arguments"}}"#);
        std::process::exit(2);
    };
    let hosted = std::env::var("GITHUB_ACTIONS").ok().as_deref() == Some("true")
        && std::env::var("RUNNER_ENVIRONMENT").ok().as_deref() == Some("github-hosted")
        && std::env::var("GITHUB_JOB").ok().as_deref() == Some("native")
        && matches!(std::env::var("RUNNER_OS").ok().as_deref(), Some("Windows" | "Linux"));
    if !hosted {
        println!(r#"{{"probe":"studio-layout","status":"failed","code":"hosted-required"}}"#);
        std::process::exit(1);
    }
    let evidence = match evidence_directory(scale) {
        Ok(directory) => directory,
        Err(code) => {
            println!(r#"{{"probe":"studio-layout","status":"failed","code":"{code}"}}"#);
            std::process::exit(1);
        }
    };
    let ui = match DeskWindow::new() {
        Ok(ui) => {
            ui.set_windows_typography(cfg!(target_os = "windows"));
            ui
        }
        Err(_) => {
            println!(r#"{{"probe":"studio-layout","status":"failed","code":"window-create"}}"#);
            std::process::exit(1);
        }
    };
    // Capture operation names only. Never print callback values or synthetic paths.
    let actions = Rc::new(RefCell::new(Vec::<String>::new()));
    let received = actions.clone();
    ui.global::<Desk>().on_action(move |op, value| {
        let event = probe_event(op.as_str(), value.as_str());
        received.borrow_mut().push(event);
    });
    if ui.show().is_err() {
        println!(r#"{{"probe":"studio-layout","status":"failed","code":"window-show"}}"#);
        std::process::exit(1);
    }
    let state = Rc::new(RefCell::new(Probe {
        short: None, short_done: false, zip_checked: false, cases: cases(), phase: Phase::Configure, english: HashMap::new(),
        previous: HashMap::new(), count: 0, evidence_count: 0, path_probe: None, settle_until: None,
        result: None, started: Instant::now(),
    }));
    // Recreate only views with private expansion state, so each case starts closed.
    let active = Rc::new(RefCell::new(ui));
    let shared = state.clone();
    let timer = Timer::default();
    timer.start(TimerMode::Repeated, Duration::from_millis(100), move || {
        let Some(ui) = active.borrow().as_weak().upgrade() else { return };
        let mut s = shared.borrow_mut();
        if let Some(until) = s.settle_until {
            if Instant::now() < until { return; }
            s.settle_until = None;
        }
        let short_timed_out = s.started.elapsed() > Duration::from_secs(600);
        if let Some(short) = s.short.as_mut() {
            if short_timed_out {
                let case = short.current.map(ShortCase::base).unwrap_or(Case { wide: false, lang: 0, view: 5 });
                s.result = Some(Err(("timeout", case)));
                let _ = slint::quit_event_loop();
                return;
            }
            let outcome = short_step(&active, &actions, short);
            match outcome {
                Ok(true) => { s.short = None; s.short_done = true; }
                Ok(false) => { s.settle_until = Some(Instant::now() + Duration::from_millis(150)); }
                Err((code, case)) => {
                    s.result = Some(Err((code, case)));
                    let _ = slint::quit_event_loop();
                }
            }
            return;
        }
        let phase = s.phase;
        let case = match phase {
            Phase::Configure => {
                if !s.zip_checked {
                    s.zip_checked = true;
                    if !zip_action_contract(&ui) {
                        s.result = Some(Err(("view-unchanged", Case { wide: false, lang: 0, view: 0 })));
                        let _ = slint::quit_event_loop();
                        return;
                    }
                }
                if !actions.borrow().is_empty() {
                    let case = Case { wide: false, lang: 0, view: 0 };
                    s.result = Some(Err(("unexpected-callback", case)));
                    let _ = slint::quit_event_loop();
                    return;
                }
                if let Some(case) = s.cases.pop_front() {
                    // Let the previous review unmount and clear its pending state first.
                    let studio = ui.global::<Studio>();
                    studio.set_v_review_stage(0);
                    studio.set_v_review_token("".into());
                    studio.set_k_reviewing(false);
                    studio.set_k_review_id("".into());
                    studio.set_m_reviewing(false);
                    s.phase = Phase::Prepare(case);
                } else if scale == 2.0 && !s.short_done {
                    s.short = Some(ShortProbe::new());
                    return;
                } else {
                    s.result = Some(if evidence.is_some() && s.evidence_count != 66 {
                        Err(("evidence-count", Case { wide: false, lang: 0, view: 0 }))
                    } else { Ok(s.count) });
                    let _ = slint::quit_event_loop();
                }
                return;
            }
            Phase::Prepare(c) | Phase::PrimeArea(c) | Phase::WaitArea(c) | Phase::Inspect(c)
            | Phase::PathFirst(c) | Phase::PathSecond(c) | Phase::PathRestored(c) | Phase::ReviewInspect(c)
            | Phase::CheckCancel(c) | Phase::CheckConfirm(c)
            | Phase::CheckConfirmed(c) | Phase::FormInspect(c)
            | Phase::TabToEntry(c, _) | Phase::CheckMigrationOpen(c, _)
            | Phase::TabToMigrationPreview(c, _) | Phase::CheckEntryTarget(c)
            | Phase::CheckRestoreFocus(c) | Phase::CheckRestoreTarget(c)
            | Phase::SeekLanguage(c, _) | Phase::TabToReview(c, _) | Phase::CheckReview(c, _)
            | Phase::TabToAnnotation(c, _) | Phase::CheckMoment(c) | Phase::TabToSave(c, _) | Phase::SaveReady(c) | Phase::CheckAnnotation(c)
            | Phase::Correction(c, _, _)
            | Phase::TabToTarget(c, _) | Phase::CheckTarget(c) | Phase::CheckAreaCancel(c) => c,
        };
        // Capture the actionable state before Enter or Escape can dismiss or disable it.
        // A failed later assertion prevents the hosted evidence from being accepted.
        let evidence_point = matches!((phase, case.view),
            (Phase::TabToEntry(_, 13), 0) | (Phase::Inspect(_), 1 | 2 | 4 | 6)
            | (Phase::CheckConfirm(_), 3 | 7) | (Phase::CheckMigrationOpen(_, _), 5)
            | (Phase::TabToTarget(_, 26), 8) | (Phase::TabToTarget(_, 21), 9)
            | (Phase::CheckAreaCancel(_), 10) | (Phase::SaveReady(_), 11));
        let capture_failure = if matches!(phase, Phase::SaveReady(_)) &&
            (!ui.global::<Studio>().get_v_annotation_review_open() || ui.global::<Studio>().get_v_annotation_navigation_focus() != 3) {
            Some("annotation-save-action")
        } else if evidence_point && case.view == 11 && annotation_link_failure(&ui).is_some() {
            annotation_link_failure(&ui)
        } else if evidence_point && case.view == 11 && ui.global::<Studio>().get_v_annotation_time().as_str() != "1200" {
            Some("annotation-evidence-time")
        } else if s.started.elapsed() <= Duration::from_secs(600)
            && evidence_point && retained_case(case)
        {
            if let Some(directory) = evidence.as_deref() {
                if !actions.borrow().is_empty() { Some("evidence-unexpected-action") }
                else {
                    match write_evidence(&ui, case, scale, directory) {
                        Ok(()) => { s.evidence_count += 1; None }
                        Err(code) => Some(code),
                    }
                }
            } else { None }
        } else { None };
        let failure = if s.started.elapsed() > Duration::from_secs(600) {
            Some("timeout")
        } else if capture_failure.is_some() {
            capture_failure
        } else {
            match phase {
                Phase::Prepare(_) => {
                    if matches!(case.view, 0 | 5 | 8 | 9 | 10 | 11) {
                        match DeskWindow::new() {
                            Err(_) => Some("window-create"),
                            Ok(next) => {
                                next.set_windows_typography(cfg!(target_os = "windows"));
                                let received = actions.clone();
                                next.global::<Desk>().on_action(move |op, value| {
                                    let event = probe_event(op.as_str(), value.as_str());
                                    received.borrow_mut().push(event);
                                });
                                configure(&next, case);
                                if next.show().is_err() { Some("window-show") }
                                else if ui.hide().is_err() { Some("window-hide") }
                                else {
                                    *active.borrow_mut() = next;
                                    s.phase = if matches!(case.view, 10 | 11) { Phase::PrimeArea(case) }
                                        else { Phase::Inspect(case) };
                                    None
                                }
                            }
                        }
                    } else {
                        configure(&ui, case);
                        s.phase = if matches!(case.view, 10 | 11) { Phase::PrimeArea(case) }
                            else { Phase::Inspect(case) };
                        None
                    }
                }
                Phase::PrimeArea(_) => {
                    // Let the initial clip and region mount before changing the revision.
                    if !actions.borrow().is_empty() { Some("unexpected-config-action") }
                    else if ui.global::<Studio>().get_v_area_revision() != 1 { Some("area-initial-revision") }
                    else {
                        match inspect(&ui, case, scale) {
                            Err(code) => Some(code),
                            Ok(_) => {
                                ui.global::<Studio>().set_v_area_revision(2);
                                s.phase = Phase::WaitArea(case);
                                None
                            }
                        }
                    }
                }
                Phase::WaitArea(_) => {
                    // A later timer tick allows the Slint changed handler and rendering to settle.
                    if !actions.borrow().is_empty() { Some("unexpected-config-action") }
                    else if ui.global::<Studio>().get_v_area_revision() != 2 { Some("area-sync-revision") }
                    else {
                        match inspect(&ui, case, scale) {
                            Err(code) => Some(code),
                            Ok(_) => { s.phase = Phase::Inspect(case); None }
                        }
                    }
                }
                Phase::Inspect(_) if matches!(case.view, 3 | 4) => {
                    let result = (|| -> Result<(), &'static str> {
                        if !actions.borrow().is_empty() || !path_context(&ui, case, REVIEW_ORIGINAL) {
                            return Err("path-context");
                        }
                        let original = path_pixels(&ui, case, scale)?;
                        s.path_probe = Some(PathProbe { original, first: None, focus: path_focus(&ui) });
                        ui.global::<Studio>().set_v_review_path(REVIEW_NARROW.into());
                        s.phase = Phase::PathFirst(case);
                        Ok(())
                    })();
                    result.err()
                }
                Phase::PathFirst(_) => {
                    let result = (|| -> Result<(), &'static str> {
                        if !actions.borrow().is_empty() || !path_context(&ui, case, REVIEW_NARROW) {
                            return Err("path-context");
                        }
                        let probe = s.path_probe.as_mut().ok_or("path-state")?;
                        if path_focus(&ui) != probe.focus { return Err("path-focus"); }
                        probe.first = Some(path_pixels(&ui, case, scale)?);
                        ui.global::<Studio>().set_v_review_path(REVIEW_WIDE.into());
                        s.phase = Phase::PathSecond(case);
                        Ok(())
                    })();
                    result.err()
                }
                Phase::PathSecond(_) => {
                    let result = (|| -> Result<(), &'static str> {
                        if !actions.borrow().is_empty() || !path_context(&ui, case, REVIEW_WIDE) {
                            return Err("path-context");
                        }
                        let probe = s.path_probe.as_ref().ok_or("path-state")?;
                        if path_focus(&ui) != probe.focus { return Err("path-focus"); }
                        let second = path_pixels(&ui, case, scale)?;
                        if !path_difference(probe.first.as_ref().ok_or("path-state")?, &second) {
                            return Err("review-path-not-visible");
                        }
                        ui.global::<Studio>().set_v_review_path(REVIEW_ORIGINAL.into());
                        s.phase = Phase::PathRestored(case);
                        Ok(())
                    })();
                    result.err()
                }
                Phase::PathRestored(_) => {
                    let result = (|| -> Result<(), &'static str> {
                        if !actions.borrow().is_empty() || !path_context(&ui, case, REVIEW_ORIGINAL) {
                            return Err("path-context");
                        }
                        let probe = s.path_probe.as_ref().ok_or("path-state")?;
                        if path_focus(&ui) != probe.focus { return Err("path-focus"); }
                        if !path_restored(&probe.original, &path_pixels(&ui, case, scale)?) {
                            return Err("path-restore");
                        }
                        s.path_probe = None;
                        s.phase = Phase::ReviewInspect(case);
                        Ok(())
                    })();
                    result.err()
                }
                Phase::Inspect(_) | Phase::ReviewInspect(_) => if !actions.borrow().is_empty() { Some("unexpected-config-action") }
                else { match inspect(&ui, case, scale) {
                    Err(code) => Some(code),
                    Ok(hash) => {
                        if case.view == 11 {
                            // Locate the language trigger without activating unrelated controls.
                            key(&ui, "\t");
                            s.phase = Phase::SeekLanguage(case, 1);
                            return;
                        }
                        let slot = (case.wide, case.view);
                        if case.lang == 0 && case.view != 5 { s.english.insert(slot, hash); }
                        if case.view != 5 && case.lang >= 2 && s.english.get(&slot) == Some(&hash) {
                            Some("language-unchanged")
                        } else if case.view != 5 && s.previous.get(&(case.wide, case.lang)) == Some(&hash) {
                            Some("view-unchanged")
                        } else {
                            s.previous.insert((case.wide, case.lang), hash);
                            if matches!(case.view, 0 | 5 | 8 | 9 | 10) {
                                key(&ui, "\t");
                                s.phase = Phase::SeekLanguage(case, 1);
                            } else if matches!(case.view, 3 | 7) {
                                key(&ui, "\t");
                                s.phase = Phase::CheckConfirm(case);
                            } else if matches!(case.view, 2 | 4 | 6) {
                                key(&ui, "\n");
                                s.phase = Phase::CheckCancel(case);
                            } else {
                                s.count += 1;
                                s.phase = Phase::Configure;
                            }
                            None
                        }
                    }
                } },
                Phase::CheckCancel(_) => {
                    let expected = match case.view {
                        2 => "knowledge-cancel-review", 4 | 10 => "video-cancel-review",
                        _ => "studio-migration-cancel",
                    };
                    let events = std::mem::take(&mut *actions.borrow_mut());
                    if events.len() != 1 || events[0] != expected { Some("cancel-focus") }
                    else { s.count += 1; s.phase = Phase::Configure; None }
                }
                Phase::CheckConfirm(_) => {
                    // A Tab followed by Enter must explicitly reach the first confirmation.
                    if !actions.borrow().is_empty() { Some("unexpected-key-action") }
                    else { key(&ui, "\n"); s.phase = Phase::CheckConfirmed(case); None }
                }
                Phase::CheckConfirmed(_) => {
                    let events = std::mem::take(&mut *actions.borrow_mut());
                    if events.len() != 1 || events[0] != (if case.view == 7 { "knowledge-confirm" } else { "video-confirm-review" }) { Some("confirm-step-one") }
                    else { s.count += 1; s.phase = Phase::Configure; None }
                }
                Phase::TabToEntry(_, n) => {
                    // Files exposes the migration entry through its actual keyboard focus.
                    if !actions.borrow().is_empty() || ui.get_language_panel_open() || ui.get_status_panel_open() {
                        Some("unexpected-key-action")
                    } else if case.view == 5 && ui.global::<Studio>().get_tab() != 0 {
                        Some("unexpected-entry-action")
                    } else if (case.view == 0 && n == 13)
                        || (case.view == 5 && ui.global::<Studio>().get_m_trigger_focused())
                    {
                        if case.view == 0 {
                            key(&ui, "\n");
                            s.phase = Phase::CheckEntryTarget(case);
                            None
                        } else if ui.global::<Studio>().get_r_trigger_focused() {
                            Some("unexpected-entry-action")
                        } else {
                            match inspect(&ui, case, scale) {
                                Err(code) => Some(code),
                                Ok(hash) => {
                                    key(&ui, "\n");
                                    s.phase = Phase::CheckMigrationOpen(case, hash);
                                    None
                                }
                            }
                        }
                    } else if n >= 40 {
                        Some("unexpected-entry-action")
                    } else {
                        key(&ui, "\t");
                        s.phase = Phase::TabToEntry(case, n + 1);
                        None
                    }
                }
                Phase::CheckMigrationOpen(_, before) => {
                    if !actions.borrow().is_empty() || ui.get_language_panel_open() || ui.get_status_panel_open()
                        || ui.global::<Studio>().get_tab() != 0
                    {
                        Some("unexpected-entry-action")
                    } else {
                        match inspect(&ui, case, scale) {
                            Err(code) => Some(code),
                            Ok(hash) if hash == before => Some("migration-not-open"),
                            Ok(_) => {
                                // A compact form may already have focused its source.
                                s.phase = Phase::TabToMigrationPreview(case, 0);
                                None
                            }
                        }
                    }
                }
                Phase::TabToMigrationPreview(_, n) => {
                    let studio = ui.global::<Studio>();
                    if !actions.borrow().is_empty() || studio.get_tab() != 0
                        || ui.get_language_panel_open() || ui.get_status_panel_open()
                    {
                        Some("unexpected-key-action")
                    } else if studio.get_m_preview_focused() {
                        key(&ui, "\n");
                        s.phase = Phase::CheckEntryTarget(case);
                        None
                    } else if n >= 4 {
                        Some("unexpected-entry-action")
                    } else {
                        key(&ui, "\t");
                        s.phase = Phase::TabToMigrationPreview(case, n + 1);
                        None
                    }
                }
                Phase::CheckEntryTarget(_) => {
                    let events = std::mem::take(&mut *actions.borrow_mut());
                    let expected = if case.view == 5 { "studio-migration-preview" } else { "knowledge-new-game" };
                    if events.len() != 1 || events[0] != expected || ui.get_language_panel_open() || ui.get_status_panel_open() {
                        Some("unexpected-entry-action")
                    } else if case.view == 5 {
                        s.phase = Phase::FormInspect(case);
                        None
                    } else if !cold_entry_unchanged(&ui) {
                        Some("cold-entry-changed")
                    } else {
                        // New game remains verified. Move exactly once to the adjacent restore button.
                        key(&ui, "\t");
                        s.phase = Phase::CheckRestoreFocus(case);
                        None
                    }
                }
                Phase::CheckRestoreFocus(_) => {
                    if !actions.borrow().is_empty() || !cold_entry_unchanged(&ui) {
                        Some("unexpected-restore-focus")
                    } else {
                        key(&ui, "\n");
                        s.phase = Phase::CheckRestoreTarget(case);
                        None
                    }
                }
                Phase::CheckRestoreTarget(_) => {
                    let events = std::mem::take(&mut *actions.borrow_mut());
                    if events.len() != 1 || events[0] != "knowledge-restore-game" || !cold_entry_unchanged(&ui) {
                        Some("restore-entry-target")
                    } else {
                        s.count += 1;
                        s.phase = Phase::Configure;
                        None
                    }
                }
                Phase::SeekLanguage(_, n) => {
                    if !actions.borrow().is_empty() { Some("unexpected-key-action") }
                    else if ui.get_language_trigger_focused() {
                        key(&ui, "\t");
                        s.phase = match case.view {
                            0 | 5 => Phase::TabToEntry(case, 1),
                            11 => Phase::TabToReview(case, 1),
                            _ => Phase::TabToTarget(case, 1),
                        };
                        None
                    } else if n >= 40 { Some("language-focus") }
                    else { key(&ui, "\t"); s.phase = Phase::SeekLanguage(case, n + 1); None }
                }
                Phase::TabToReview(_, n) => {
                    // OpenAI-Codex_AnnotationSeekAZ: Observe the actual Review tab before activation.
                    let studio = ui.global::<Studio>();
                    if !actions.borrow().is_empty() { Some("unexpected-key-action") }
                    else if studio.get_v_annotation_navigation_focus() == 1 {
                        if studio.get_v_annotation_review_open() { Some("review-not-open") }
                        else {
                            match inspect(&ui, case, scale) {
                                Err(code) => Some(code),
                                Ok(hash) => {
                                    key(&ui, "\n");
                                    s.phase = Phase::CheckReview(case, hash);
                                    None
                                }
                            }
                        }
                    } else if n >= 32 || ui.get_language_trigger_focused() {
                        Some("review-not-open")
                    } else {
                        key(&ui, "\t");
                        s.phase = Phase::TabToReview(case, n + 1);
                        None
                    }
                }
                Phase::CheckReview(_, before) => {
                    if !actions.borrow().is_empty() { Some("unexpected-review-action") }
                    else if !ui.global::<Studio>().get_v_annotation_review_open() { Some("review-not-open") }
                    else {
                        match inspect(&ui, case, scale) {
                            Err(code) => Some(code),
                            Ok(hash) if hash == before => Some("review-not-open"),
                            Ok(hash) => {
                                let slot = (case.wide, case.view);
                                if case.lang == 0 { s.english.insert(slot, hash); }
                                if case.lang >= 2 && s.english.get(&slot) == Some(&hash) {
                                    Some("review-language-unchanged")
                                } else {
                                    s.previous.insert((case.wide, case.lang), hash);
                                    key(&ui, "\t");
                                    s.phase = Phase::TabToAnnotation(case, 1);
                                    None
                                }
                            }
                        }
                    }
                }
                Phase::TabToAnnotation(_, n) => {
                    let studio = ui.global::<Studio>();
                    let focus = studio.get_v_annotation_navigation_focus();
                    if !actions.borrow().is_empty() { Some("unexpected-key-action") }
                    else if !studio.get_v_annotation_review_open() { Some("review-not-open") }
                    else if focus == 2 {
                        key(&ui, "\n");
                        s.phase = Phase::CheckMoment(case);
                        None
                    } else if n >= 12 || focus == 1 || focus == 3 {
                        Some("annotation-moment-action")
                    } else {
                        key(&ui, "\t");
                        s.phase = Phase::TabToAnnotation(case, n + 1);
                        None
                    }
                }
                Phase::CheckMoment(_) => {
                    let events = std::mem::take(&mut *actions.borrow_mut());
                    let studio = ui.global::<Studio>();
                    let moments = studio.get_v_moments();
                    if !studio.get_v_annotation_review_open() { Some("review-not-open") }
                    else if events.len() != 1 || events[0] != "video-select-moment:0" {
                        Some("annotation-moment-action")
                    } else if let Some(code) = annotation_link_failure(&ui) {
                        Some(code)
                    } else if !studio.get_v_annotation_time().is_empty() {
                        Some("annotation-moment-time")
                    } else if moments.row_count() != 1
                        || moments.row_data(0).map(|row| row.title.to_string()).as_deref() != Some("1200") {
                        Some("annotation-moment-row")
                    } else {
                        // Emulate only the host's response to the observed selection.
                        studio.set_v_annotation_time("1200".into());
                        studio.set_v_annotation_input_time("".into());
                        key(&ui, "\t");
                        s.phase = Phase::TabToSave(case, 1);
                        None
                    }
                }
                Phase::TabToSave(_, n) => {
                    let studio = ui.global::<Studio>();
                    let focus = studio.get_v_annotation_navigation_focus();
                    if !actions.borrow().is_empty() { Some("annotation-tab-action") }
                    else if !studio.get_v_annotation_review_open() { Some("review-not-open") }
                    else if let Some(code) = annotation_link_failure(&ui) { Some(code) }
                    else if studio.get_v_annotation_time().as_str() != "1200" { Some("annotation-tab-time") }
                    else if focus == 3 {
                        s.phase = Phase::SaveReady(case);
                        None
                    } else if n >= 16 || focus == 1 || focus == 2 {
                        Some("annotation-save-action")
                    } else {
                        key(&ui, "\t");
                        s.phase = Phase::TabToSave(case, n + 1);
                        None
                    }
                }
                Phase::SaveReady(_) => {
                    let studio = ui.global::<Studio>();
                    if !actions.borrow().is_empty() { Some("annotation-tab-action") }
                    else if !studio.get_v_annotation_review_open()
                        || studio.get_v_annotation_navigation_focus() != 3 {
                        Some("annotation-save-action")
                    } else if let Some(code) = annotation_link_failure(&ui) { Some(code) }
                    else if studio.get_v_annotation_time().as_str() != "1200" { Some("annotation-tab-time") }
                    else if let Err(code) = annotation_target_visible(&ui, case, scale) { Some(code) }
                    else {
                        key(&ui, "\n");
                        s.phase = Phase::CheckAnnotation(case);
                        None
                    }
                }
                // OpenAI-Codex_ProbeRestoreBC: Restore the original views 8–10 navigation branches.
                Phase::TabToTarget(_, n) => {
                    // From the language trigger, traverse only. No intermediate control is activated.
                    let target_tab = match case.view { 8 => 26, 9 => 21, 10 => 27, _ => unreachable!() };
                    if !actions.borrow().is_empty() { Some("unexpected-key-action") }
                    else if n == target_tab {
                        key(&ui, "\n");
                        s.phase = Phase::CheckTarget(case);
                        None
                    } else {
                        key(&ui, "\t");
                        s.phase = Phase::TabToTarget(case, n + 1);
                        None
                    }
                }
                Phase::CheckTarget(_) => {
                    let events = std::mem::take(&mut *actions.borrow_mut());
                    let expected = match case.view {
                        8 => "rates", 9 => "video-batch-add", 10 => "video-review-area", _ => unreachable!(),
                    };
                    if events.len() != 1 || events[0] != expected {
                        Some("control-focus")
                    } else if case.view == 10 {
                        // Simulate the host's review response. No permission or files are involved.
                        let studio = ui.global::<Studio>();
                        studio.set_v_review_kind("area".into());
                        studio.set_v_review_token(TOKEN.into());
                        studio.set_v_review_detail("Synthetic rectangle and one mask".into());
                        studio.set_v_review_stage(1);
                        s.phase = Phase::CheckAreaCancel(case);
                        None
                    } else {
                        s.count += 1;
                        s.phase = Phase::Configure;
                        None
                    }
                }
                Phase::CheckAreaCancel(_) => {
                    if !actions.borrow().is_empty() { Some("unexpected-key-action") }
                    else {
                        key(&ui, "\u{1b}");
                        s.phase = Phase::CheckCancel(case);
                        None
                    }
                }
                Phase::CheckAnnotation(_) => {
                    let events = std::mem::take(&mut *actions.borrow_mut());
                    if !ui.global::<Studio>().get_v_annotation_review_open() { Some("review-not-open") }
                    else if events.len() != 1 || events[0] != "video-save-annotation" {
                        Some("annotation-save-action")
                    } else if let Some(code) = annotation_link_failure(&ui) {
                        Some(code)
                    } else if ui.global::<Studio>().get_v_annotation_time().as_str() != "1200" {
                        Some("annotation-save-time")
                    } else {
                        // The existing add-annotation action is already checked. Supply one
                        // synthetic observation only now, so its row cannot change the earlier traversal.
                        let studio = ui.global::<Studio>();
                        studio.set_v_observations(slint::ModelRc::new(slint::VecModel::from(vec![
                            VideoEntry { title: "synthetic-proposal".into(), detail: "1200 ms · Synthetic control".into(),
                                status: "Synthetic".into() }
                        ])));
                        studio.set_v_observation_index(-1);
                        studio.set_v_evidence_description("".into());
                        studio.set_v_can_confirm(false);
                        studio.set_v_can_correct(false);
                        studio.set_v_can_review(false);
                        s.phase = Phase::Correction(case, CorrectionStep::SeekRow, 0);
                        None
                    }
                }
                Phase::Correction(_, step, n) => {
                    // OpenAI-Codex_FocusProbeAX: All actions are intercepted by the synthetic
                    // callback. No host command, file write, or deletion is performed.
                    let studio = ui.global::<Studio>();
                    let focus = studio.get_v_correction_focus();
                    let open = studio.get_v_correction_open();
                    let draft = studio.get_v_correction_has_draft();
                    let events = actions.borrow();
                    let unexpected = !events.is_empty();
                    drop(events);
                    let current = annotation_link_current(&ui)
                        && studio.get_v_observation_index() == 0
                        && studio.get_v_can_correct()
                        && studio.get_v_evidence_description().as_str() == "Synthetic evidence";
                    let next = |step| Phase::Correction(case, step, 0);
                    let seek = |step| Phase::Correction(case, step, n + 1);
                    match step {
                        CorrectionStep::SeekRow => {
                            if unexpected { Some("correction-row-unexpected") }
                            else if open || draft { Some("correction-row-state") }
                            else if focus == 4 {
                                key(&ui, "\n"); s.phase = next(CorrectionStep::RowReply); None
                            } else if n >= 96 { Some("correction-row-focus") }
                            else { key(&ui, "\t"); s.phase = seek(step); None }
                        }
                        CorrectionStep::RowReply => {
                            let received = std::mem::take(&mut *actions.borrow_mut());
                            if received.len() != 1 || received[0] != "video-select-observation:0" {
                                Some("correction-row-action")
                            } else if let Some(code) = annotation_link_failure(&ui) {
                                Some(code)
                            } else {
                                // Only acknowledge the exact selected row after the real UI callback.
                                studio.set_v_observation_index(0);
                                studio.set_v_evidence_description("Synthetic evidence".into());
                                studio.set_v_can_confirm(true);
                                studio.set_v_can_correct(true);
                                studio.set_v_can_review(true);
                                s.phase = next(CorrectionStep::SeekTrigger); None
                            }
                        }
                        CorrectionStep::SeekTrigger => {
                            if unexpected { Some("correction-trigger-action") }
                            else if !current { Some("correction-trigger-evidence") }
                            else if open || draft { Some("correction-trigger-state") }
                            else if focus == 1 {
                                key(&ui, "\n"); s.phase = next(CorrectionStep::Opened); None
                            } else if n >= 96 { Some("correction-trigger-focus") }
                            else { key(&ui, "\t"); s.phase = seek(step); None }
                        }
                        CorrectionStep::Opened | CorrectionStep::Reopened | CorrectionStep::FinalOpened => {
                            // OpenAI-Codex_StudioFocusBD: Wait for the conditional field's real focus.
                            // Never type or advance until the same strict focus check succeeds.
                            if !unexpected && current && open && !draft && focus != 5
                                && studio.get_v_annotation_input_time().is_empty() && n < 10
                            {
                                s.phase = seek(step);
                                None
                            } else {
                            if unexpected || !current || !open || draft || focus != 5
                                || !studio.get_v_annotation_input_time().is_empty() {
                                Some(if unexpected { "correction-open-action" }
                                    else if !current { "correction-open-evidence" }
                                    else if !open { "correction-open-state" }
                                    else if draft { "correction-open-draft" }
                                    else if focus != 5 { "correction-open-focus" }
                                    else { "correction-open-time" })
                            } else {
                                let value = match step {
                                    CorrectionStep::Opened => "1350",
                                    CorrectionStep::Reopened => "1450",
                                    _ => "1500",
                                };
                                short_type(&ui, value);
                                s.phase = next(match step {
                                    CorrectionStep::Opened => CorrectionStep::TypedEscape,
                                    CorrectionStep::Reopened => CorrectionStep::SeekCancel,
                                    _ => CorrectionStep::ToCancel,
                                }); None
                            }
                            }
                        }
                        CorrectionStep::TypedEscape => {
                            if unexpected || !current || !open || !draft || focus != 5
                                || !studio.get_v_annotation_input_time().is_empty() {
                                Some(if unexpected { "correction-escape-action" }
                                    else if !current { "correction-escape-evidence" }
                                    else if !open || !draft { "correction-escape-draft" }
                                    else if focus != 5 { "correction-escape-focus" }
                                    else { "correction-escape-time" })
                            } else {
                                key(&ui, "\u{1b}"); s.phase = next(CorrectionStep::EscapeClosed); None
                            }
                        }
                        CorrectionStep::EscapeClosed | CorrectionStep::CancelClosed => {
                            if unexpected || !current || open || draft || focus != 1
                                || !studio.get_v_annotation_input_time().is_empty() {
                                Some(if unexpected { "correction-cancel-action" }
                                    else if !current { "correction-cancel-evidence" }
                                    else if open || draft { "correction-cancel-state" }
                                    else if focus != 1 { "correction-cancel-focus" }
                                    else { "correction-cancel-time" })
                            } else {
                                key(&ui, "\n");
                                s.phase = next(if step == CorrectionStep::EscapeClosed {
                                    CorrectionStep::Reopened
                                } else { CorrectionStep::FinalOpened }); None
                            }
                        }
                        CorrectionStep::SeekCancel | CorrectionStep::ToCancel => {
                            if unexpected || !current || !open || !draft
                                || !studio.get_v_annotation_input_time().is_empty() {
                                Some("correction-draft")
                            } else if focus == 2 {
                                if step == CorrectionStep::SeekCancel {
                                    key(&ui, "\n"); s.phase = next(CorrectionStep::CancelClosed);
                                } else {
                                    short_back_tab(&ui); s.phase = next(CorrectionStep::BackInput);
                                }
                                None
                            } else if n >= 12 { Some("correction-cancel-focus") }
                            else { key(&ui, "\t"); s.phase = seek(step); None }
                        }
                        CorrectionStep::BackInput => {
                            if unexpected || !current || !open || !draft || focus != 5 {
                                Some("correction-backtab")
                            } else {
                                key(&ui, "\t"); s.phase = next(CorrectionStep::ToCancelAgain); None
                            }
                        }
                        CorrectionStep::ToCancelAgain => {
                            if unexpected || !current || !open || !draft || focus != 2 {
                                Some("correction-tab")
                            } else {
                                key(&ui, "\t"); s.phase = next(CorrectionStep::ToSave); None
                            }
                        }
                        CorrectionStep::ToSave => {
                            if unexpected || !current || !open || !draft || focus != 3
                                || !studio.get_v_annotation_input_time().is_empty() {
                                Some(if unexpected { "correction-save-pending-action" }
                                    else if !current { "correction-save-evidence" }
                                    else if !open || !draft { "correction-save-state" }
                                    else if focus != 3 { "correction-save-focus" }
                                    else { "correction-save-time" })
                            } else {
                                key(&ui, "\n"); s.phase = next(CorrectionStep::Saved); None
                            }
                        }
                        CorrectionStep::Saved => {
                            let received = std::mem::take(&mut *actions.borrow_mut());
                            if received.len() != 1 || received[0] != "video-correct-observation:0" {
                                Some("correction-save-action")
                            } else if !current {
                                Some("correction-save-evidence")
                            } else if studio.get_v_annotation_input_time().as_str() != "1500" {
                                Some("correction-save-time")
                            } else {
                                s.count += 1; s.phase = Phase::Configure; None
                            }
                        }
                    }
                }
                Phase::FormInspect(_) => match inspect(&ui, case, scale) {
                    Err(code) => Some(code),
                    Ok(hash) => {
                        let slot = (case.wide, case.view);
                        if case.lang == 0 { s.english.insert(slot, hash); }
                        if case.lang >= 2 && s.english.get(&slot) == Some(&hash) {
                            Some("form-language-unchanged")
                        } else {
                            s.count += 1; s.phase = Phase::Configure; None
                        }
                    }
                },
                Phase::Configure => unreachable!(),
            }
        };
        // Preserve renderer settling after window changes and visible interactions.
        // Plain Tab traversal still advances on every 100 ms tick.
        let focus_settling = matches!(s.phase,
            Phase::TabToEntry(c, 13) if c.view == 0)
            || matches!(s.phase, Phase::TabToTarget(c, 26) if c.view == 8)
            || matches!(s.phase, Phase::TabToTarget(c, 21) if c.view == 9)
            || matches!(s.phase, Phase::SaveReady(c) if c.view == 11);
        // Allow the focus and local editor state to settle between correction steps.
        let correction_settling = matches!((phase, s.phase),
            (Phase::Correction(_, a, _), Phase::Correction(_, b, _)) if a != b);
        if failure.is_none() && (focus_settling || correction_settling || matches!((phase, s.phase),
            (Phase::Inspect(_), Phase::PathFirst(_)) | (Phase::PathFirst(_), Phase::PathSecond(_))
            | (Phase::PathSecond(_), Phase::PathRestored(_)) | (Phase::PathRestored(_), Phase::ReviewInspect(_))
            | (Phase::Prepare(_), Phase::Inspect(_) | Phase::PrimeArea(_))
            | (Phase::PrimeArea(_), Phase::WaitArea(_))
            | (Phase::TabToEntry(_, _), Phase::CheckMigrationOpen(_, _) | Phase::CheckEntryTarget(_))
            | (Phase::TabToMigrationPreview(_, _), Phase::CheckEntryTarget(_))
            | (Phase::CheckEntryTarget(_), Phase::FormInspect(_))
            | (Phase::CheckRestoreFocus(_), Phase::CheckRestoreTarget(_))
            | (Phase::TabToReview(_, _), Phase::CheckReview(_, _))
            | (Phase::TabToAnnotation(_, _), Phase::CheckMoment(_)) | (Phase::CheckMoment(_), Phase::TabToSave(_, _)) | (Phase::TabToSave(_, _), Phase::SaveReady(_)) | (Phase::SaveReady(_), Phase::CheckAnnotation(_))
            | (Phase::TabToTarget(_, _), Phase::CheckTarget(_))
            | (Phase::CheckTarget(_), Phase::CheckAreaCancel(_))
            | (Phase::CheckAreaCancel(_), Phase::CheckCancel(_))
            | (Phase::CheckConfirm(_), Phase::CheckConfirmed(_))
            | (Phase::Inspect(_), Phase::CheckCancel(_) | Phase::CheckConfirm(_))))
        {
            s.settle_until = Some(Instant::now() + Duration::from_millis(150));
        }
        if let Some(code) = failure {
            if s.path_probe.take().is_some() { ui.global::<Studio>().set_v_review_path(REVIEW_ORIGINAL.into()); }
            s.result = Some(Err((code, case)));
            let _ = slint::quit_event_loop();
        }
    });
    let loop_result = slint::run_event_loop();
    timer.stop();
    let result = state.borrow_mut().result.take();
    if loop_result.is_err() {
        println!(r#"{{"probe":"studio-layout","status":"failed","code":"event-loop"}}"#);
        std::process::exit(1);
    }
    match result {
        Some(Ok(count)) if count != 120 => {
            println!(r#"{{"probe":"studio-layout","status":"failed","code":"case-count"}}"#);
            std::process::exit(1);
        }
        Some(Ok(count)) => println!(
            r#"{{"probe":"studio-layout","status":"passed","scale":{},"cases":{}}}"#, scale, count
        ),
        Some(Err((code, case))) => {
            println!(
                r#"{{"probe":"studio-layout","status":"failed","code":"{}","scale":{},"layout":"{}","language":"{}","view":"{}"}}"#,
                code, scale, if case.wide { "wide" } else { "narrow" }, LANGUAGES[case.lang], VIEWS[case.view]
            );
            std::process::exit(1);
        }
        None => {
            println!(r#"{{"probe":"studio-layout","status":"failed","code":"incomplete"}}"#);
            std::process::exit(1);
        }
    }
}


#[cfg(test)]
mod annotation_frame_tests {
    use super::annotation_frame_visible;

    #[test]
    fn requires_one_complete_outline_and_interior_ink() {
        // OpenAI-Codex_AnnotationProofAS: Synthetic pixels only, with no window.
        let ink = [0xee, 0xf5, 0xfa, 255];
        let dark = [12, 16, 20, 255];
        let frame = |x: usize, y: usize, top: usize, bottom: usize, text: bool, left: bool| {
            (40..240).contains(&x) && (top..bottom).contains(&y)
                && (y < top + 2 || y >= bottom - 2 || (left && x < 42) || x >= 238
                    || (text && (100..140).contains(&x) && x % 4 != 0
                        && (top + 18..top + 26).contains(&y)))
        };
        let bounds = (0, 0, 300, 170);
        assert!(annotation_frame_visible(bounds, 1.0, |x, y|
            if frame(x, y, 30, 76, true, true) { ink } else { dark }));
        assert!(!annotation_frame_visible(bounds, 1.0, |x, y|
            if frame(x, y, 30, 76, true, false) { ink } else { dark }));
        assert!(!annotation_frame_visible(bounds, 1.0, |x, y|
            if frame(x, y, 30, 76, false, true) { ink } else { dark }));
        assert!(!annotation_frame_visible((0, 50, 300, 170), 1.0, |x, y|
            if frame(x, y, 30, 76, true, true) { ink } else { dark }));
        assert!(!annotation_frame_visible(bounds, 1.0, |x, y|
            if frame(x, y, 30, 76, true, true) || frame(x, y, 100, 146, true, true) {
                ink
            } else { dark }));
    }
}
