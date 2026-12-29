//! Hosted synthetic layout probe. This example is never part of the product bundle.
//! OpenAI-Codex_LayoutCoverage
//! OpenAI-Codex_DraftJourneyY
//! OpenAI-Codex_native111_view_probe, OpenAI-Codex_native111_layout_evidence
//! OpenAI-Codex_FirstLaunchProbeZ
//! OpenAI-Codex_HomeModelAX

use slint::{ComponentHandle, LogicalSize, Timer, TimerMode};
use slint::platform::WindowEvent;
use std::cell::RefCell;
use std::collections::{HashMap, HashSet, VecDeque};
use std::io::{BufWriter, Write};
use std::path::{Path, PathBuf};
use std::rc::Rc;
use std::time::Duration;

slint::include_modules!();

const LANGUAGES: [&str; 5] = ["en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"];
const VIEWS: [&str; 10] = [
    "home", "monitor", "teach", "imitate", "ai", "workspace", "settings", "about",
    "consent", "confirmation",
];

#[derive(Clone, Copy)]
struct Case {
    wide: bool,
    language: usize,
    view: usize,
}

impl Case {
    fn size(self) -> (u32, u32) {
        if self.wide { (1200, 760) } else { (720, 480) }
    }

    fn escape_action(self) -> (&'static str, &'static str) {
        match self.view {
            8 => ("decline", ""),
            9 => ("confirm", "no"),
            _ => ("stop", ""),
        }
    }
}

fn cases(scale: f32) -> VecDeque<Case> {
    let views: &[usize] = if scale == 1.0 {
        &[0, 1, 2, 3, 4, 5, 6, 7, 8, 9]
    } else {
        &[0, 1, 2, 3, 5, 6, 8, 9]
    };
    let mut result = VecDeque::new();
    for wide in [false, true] {
        for language in 0..LANGUAGES.len() {
            for &view in views {
                if scale != 1.0 && wide && matches!(view, 2 | 3) { continue; }
                result.push_back(Case { wide, language, view });
            }
        }
    }
    result
}

// These models contain display strings only, without real paths or device identities.
fn sample_list(values: &[&str]) -> slint::ModelRc<slint::SharedString> {
    slint::ModelRc::new(slint::VecModel::from(
        values.iter().map(|value| slint::SharedString::from(*value)).collect::<Vec<_>>()
    ))
}
// Only synthetic values enter Desk. No product controllers or file access are created.
fn configure(ui: &DeskWindow, case: Case) {
    let desk = ui.global::<Desk>();
    desk.set_confirming(false);
    desk.set_lang(case.language as i32);
    desk.set_profile_ready(true);
    desk.set_reset_required(false);
    desk.set_consented(case.view != 8);
    desk.set_page(if case.view < 8 { case.view as i32 } else { 0 });
    desk.set_status("Synthetic layout probe".into());
    desk.set_notice_text("Synthetic notice for hosted layout verification.".into());
    let prompts = [
        "Discard unsaved changes?", "Discard unsaved changes?", "捨棄未儲存的變更？",
        "捨棄未儲存的變更？", "放弃未保存的更改？",
    ];
    let details = [
        "Cancel to keep the current changes.", "Cancel to keep the current changes.",
        "取消以保留目前變更。", "取消以保留目前變更。", "取消以保留当前更改。",
    ];
    let labels = ["Discard and continue", "Discard and continue", "捨棄並繼續", "捨棄並繼續", "放弃并继续"];
    desk.set_prompt(prompts[case.language].into());
    desk.set_prompt_detail(details[case.language].into());
    desk.set_confirm_label(labels[case.language].into());
    desk.set_dirty(case.view == 9);
    desk.set_running(matches!(case.view, 2 | 3));
    desk.set_paused(false);
    desk.set_target_name("Synthetic target".into());
    desk.set_info("Synthetic information".into());
    desk.set_player_x(0.35);
    desk.set_object_x(0.68);
    desk.set_object_y(0.42);
    desk.set_samples(12);
    desk.set_hits(4);
    desk.set_rounds(2);
    desk.set_trained(true);
    desk.set_sources(sample_list(&["Synthetic source A", "Synthetic source B"]));
    desk.set_roots(sample_list(&["Synthetic workspace"]));
    desk.set_files(sample_list(&["Synthetic sample"]));
    desk.set_steps(sample_list(&["Synthetic edit"]));
    desk.set_records(sample_list(&["Synthetic record"]));
    desk.set_devices(sample_list(&["Synthetic input"]));
    desk.set_source_index(0);
    desk.set_root_index(0);
    desk.set_file_index(0);
    desk.set_record_index(0);
    desk.set_file_name("Synthetic sample".into());
    desk.set_document("Synthetic document content.".into());
    desk.set_confirming(case.view == 9);
    let (width, height) = case.size();
    ui.window().set_size(LogicalSize::new(width as f32, height as f32));
}

// Evidence is limited to the synthetic Slint window on an explicitly enabled hosted job.
fn plain_directory(path: &Path) -> bool {
    path.is_absolute() && path.ancestors().all(|part| {
        let Ok(metadata) = std::fs::symlink_metadata(part) else { return false };
        #[cfg(windows)]
        {
            use std::os::windows::fs::MetadataExt;
            if metadata.file_attributes() & 0x400 != 0 { return false; }
        }
        metadata.is_dir() && !metadata.file_type().is_symlink()
    })
}

fn evidence_directory(scale: f32) -> Result<Option<PathBuf>, &'static str> {
    let enabled = scale == 1.0
        && std::env::var("GITHUB_ACTIONS").ok().as_deref() == Some("true")
        && std::env::var("RUNNER_ENVIRONMENT").ok().as_deref() == Some("github-hosted")
        && std::env::var("GITHUB_JOB").ok().as_deref() == Some("native")
        && std::env::var("SHADOWPLAYER_LAYOUT_EVIDENCE").ok().as_deref() == Some("1");
    if !enabled { return Ok(None); }
    let base = std::env::var_os("RUNNER_TEMP").map(PathBuf::from).ok_or("evidence-directory")?;
    if !plain_directory(&base) { return Err("evidence-directory"); }
    let directory = base.join("shadowplayer-layout-raw");
    // create_dir refuses every existing entry, including a dangling link.
    std::fs::create_dir(&directory).map_err(|_| "evidence-directory")?;
    if !plain_directory(&directory) { return Err("evidence-directory"); }
    Ok(Some(directory))
}
// A sampled signature detects unchanged frames during this run only. It is not a golden image.
// OpenAI-Codex_ArenaProofAK: Match only the synthetic play field in narrow practice views.
// Five grid lines, the field fill and both positioned markers distinguish it from UI chrome.
fn arena_matches(
    width: usize, height: usize, scale: f32, pixel: impl Fn(usize, usize) -> [u8; 3],
) -> bool {
    if width == 0 || height == 0 || !scale.is_finite() || !(0.5..=4.0).contains(&scale) {
        return false;
    }
    fn near(p: [u8; 3], color: [u8; 3], tolerance: i32) -> bool {
        p.iter().zip(color).map(|(&a, b)| {
            let d = i32::from(a) - i32::from(b);
            d * d
        }).sum::<i32>() <= tolerance * tolerance
    }
    let top_limit = (156.0 * scale).floor() as usize;
    let bottom = height.saturating_sub((36.0 * scale).ceil() as usize);
    let min_span = (217.0 * scale).ceil() as usize;
    let gap = (12.0 * scale).ceil() as usize;
    if top_limit >= bottom || min_span > width { return false; }
    let grid = [0x1d, 0x30, 0x39];
    let fill = [0x0c, 0x15, 0x1c];
    let grid_at = |x, y| near(pixel(x, y), grid, 23);
    let candidate = |left: usize, right: usize, first_y: usize| {
        let w = (right - left + 1) as f32;
        let h = w / 1.6;
        let top = first_y as f32 - h / 6.0;
        if top < top_limit as f32 - 2.0 * scale
            || top + h > bottom as f32 + 2.0 * scale
            || top < 0.0 || top + h >= height as f32
        { return false; }
        let x0 = left as f32;
        let radius = (2.0 * scale).ceil() as usize;
        // Each line must cover most of the inferred field at the expected spacing.
        for line in 1..=5 {
            let y = (top + h * line as f32 / 6.0).round() as usize;
            let mut best = 0;
            for yy in y.saturating_sub(radius)..=y.saturating_add(radius).min(height - 1) {
                let count = (left..=right).filter(|&x| grid_at(x, yy)).count();
                best = best.max(count);
            }
            if best * 100 < (right - left + 1) * 75 { return false; }
        }
        let mut background = 0;
        for iy in 0..12 {
            for ix in 0..12 {
                let x = (x0 + w * (ix as f32 + 0.5) / 12.0) as usize;
                let y = (top + h * (iy as f32 + 0.5) / 12.0) as usize;
                if x < width && y < height && near(pixel(x, y), fill, 15) { background += 1; }
            }
        }
        if background < 100 { return false; }
        let marker = |cx: f32, cy: f32, mw: f32, mh: f32, color: [u8; 3], fraction: f32| {
            let pad = 2.0 * scale;
            let xa = (cx - mw / 2.0 - pad).floor().max(0.0) as usize;
            let xb = ((cx + mw / 2.0 + pad).ceil() as usize).min(width);
            let ya = (cy - mh / 2.0 - pad).floor().max(0.0) as usize;
            let yb = ((cy + mh / 2.0 + pad).ceil() as usize).min(height);
            let mut count = 0;
            for y in ya..yb {
                for x in xa..xb {
                    count += usize::from(near(pixel(x, y), color, 45));
                }
            }
            count as f32 >= mw * mh * fraction
        };
        let ball = w * 0.035;
        let paddle_h = (h * 0.028).max(5.0 * scale);
        marker(x0 + w * 0.68, top + h * 0.42, ball, ball, [0xff, 0xce, 0x8d], 0.30)
            && marker(x0 + w * 0.35, top + h * 0.89 + paddle_h / 2.0,
                      w * 0.20, paddle_h, [0x8e, 0xea, 0xf1], 0.40)
    };
    for y in top_limit..bottom {
        let mut start = None;
        let mut last = 0;
        let mut hits = 0;
        for x in 0..width {
            if grid_at(x, y) {
                if start.is_none() { start = Some(x); }
                last = x;
                hits += 1;
            } else if let Some(left) = start {
                if x - last > gap {
                    let span = last - left + 1;
                    if span >= min_span && hits * 100 >= span * 80 && candidate(left, last, y) {
                        return true;
                    }
                    start = None;
                    hits = 0;
                }
            }
        }
        if let Some(left) = start {
            let span = last - left + 1;
            if span >= min_span && hits * 100 >= span * 80 && candidate(left, last, y) {
                return true;
            }
        }
    }
    false
}

#[cfg(test)]
mod arena_probe_tests {
    use super::arena_matches;

    fn fixture(scale: f32, field_width: f32, top: f32, missing: u8) -> (usize, usize, Vec<[u8; 3]>) {
        let width = (720.0 * scale) as usize;
        let height = (480.0 * scale) as usize;
        let mut pixels = vec![[0x0c, 0x10, 0x14]; width * height];
        let left = 80.0 * scale;
        let w = field_width * scale;
        let h = w / 1.6;
        let top = top * scale;
        for y in 0..height {
            for x in 0..width {
                let xx = x as f32 - left;
                let yy = y as f32 - top;
                if xx < 0.0 || xx >= w || yy < 0.0 || yy >= h { continue; }
                let mut p = [0x0c, 0x15, 0x1c];
                for line in 1..=5 {
                    if missing != line && (yy - h * line as f32 / 6.0).abs() < 0.6 * scale {
                        p = [0x1d, 0x30, 0x39];
                    }
                }
                let ball = w * 0.035;
                if missing != 6 && (xx - w * 0.68).abs() < ball / 2.0
                    && (yy - h * 0.42).abs() < ball / 2.0
                { p = [0xff, 0xce, 0x8d]; }
                let ph = (h * 0.028).max(5.0 * scale);
                if missing != 7 && (xx - w * 0.35).abs() < w * 0.10
                    && yy >= h * 0.89 && yy < h * 0.89 + ph
                { p = [0x8e, 0xea, 0xf1]; }
                pixels[y * width + x] = p;
            }
        }
        (width, height, pixels)
    }

    #[test]
    fn field_size_grid_and_markers_are_required_at_scaled_sizes() {
        for scale in [1.0, 1.25, 1.5, 2.0] {
            for (w, top, missing, expected) in [
                (224.0, 190.0, 0, true), (115.0, 190.0, 0, false),
                (224.0, 40.0, 0, false), (224.0, 190.0, 3, false),
                (224.0, 190.0, 6, false), (224.0, 190.0, 7, false),
            ] {
                let (width, height, pixels) = fixture(scale, w, top, missing);
                assert_eq!(arena_matches(width, height, scale, |x, y| pixels[y * width + x]), expected);
            }
        }
    }
}

fn inspect(ui: &DeskWindow, case: Case, expected_scale: f32, evidence: Option<&Path>) -> Result<u64, &'static str> {
    let window = ui.window();
    let scale = window.scale_factor();
    if !scale.is_finite() || (scale - expected_scale).abs() > 0.02 {
        return Err("scale-mismatch");
    }
    let size = window.size();
    let logical_width = size.width as f32 / scale;
    let logical_height = size.height as f32 / scale;
    let (requested_width, requested_height) = case.size();
    let width_ok = if case.wide {
        logical_width >= 900.0 && logical_width <= requested_width as f32 + 32.0
    } else {
        logical_width >= 700.0 && logical_width < 900.0
    };
    let height_ok = logical_height >= 440.0 && logical_height <= requested_height as f32 + 32.0;
    if !width_ok || !height_ok {
        return Err("layout-size-mismatch");
    }
    let buffer = window.take_snapshot().map_err(|_| "snapshot-unavailable")?;
    let width = buffer.width() as usize;
    let height = buffer.height() as usize;
    let pixels = buffer.as_slice();
    if width == 0 || height == 0 || width.checked_mul(height) != Some(pixels.len()) {
        return Err("snapshot-empty");
    }
    if width.abs_diff(size.width as usize) > 2 || height.abs_diff(size.height as usize) > 2 {
        return Err("snapshot-size-mismatch");
    }

    if !case.wide && matches!(case.view, 2 | 3)
        && !arena_matches(width, height, scale, |x, y| {
            let p = pixels[y * width + x];
            [p.r, p.g, p.b]
        })
    {
        return Err("practice-arena-size");
    }

    // Exclude the common header, footer and navigation from the content check.
    let left = if case.view >= 8 { 0 } else if case.wide { 196 } else { 0 };
    let top = if case.view >= 8 || case.wide { 56 } else { 156 };
    let x0 = ((left as f32 * scale) as usize).min(width);
    let y0 = ((top as f32 * scale) as usize).min(height);
    let y1 = height.saturating_sub((36.0 * scale) as usize);
    if x0 >= width || y0 >= y1 {
        return Err("content-area-empty");
    }
    let step = (width / 180).max(1);
    let mut colors = [false; 4096];
    let mut opaque = 0usize;
    let mut samples = 0usize;
    let mut hash = 14695981039346656037u64;
    for y in (y0..y1).step_by(step) {
        for x in (x0..width).step_by(step) {
            let p = pixels[y * width + x];
            let bucket = ((p.r as usize >> 4) << 8)
                | ((p.g as usize >> 4) << 4) | (p.b as usize >> 4);
            colors[bucket] = true;
            opaque += usize::from(p.a != 0);
            samples += 1;
            for channel in [p.r, p.g, p.b, p.a] {
                hash = (hash ^ u64::from(channel)).wrapping_mul(1099511628211);
            }
        }
    }
    let color_count = colors.iter().filter(|&&present| present).count();
    if samples < 100 || opaque < samples / 2 || color_count < 4 {
        return Err("content-blank");
    }
    if let Some(directory) = evidence {
        if matches!(case.language, 0 | 2) && case.view < 10 {
            if !plain_directory(directory) { return Err("evidence-directory"); }
            let path = directory.join(format!("{}-{}-{}.ppm", case.language, case.view, u8::from(case.wide)));
            // Only pixels from this existing synthetic Slint snapshot are written.
            let file = std::fs::OpenOptions::new().write(true).create_new(true)
                .open(path).map_err(|_| "evidence-file")?;
            let mut output = BufWriter::new(file);
            write!(output, "P6\n{width} {height}\n255\n").map_err(|_| "evidence-write")?;
            for pixel in pixels {
                output.write_all(&[pixel.r, pixel.g, pixel.b]).map_err(|_| "evidence-write")?;
            }
            output.flush().map_err(|_| "evidence-write")?;
        }
    }
    Ok(hash)
}

// OpenAI-Codex_GlyphProbeAJ: Compare only the synthetic footer's leftmost 32 logical pixels.
fn status_crop(ui: &DeskWindow, scale: f32) -> Result<(usize, Vec<[u8; 3]>), &'static str> {
    let buffer = ui.window().take_snapshot().map_err(|_| "glyph-snapshot")?;
    let (width, height) = (buffer.width() as usize, buffer.height() as usize);
    let pixels = buffer.as_slice();
    if width == 0 || height == 0 || width.checked_mul(height) != Some(pixels.len()) {
        return Err("glyph-snapshot");
    }
    let right = ((32.0 * scale).floor() as usize).min(width);
    let top = height.saturating_sub((36.0 * scale).floor() as usize);
    if right == 0 || top >= height { return Err("glyph-snapshot"); }
    let mut crop = Vec::with_capacity(right * (height - top));
    for y in top..height {
        for p in &pixels[y * width..y * width + right] {
            crop.push([p.r, p.g, p.b]);
        }
    }
    Ok((right, crop))
}

// Normalize the ink bounds so a repeated missing-glyph box cannot pass by shifting.
fn glyph_ink(background: &[[u8; 3]], rendered: &[[u8; 3]], width: usize, scale: f32)
    -> Option<HashSet<(usize, usize)>>
{
    if width == 0 || background.is_empty() || background.len() != rendered.len()
        || background.len() % width != 0 || !scale.is_finite() || scale <= 0.0
    { return None; }
    let expected = [0x14u8, 0x1c, 0x22];
    if background.iter().any(|p| (0..3).any(|c| p[c].abs_diff(expected[c]) > 4)) {
        return None;
    }
    let points = rendered.iter().zip(background).enumerate().filter_map(|(i, (p, bg))| {
        let brighter = (0..3).map(|c| i32::from(p[c]) - i32::from(bg[c])).sum::<i32>();
        (brighter >= 60).then_some((i % width, i / width))
    }).collect::<Vec<_>>();
    let minimum = (6.0 * scale * scale).ceil() as usize;
    if points.len() < minimum { return None; }
    let min_x = points.iter().map(|p| p.0).min()?;
    let min_y = points.iter().map(|p| p.1).min()?;
    Some(points.into_iter().map(|(x, y)| (x - min_x, y - min_y)).collect())
}

fn same_glyph(a: &HashSet<(usize, usize)>, b: &HashSet<(usize, usize)>) -> bool {
    let common = a.intersection(b).count();
    let total = a.len() + b.len() - common;
    total != 0 && common * 10 >= total * 9
}

fn check_home_glyphs(ui: &DeskWindow, language: usize, scale: f32) -> Result<(), &'static str> {
    let glyphs = match language {
        2 | 3 => ["啟", "查", "與"],
        4 => ["启", "查", "与"],
        _ => return Err("glyph-language"),
    };
    let desk = ui.global::<Desk>();
    let original = desk.get_status();
    // These three glyphs only detect blank or repeated boxes, not full text correctness.
    let original_pixels = status_crop(ui, scale)?;
    let result = (|| {
        desk.set_status("".into());
        let (width, background) = status_crop(ui, scale)?;
        let mut seen = Vec::new();
        let empty_codes = ["glyph-cell-1-empty", "glyph-cell-2-empty", "glyph-cell-3-empty"];
        let duplicate_codes = ["glyph-cell-1-duplicate", "glyph-cell-2-duplicate", "glyph-cell-3-duplicate"];
        for (index, glyph) in glyphs.iter().enumerate() {
            desk.set_status((*glyph).into());
            let (current_width, rendered) = status_crop(ui, scale)?;
            if current_width != width { return Err("glyph-snapshot"); }
            let ink = glyph_ink(&background, &rendered, width, scale).ok_or(empty_codes[index])?;
            if seen.iter().any(|previous| same_glyph(previous, &ink)) {
                return Err(duplicate_codes[index]);
            }
            seen.push(ink);
        }
        Ok(())
    })();
    // Restore the original synthetic status even when a snapshot or glyph check fails.
    desk.set_status(original);
    if result.is_ok() {
        let restored = status_crop(ui, scale).map_err(|_| "glyph-restore")?;
        if restored != original_pixels { return Err("glyph-restore"); }
    }
    result
}

#[cfg(test)]
mod glyph_probe_tests {
    use super::{glyph_ink, same_glyph};

    #[test]
    fn blank_and_repeated_ink_are_rejected() {
        let bg = vec![[0x14, 0x1c, 0x22]; 64];
        assert!(glyph_ink(&bg, &bg, 8, 1.0).is_none());
        let mut first = bg.clone();
        let mut shifted = bg.clone();
        let mut different = bg.clone();
        for i in 0..6 {
            first[i * 8] = [0xa8, 0xbb, 0xc5];
            shifted[i * 8 + 2] = [0xa8, 0xbb, 0xc5];
            different[i] = [0xa8, 0xbb, 0xc5];
        }
        let first = glyph_ink(&bg, &first, 8, 1.0).unwrap();
        let shifted = glyph_ink(&bg, &shifted, 8, 1.0).unwrap();
        let different = glyph_ink(&bg, &different, 8, 1.0).unwrap();
        assert!(same_glyph(&first, &shifted));
        assert!(!same_glyph(&first, &different));
        assert!(glyph_ink(&bg, &bg[..63], 8, 1.0).is_none());
        assert!(glyph_ink(&bg, &first_pixels(), 8, 2.0).is_none());
    }

    fn first_pixels() -> Vec<[u8; 3]> {
        let mut pixels = vec![[0x14, 0x1c, 0x22]; 64];
        pixels[0] = [0xa8, 0xbb, 0xc5];
        pixels
    }
}

// OpenAI-Codex_KeyboardPanels: Inject keys into Slint only, never the host OS.
fn dispatch_probe_key(ui: &DeskWindow, text: &str) {
    ui.window().dispatch_event(WindowEvent::KeyPressed { text: text.into() });
    ui.window().dispatch_event(WindowEvent::KeyReleased { text: text.into() });
}

// Anchor traversal to exposed shell focus and the complete navigation sequence.
#[derive(Clone, Copy)]
enum HomePhase {
    SeekLanguage(u8),
    Activate(u8),
    Check(u8),
    ReturnLanguage(u8),
    LanguageOpened,
    LanguageClosed,
}

#[derive(Clone, Copy)]
enum KeyboardPhase {
    TabFocused,
    Opened,
    Dismissed,
    RetabFocused,
    Reopened,
    Stopped,
}

fn restore_keyboard(ui: &DeskWindow, probe: &mut Probe, actions: &Rc<RefCell<Vec<(String, String)>>>) {
    if let Some((running, paused)) = probe.keyboard_state.take() {
        let desk = ui.global::<Desk>();
        desk.set_running(running);
        desk.set_paused(paused);
    }
    actions.borrow_mut().clear();
}

fn keyboard_fail(ui: &DeskWindow, probe: &mut Probe, actions: &Rc<RefCell<Vec<(String, String)>>>,
                 code: &'static str, case: Case) {
    restore_keyboard(ui, probe, actions);
    fail(probe, code, case);
}

// OpenAI-Codex_DraftJourneyY: Exercise the real SettingsPage draft lifecycle.
#[derive(Clone)]
struct RateDraftState {
    mode: i32,
    key: i32,
    full: i32,
    key_draft: String,
    full_draft: String,
    initialized: bool,
    request_mode: i32,
    request_key: String,
    request_full: String,
}

impl RateDraftState {
    fn read(ui: &DeskWindow) -> Self {
        let desk = ui.global::<Desk>();
        Self {
            mode: desk.get_mode(), key: desk.get_key_rate(), full: desk.get_full_rate(),
            key_draft: desk.get_rate_key_draft().to_string(),
            full_draft: desk.get_rate_full_draft().to_string(),
            initialized: desk.get_rate_draft_initialized(),
            request_mode: desk.get_rate_request_mode(),
            request_key: desk.get_rate_request_key().to_string(),
            request_full: desk.get_rate_request_full().to_string(),
        }
    }

    fn restore(&self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        desk.set_rate_request_mode(-1);
        desk.set_mode(self.mode);
        desk.set_key_rate(self.key);
        desk.set_full_rate(self.full);
        desk.set_rate_key_draft(self.key_draft.as_str().into());
        desk.set_rate_full_draft(self.full_draft.as_str().into());
        desk.set_rate_draft_initialized(self.initialized);
        desk.set_rate_request_key(self.request_key.as_str().into());
        desk.set_rate_request_full(self.request_full.as_str().into());
        desk.set_rate_request_mode(self.request_mode);
    }

    fn applied_matches(&self, ui: &DeskWindow, mode: i32) -> bool {
        let desk = ui.global::<Desk>();
        desk.get_mode() == mode && desk.get_key_rate() == self.key && desk.get_full_rate() == self.full
    }
}

fn rate_draft_is(ui: &DeskWindow, key: &str, full: &str) -> bool {
    let desk = ui.global::<Desk>();
    desk.get_rate_key_draft().to_string() == key && desk.get_rate_full_draft().to_string() == full
}

#[derive(Clone, Copy)]
enum RatePhase {
    Incomplete,
    Empty,
    Resume,
    Pending,
    Partial,
    Accepted,
    Restored,
}

fn rate_fail(ui: &DeskWindow, probe: &mut Probe, actions: &Rc<RefCell<Vec<(String, String)>>>,
             code: &'static str, case: Case) {
    if let Some(saved) = probe.rate_state.take() { saved.restore(ui); }
    actions.borrow_mut().clear();
    fail(probe, code, case);
}

// OpenAI-Codex_CompactProofAL
// This separate pass never writes evidence images or changes the original case count.
fn compact_snapshot(ui: &DeskWindow, width: f32, height: f32) -> Result<u64, &'static str> {
    let window = ui.window();
    let scale = window.scale_factor();
    if !scale.is_finite() || (scale - 2.0).abs() > 0.02 { return Err("compact-scale"); }
    let size = window.size();
    if (size.width as f32 / scale - width).abs() > 1.5
        || (size.height as f32 / scale - height).abs() > 1.5
    { return Err("compact-size"); }
    let image = window.take_snapshot().map_err(|_| "compact-snapshot")?;
    let (w, h) = (image.width() as usize, image.height() as usize);
    let pixels = image.as_slice();
    if w.abs_diff(size.width as usize) > 2 || h.abs_diff(size.height as usize) > 2
        || w.checked_mul(h) != Some(pixels.len())
    { return Err("compact-snapshot"); }
    // Inspect the rendered content between the existing header and footer.
    if ui.get_compact_shell_active() != (height < 480.0) { return Err("compact-mode"); }
    let header = if ui.get_compact_shell_active() { 48.0 } else { 56.0 };
    let top = (header * scale).ceil() as usize;
    let footer = if ui.get_compact_shell_active() { 48.0 } else { 36.0 };
    let bottom = h.saturating_sub((footer * scale).ceil() as usize);
    if w == 0 || top >= bottom { return Err("compact-content"); }
    let mut colors = [false; 4096];
    let mut opaque = 0usize;
    let mut samples = 0usize;
    let mut hash = 14695981039346656037u64;
    let step = (w / 240).max(1);
    for y in (top..bottom).step_by(step) {
        for x in (0..w).step_by(step) {
            let p = pixels[y * w + x];
            colors[((p.r as usize >> 4) << 8) | ((p.g as usize >> 4) << 4)
                | (p.b as usize >> 4)] = true;
            opaque += usize::from(p.a != 0);
            samples += 1;
            for channel in [p.r, p.g, p.b, p.a] {
                hash = (hash ^ u64::from(channel)).wrapping_mul(1099511628211);
            }
        }
    }
    if samples < 100 || opaque < samples / 2 || colors.iter().filter(|&&v| v).count() < 4 {
        return Err("compact-content");
    }
    Ok(hash)
}

#[derive(Clone, Copy)]
enum CompactPhase {
    Baseline,
    Page(u8),
    SeekNavigation(u8, u8, bool),
    NavigationOpen(u8, bool),
    NavigationTabs(u8, u8),
    NavigationChosen(u8),
    NavigationClosed,
    SeekStop(u8),
    StopFocus,
    StopClicked,
    SeekLanguage(u8),
    LanguageOpen,
    LanguageClosed,
    Stopped,
    Wide,
    WideSeek(u8),
    WideOpen,
    WideClosed,
    Restored,
    RestoredFocus(u8),
    RestoredOpen,
    RestoredClosed,
}


fn compact_fail(ui: &DeskWindow, probe: &mut Probe, actions: &Rc<RefCell<Vec<(String, String)>>>,
                code: &'static str) {
    // The synthetic window is restored even when a dynamic check fails.
    let desk = ui.global::<Desk>();
    desk.set_running(false);
    desk.set_paused(false);
    ui.window().set_size(LogicalSize::new(720.0, 480.0));
    actions.borrow_mut().clear();
    fail(probe, code, Case { wide: false, language: 0, view: 0 });
}

enum Phase {
    Configure,
    Inspect(Case),
    CheckAction(Case),
    Keyboard(Case, KeyboardPhase),
    Home(Case, HomePhase),
    Rate(Case, RatePhase),
    Compact(CompactPhase),
}

// Only fixed codes are reported. Callback values never leave the probe.
#[derive(Clone, Copy)]
enum EscapeFailure {
    Missing,
    Duplicate,
    Action,
    Value,
    Confirmation,
    Consent,
    Running,
}

impl EscapeFailure {
    fn code(self) -> &'static str {
        match self {
            Self::Missing => "escape-missing-callback",
            Self::Duplicate => "escape-duplicate-callback",
            Self::Action => "escape-action-kind",
            Self::Value => "escape-action-value",
            Self::Confirmation => "escape-confirmation-state",
            Self::Consent => "escape-consent-state",
            Self::Running => "escape-running-state",
        }
    }
}

fn failure_record(code: &'static str, case: Case, scale: f32) -> serde_json::Value {
    serde_json::json!({
        "code": code, "scale": scale,
        "layout": if case.wide { "standard" } else { "narrow" },
        "language": LANGUAGES[case.language], "view": VIEWS[case.view],
    })
}

struct Probe {
    remaining: VecDeque<Case>,
    phase: Phase,
    count: usize,
    previous: Option<(Case, u64)>,
    english: HashMap<(bool, usize), u64>,
    result: Option<Result<usize, (&'static str, Case)>>,
    escape_failures: Vec<(EscapeFailure, Case)>,
    terminal: Option<(&'static str, Case)>,
    keyboard_state: Option<(bool, bool)>,
    rate_state: Option<RateDraftState>,
    home_training_ready: Option<bool>,
    home_model_state: Option<(i32, bool)>,
    compact_done: bool,
    compact_hashes: Vec<u64>,
}

fn home_fail(ui: &DeskWindow, probe: &mut Probe, actions: &Rc<RefCell<Vec<(String, String)>>>,
             code: &'static str, case: Case) {
    let desk = ui.global::<Desk>();
    if let Some((samples, variety)) = probe.home_model_state.take() {
        desk.set_samples(samples);
        desk.set_samples_need_variety(variety);
    }
    if let Some(ready) = probe.home_training_ready.take() {
        desk.set_training_ready(ready);
        desk.set_paused(false);
    }
    actions.borrow_mut().clear();
    fail(probe, code, case);
}

// The navigation items precede the home content in both shell layouts.
// Check their actual callbacks before treating any following control as a home step.
fn home_action(index: u8, existing_model: bool) -> Option<(&'static str, &'static str)> {
    match index {
        0 => Some(("stop", "")),
        1..=8 => Some(("page", ["0", "1", "2", "3", "4", "5", "6", "7"][(index - 1) as usize])),
        9..=13 => {
            let destinations = if existing_model { ["2", "2", "3", "5", "1"] }
                else { ["2", "3", "2", "5", "1"] };
            Some(("page", destinations[(index - 9) as usize]))
        }
        _ => None,
    }
}

fn fail(probe: &mut Probe, code: &'static str, case: Case) {
    if let Some(&(first, first_case)) = probe.escape_failures.first() {
        // A non-Escape assertion still stops the run immediately.
        probe.terminal = Some((code, case));
        probe.result = Some(Err((first.code(), first_case)));
    } else {
        probe.result = Some(Err((code, case)));
    }
    let _ = slint::quit_event_loop();
}

fn parse_scale() -> Option<f32> {
    let mut args = std::env::args().skip(1);
    if args.next().as_deref() != Some("--scale") { return None; }
    let value = args.next()?;
    if args.next().is_some() { return None; }
    match value.as_str() {
        "1" => Some(1.0),
        "1.25" => Some(1.25),
        "1.5" => Some(1.5),
        "2" => Some(2.0),
        _ => None,
    }
}

fn main() {
    let Some(scale) = parse_scale() else {
        println!(r#"{{"probe":"layout","status":"failed","code":"invalid-arguments"}}"#);
        std::process::exit(2);
    };
    let evidence = match evidence_directory(scale) {
        Ok(directory) => directory,
        Err(code) => {
            println!(r#"{{"probe":"layout","status":"failed","code":"{code}"}}"#);
            std::process::exit(1);
        }
    };
    let ui = match DeskWindow::new() {
        Ok(ui) => ui,
        Err(_) => {
            println!(r#"{{"probe":"layout","status":"failed","code":"window-create"}}"#);
            std::process::exit(1);
        }
    };
    // The window font follows the platform and the current language before it is shown.
    ui.set_windows_typography(cfg!(target_os = "windows"));
    let actions = Rc::new(RefCell::new(Vec::<(String, String)>::new()));
    let received = actions.clone();
    let callback_ui = ui.as_weak();
    ui.global::<Desk>().on_action(move |op, value| {
        if let Some(ui) = callback_ui.upgrade() {
            let desk = ui.global::<Desk>();
            match (op.to_string().as_str(), value.to_string().as_str()) {
                ("stop", "") => { desk.set_running(false); desk.set_paused(true); }
                ("confirm", "no") => { desk.set_confirming(false); }
                ("decline", "") => { desk.set_consented(false); }
                _ => {}
            }
        }
        received.borrow_mut().push((op.to_string(), value.to_string()));
    });
    if ui.show().is_err() {
        println!(r#"{{"probe":"layout","status":"failed","code":"window-show"}}"#);
        std::process::exit(1);
    }
    let probe = Rc::new(RefCell::new(Probe {
        remaining: cases(scale),
        phase: Phase::Configure,
        count: 0,
        previous: None,
        english: HashMap::new(),
        result: None,
        escape_failures: Vec::new(),
        terminal: None,
        keyboard_state: None,
        rate_state: None,
        home_training_ready: None,
        home_model_state: None,
        compact_done: false,
        compact_hashes: Vec::new(),
    }));
    let weak = ui.as_weak();
    let state = probe.clone();
    let timer = Timer::default();
    timer.start(TimerMode::Repeated, Duration::from_millis(150), move || {
        let Some(ui) = weak.upgrade() else { return };
        let mut state = state.borrow_mut();
        let phase = std::mem::replace(&mut state.phase, Phase::Configure);
        match phase {
            Phase::Configure => {
                if let Some(case) = state.remaining.pop_front() {
                    actions.borrow_mut().clear();
                    configure(&ui, case);
                    state.phase = Phase::Inspect(case);
                } else if scale == 2.0 && !state.compact_done {
                    state.compact_done = true;
                    configure(&ui, Case { wide: false, language: 0, view: 0 });
                    actions.borrow_mut().clear();
                    state.phase = Phase::Compact(CompactPhase::Baseline);
                } else {
                    state.result = Some(match state.escape_failures.first() {
                        Some(&(first, case)) => Err((first.code(), case)),
                        None => Ok(state.count),
                    });
                    let _ = slint::quit_event_loop();
                }
            }
            Phase::Inspect(case) => {
                let desk = ui.global::<Desk>();
                if desk.get_lang() != case.language as i32
                    || desk.get_page() != if case.view < 8 { case.view as i32 } else { 0 }
                    || desk.get_consented() != (case.view != 8)
                    || desk.get_confirming() != (case.view == 9)
                {
                    fail(&mut state, "state-mismatch", case);
                    return;
                }
                let hash = match inspect(&ui, case, scale, evidence.as_deref()) {
                    Ok(hash) => hash,
                    Err(code) => { fail(&mut state, code, case); return; }
                };
                // Preserve the original snapshot and evidence before changing the synthetic footer.
                if !case.wide && case.view == 0 && matches!(case.language, 2 | 3 | 4) {
                    if let Err(code) = check_home_glyphs(&ui, case.language, scale) {
                        fail(&mut state, code, case);
                        return;
                    }
                }
                if let Some((previous, old_hash)) = state.previous {
                    if previous.wide == case.wide && previous.language == case.language
                        && previous.view != case.view && old_hash == hash
                    {
                        fail(&mut state, "view-unchanged", case);
                        return;
                    }
                }
                if case.language == 0 {
                    state.english.insert((case.wide, case.view), hash);
                } else if case.language == 3
                    && state.english.get(&(case.wide, case.view)) == Some(&hash)
                {
                    fail(&mut state, "language-unchanged", case);
                    return;
                }
                state.previous = Some((case, hash));
                actions.borrow_mut().clear();
                // Exercise drafts after the original snapshot, without changing the case order.
                if scale == 1.0 && !case.wide && case.view == 6 && case.language == 0 {
                    if state.rate_state.is_some() || !desk.get_rate_draft_initialized()
                        || desk.get_rate_request_mode() != -1 {
                        rate_fail(&ui, &mut state, &actions, "rate-initial-state", case);
                        return;
                    }
                    state.rate_state = Some(RateDraftState::read(&ui));
                    desk.set_mode(7);
                    desk.set_rate_key_draft("1".into());
                    desk.set_rate_full_draft("".into());
                    state.phase = Phase::Rate(case, RatePhase::Incomplete);
                    return;
                }
                if scale == 1.0 && !case.wide && case.view == 6 && case.language == 1 {
                    let Some(saved) = state.rate_state.clone() else {
                        rate_fail(&ui, &mut state, &actions, "rate-missing-state", case);
                        return;
                    };
                    if !rate_draft_is(&ui, "", "") || !saved.applied_matches(&ui, saved.mode)
                        || desk.get_rate_request_mode() != -1 {
                        rate_fail(&ui, &mut state, &actions, "rate-recreated", case);
                        return;
                    }
                    desk.set_mode(7);
                    state.phase = Phase::Rate(case, RatePhase::Resume);
                    return;
                }
                if scale == 1.0 && case.language == 0 && case.view == 0 {
                    if !desk.get_trained() || desk.get_running() || desk.get_paused()
                        || desk.get_busy() || desk.get_confirming() || !desk.get_consented()
                        || ui.get_language_panel_open() || ui.get_status_panel_open()
                    {
                        fail(&mut state, "home-initial-state", case);
                        return;
                    }
                    state.home_training_ready = Some(desk.get_training_ready());
                    desk.set_training_ready(true);
                    state.phase = Phase::Home(case, HomePhase::SeekLanguage(0));
                    return;
                }
                if scale == 1.0 && !case.wide && case.language == 0 && case.view == 0 {
                    if !ui.get_shell_focus_ready() {
                        fail(&mut state, "keyboard-shell-focus", case);
                        return;
                    }
                    if ui.get_language_panel_open() || ui.get_status_panel_open() {
                        fail(&mut state, "keyboard-initial-panel", case);
                        return;
                    }
                    state.keyboard_state = Some((desk.get_running(), desk.get_paused()));
                    dispatch_probe_key(&ui, "\t");
                    state.phase = Phase::Keyboard(case, KeyboardPhase::TabFocused);
                    return;
                }
                ui.window().dispatch_event(WindowEvent::KeyPressed { text: "\u{1b}".into() });
                ui.window().dispatch_event(WindowEvent::KeyReleased { text: "\u{1b}".into() });
                state.phase = Phase::CheckAction(case);
            }
            Phase::Home(case, step) => {
                let desk = ui.global::<Desk>();
                if state.home_training_ready.is_none() || desk.get_page() != 0
                    || !desk.get_trained() || desk.get_training_ready() != state.home_model_state.is_none()
                    || (state.home_model_state.is_some() && (desk.get_samples() != if case.wide { 12 } else { 5 }
                        || desk.get_samples_need_variety() != case.wide)) || desk.get_running()
                    || desk.get_busy() || desk.get_confirming() || !desk.get_consented()
                {
                    home_fail(&ui, &mut state, &actions, "home-context", case);
                    return;
                }
                match step {
                    HomePhase::SeekLanguage(count) | HomePhase::ReturnLanguage(count) => {
                        if !actions.borrow().is_empty() || ui.get_language_panel_open()
                            || ui.get_status_panel_open() || desk.get_paused()
                        {
                            home_fail(&ui, &mut state, &actions, "home-focus-context", case);
                        } else if ui.get_language_trigger_focused() {
                            if matches!(step, HomePhase::SeekLanguage(_)) {
                                dispatch_probe_key(&ui, "\t");
                                state.phase = Phase::Home(case, HomePhase::Activate(0));
                            } else {
                                dispatch_probe_key(&ui, "\n");
                                state.phase = Phase::Home(case, HomePhase::LanguageOpened);
                            }
                        } else if count >= 48 {
                            home_fail(&ui, &mut state, &actions, "home-language-anchor", case);
                        } else {
                            dispatch_probe_key(&ui, "\t");
                            state.phase = Phase::Home(case, if matches!(step, HomePhase::SeekLanguage(_)) {
                                HomePhase::SeekLanguage(count + 1)
                            } else { HomePhase::ReturnLanguage(count + 1) });
                        }
                    }
                    HomePhase::Activate(index) => {
                        if !actions.borrow().is_empty() || ui.get_language_panel_open()
                            || ui.get_status_panel_open() || desk.get_paused()
                        {
                            home_fail(&ui, &mut state, &actions, "home-activation-context", case);
                        } else {
                            dispatch_probe_key(&ui, "\n");
                            state.phase = Phase::Home(case, HomePhase::Check(index));
                        }
                    }
                    HomePhase::Check(index) => {
                        let matches_action = {
                            let events = actions.borrow();
                            match (events.as_slice(), home_action(index, state.home_model_state.is_some())) {
                                ([(op, value)], Some((expected_op, expected_value))) =>
                                    op == expected_op && value == expected_value,
                                _ => false,
                            }
                        };
                        if !matches_action || ui.get_language_panel_open() || ui.get_status_panel_open()
                            || desk.get_paused() != (index == 0)
                        {
                            home_fail(&ui, &mut state, &actions, "home-action-sequence", case);
                            return;
                        }
                        actions.borrow_mut().clear();
                        if index == 0 { desk.set_paused(false); }
                        if index < 13 {
                            dispatch_probe_key(&ui, "\t");
                            state.phase = Phase::Home(case, HomePhase::Activate(index + 1));
                        } else {
                            state.phase = Phase::Home(case, HomePhase::ReturnLanguage(0));
                        }
                    }
                    HomePhase::LanguageOpened => {
                        if !actions.borrow().is_empty() || !ui.get_language_panel_open()
                            || ui.get_status_panel_open() || desk.get_paused()
                        {
                            home_fail(&ui, &mut state, &actions, "home-return-panel", case);
                        } else {
                            dispatch_probe_key(&ui, "\u{1b}");
                            state.phase = Phase::Home(case, HomePhase::LanguageClosed);
                        }
                    }
                    HomePhase::LanguageClosed => {
                        if !actions.borrow().is_empty() || ui.get_language_panel_open()
                            || ui.get_status_panel_open() || !ui.get_shell_focus_ready() || desk.get_paused()
                        {
                            home_fail(&ui, &mut state, &actions, "home-return-focus", case);
                            return;
                        }
                        // OpenAI-Codex_HomeModelAX: Repeat the real focus traversal with unfinished samples.
                        if state.home_model_state.is_none() {
                            state.home_model_state = Some((desk.get_samples(), desk.get_samples_need_variety()));
                            desk.set_training_ready(false);
                            desk.set_samples(if case.wide { 12 } else { 5 });
                            desk.set_samples_need_variety(case.wide);
                            state.phase = Phase::Home(case, HomePhase::SeekLanguage(0));
                            return;
                        }
                        if let Some((samples, variety)) = state.home_model_state.take() {
                            desk.set_samples(samples);
                            desk.set_samples_need_variety(variety);
                        }
                        if let Some(ready) = state.home_training_ready.take() { desk.set_training_ready(ready); }
                        if !case.wide {
                            state.keyboard_state = Some((desk.get_running(), desk.get_paused()));
                            dispatch_probe_key(&ui, "\t");
                            state.phase = Phase::Keyboard(case, KeyboardPhase::TabFocused);
                        } else {
                            dispatch_probe_key(&ui, "\u{1b}");
                            state.phase = Phase::CheckAction(case);
                        }
                    }
                }
            }
            Phase::Keyboard(case, step) => {
                let desk = ui.global::<Desk>();
                if !matches!(step, KeyboardPhase::Stopped) {
                    if !actions.borrow().is_empty() {
                        keyboard_fail(&ui, &mut state, &actions, "keyboard-unexpected-action", case);
                        return;
                    }
                    if state.keyboard_state != Some((desk.get_running(), desk.get_paused()))
                        || desk.get_confirming() || !desk.get_consented()
                        || desk.get_page() != 0 || desk.get_lang() != 0
                    {
                        keyboard_fail(&ui, &mut state, &actions, "keyboard-context-changed", case);
                        return;
                    }
                }
                match step {
                    KeyboardPhase::TabFocused | KeyboardPhase::RetabFocused => {
                        if ui.get_language_panel_open() || ui.get_status_panel_open() {
                            keyboard_fail(&ui, &mut state, &actions, "keyboard-tab-panel", case);
                        } else if !ui.get_language_trigger_focused() {
                            keyboard_fail(&ui, &mut state, &actions, "keyboard-language-focus", case);
                        } else {
                            dispatch_probe_key(&ui, "\n");
                            state.phase = Phase::Keyboard(case, if matches!(step, KeyboardPhase::TabFocused) {
                                KeyboardPhase::Opened
                            } else { KeyboardPhase::Reopened });
                        }
                    }
                    KeyboardPhase::Opened => {
                        if !ui.get_language_panel_open() || ui.get_status_panel_open() {
                            keyboard_fail(&ui, &mut state, &actions, "keyboard-open-state", case);
                        } else {
                            dispatch_probe_key(&ui, "\u{1b}");
                            state.phase = Phase::Keyboard(case, KeyboardPhase::Dismissed);
                        }
                    }
                    KeyboardPhase::Dismissed => {
                        if ui.get_language_panel_open() || ui.get_status_panel_open() {
                            keyboard_fail(&ui, &mut state, &actions, "keyboard-dismiss-state", case);
                        } else if !ui.get_shell_focus_ready() {
                            keyboard_fail(&ui, &mut state, &actions, "keyboard-restore-focus", case);
                        } else {
                            dispatch_probe_key(&ui, "\t");
                            state.phase = Phase::Keyboard(case, KeyboardPhase::RetabFocused);
                        }
                    }
                    KeyboardPhase::Reopened => {
                        if !ui.get_language_panel_open() || ui.get_status_panel_open() {
                            keyboard_fail(&ui, &mut state, &actions, "keyboard-reopen-state", case);
                        } else {
                            desk.set_running(true);
                            desk.set_paused(false);
                            dispatch_probe_key(&ui, "\u{1b}");
                            state.phase = Phase::Keyboard(case, KeyboardPhase::Stopped);
                        }
                    }
                    KeyboardPhase::Stopped => {
                        let failure = {
                            let events = actions.borrow();
                            if events.len() != 1 { Some("keyboard-stop-count") }
                            else if events[0].0 != "stop" || !events[0].1.is_empty() {
                                Some("keyboard-stop-action")
                            } else if desk.get_running() || !desk.get_paused() {
                                Some("keyboard-stop-running")
                            } else if ui.get_language_panel_open() || ui.get_status_panel_open() {
                                Some("keyboard-stop-panel")
                            } else { None }
                        };
                        restore_keyboard(&ui, &mut state, &actions);
                        if let Some(code) = failure {
                            fail(&mut state, code, case);
                        } else {
                            // Continue the original Escape check with the original synthetic state.
                            dispatch_probe_key(&ui, "\u{1b}");
                            state.phase = Phase::CheckAction(case);
                        }
                    }
                }
            }
            Phase::Rate(case, step) => {
                let desk = ui.global::<Desk>();
                let Some(saved) = state.rate_state.clone() else {
                    rate_fail(&ui, &mut state, &actions, "rate-missing-state", case);
                    return;
                };
                if !actions.borrow().is_empty() {
                    rate_fail(&ui, &mut state, &actions, "rate-unexpected-action", case);
                    return;
                }
                match step {
                    RatePhase::Incomplete => {
                        if !rate_draft_is(&ui, "1", "") || !saved.applied_matches(&ui, 7)
                            || desk.get_rate_request_mode() != -1 {
                            rate_fail(&ui, &mut state, &actions, "rate-incomplete", case);
                            return;
                        }
                        desk.set_rate_key_draft("".into());
                        state.phase = Phase::Rate(case, RatePhase::Empty);
                    }
                    RatePhase::Empty => {
                        if !rate_draft_is(&ui, "", "") || !saved.applied_matches(&ui, 7)
                            || desk.get_rate_request_mode() != -1 {
                            rate_fail(&ui, &mut state, &actions, "rate-empty", case);
                            return;
                        }
                        // Leave the page in its original mode. The empty draft must
                        // survive the normal page sequence and the next SettingsPage init.
                        desk.set_mode(saved.mode);
                        ui.window().dispatch_event(WindowEvent::KeyPressed { text: "\u{1b}".into() });
                        ui.window().dispatch_event(WindowEvent::KeyReleased { text: "\u{1b}".into() });
                        state.phase = Phase::CheckAction(case);
                    }
                    RatePhase::Resume => {
                        if !rate_draft_is(&ui, "", "") || !saved.applied_matches(&ui, 7)
                            || desk.get_rate_request_mode() != -1 {
                            rate_fail(&ui, &mut state, &actions, "rate-resume", case);
                            return;
                        }
                        desk.set_rate_key_draft("120".into());
                        desk.set_rate_full_draft("60".into());
                        state.phase = Phase::Rate(case, RatePhase::Pending);
                    }
                    RatePhase::Pending => {
                        if !rate_draft_is(&ui, "120", "60") || !saved.applied_matches(&ui, 7)
                            || desk.get_rate_request_mode() != -1 {
                            rate_fail(&ui, &mut state, &actions, "rate-unapplied", case);
                            return;
                        }
                        // Simulate the pending request and a partial controller readback.
                        // No callback is invoked. SettingsPage must retain the draft.
                        desk.set_rate_request_key("120".into());
                        desk.set_rate_request_full("60".into());
                        desk.set_rate_request_mode(7);
                        desk.set_key_rate(120);
                        desk.set_full_rate(30);
                        state.phase = Phase::Rate(case, RatePhase::Partial);
                    }
                    RatePhase::Partial => {
                        if !rate_draft_is(&ui, "120", "60") || desk.get_rate_request_mode() != 7
                            || desk.get_mode() != 7 || desk.get_key_rate() != 120
                            || desk.get_full_rate() != 30 {
                            rate_fail(&ui, &mut state, &actions, "rate-partial-readback", case);
                            return;
                        }
                        desk.set_full_rate(60);
                        state.phase = Phase::Rate(case, RatePhase::Accepted);
                    }
                    RatePhase::Accepted => {
                        if !rate_draft_is(&ui, "120", "60") || desk.get_rate_request_mode() != -1
                            || desk.get_mode() != 7 || desk.get_key_rate() != 120
                            || desk.get_full_rate() != 60 {
                            rate_fail(&ui, &mut state, &actions, "rate-matched-readback", case);
                            return;
                        }
                        saved.restore(&ui);
                        state.phase = Phase::Rate(case, RatePhase::Restored);
                    }
                    RatePhase::Restored => {
                        if !saved.applied_matches(&ui, saved.mode)
                            || !rate_draft_is(&ui, &saved.key_draft, &saved.full_draft)
                            || desk.get_rate_request_mode() != saved.request_mode
                            || desk.get_rate_draft_initialized() != saved.initialized {
                            rate_fail(&ui, &mut state, &actions, "rate-restore", case);
                            return;
                        }
                        state.rate_state = None;
                        ui.window().dispatch_event(WindowEvent::KeyPressed { text: "\u{1b}".into() });
                        ui.window().dispatch_event(WindowEvent::KeyReleased { text: "\u{1b}".into() });
                        state.phase = Phase::CheckAction(case);
                    }
                }
            }
            Phase::Compact(step) => {
                let desk = ui.global::<Desk>();
                let fail_code = |state: &mut Probe, code| compact_fail(&ui, state, &actions, code);
                match step {
                    CompactPhase::Baseline => {
                        if let Err(code) = compact_snapshot(&ui, 720.0, 480.0) {
                            fail_code(&mut state, code);
                            return;
                        }
                        ui.window().set_size(LogicalSize::new(640.0, 320.0));
                        state.phase = Phase::Compact(CompactPhase::Page(0));
                    }
                    CompactPhase::Page(page) => {
                        if desk.get_page() != i32::from(page) || !actions.borrow().is_empty()
                            || ui.get_navigation_panel_open() || ui.get_language_panel_open()
                            || ui.get_status_panel_open()
                        {
                            fail_code(&mut state, "compact-page-state");
                            return;
                        }
                        let hash = match compact_snapshot(&ui, 640.0, 320.0) {
                            Ok(hash) => hash,
                            Err(code) => { fail_code(&mut state, code); return; }
                        };
                        if state.compact_hashes.contains(&hash) {
                            fail_code(&mut state, "compact-page-unchanged");
                            return;
                        }
                        state.compact_hashes.push(hash);
                        if page < 7 {
                            desk.set_page(i32::from(page + 1));
                            state.phase = Phase::Compact(CompactPhase::Page(page + 1));
                        } else {
                            desk.set_page(0);
                            state.phase = Phase::Compact(CompactPhase::SeekNavigation(0, 0, true));
                        }
                    }
                    CompactPhase::SeekNavigation(page, count, close_first) => {
                        if !actions.borrow().is_empty() || ui.get_navigation_panel_open()
                            || ui.get_language_panel_open() || ui.get_status_panel_open()
                            || desk.get_running() || desk.get_paused()
                        {
                            fail_code(&mut state, "compact-navigation-context");
                        } else if ui.get_navigation_trigger_focused() {
                            dispatch_probe_key(&ui, "\n");
                            state.phase = Phase::Compact(CompactPhase::NavigationOpen(page, close_first));
                        } else if count >= 48 {
                            fail_code(&mut state, "compact-navigation-focus");
                        } else {
                            dispatch_probe_key(&ui, "\t");
                            state.phase = Phase::Compact(CompactPhase::SeekNavigation(page, count + 1, close_first));
                        }
                    }
                    CompactPhase::NavigationOpen(page, close_first) => {
                        if !actions.borrow().is_empty() || !ui.get_navigation_panel_open()
                            || !ui.get_navigation_focus_ready() || ui.get_language_panel_open()
                            || ui.get_status_panel_open()
                        {
                            fail_code(&mut state, "compact-navigation-open");
                        } else if close_first {
                            dispatch_probe_key(&ui, "\u{1b}");
                            state.phase = Phase::Compact(CompactPhase::NavigationClosed);
                        } else {
                            // The confirmed Slint grid contains pages in row-major order.
                            state.phase = Phase::Compact(CompactPhase::NavigationTabs(page, page + 1));
                        }
                    }
                    CompactPhase::NavigationClosed => {
                        if !actions.borrow().is_empty() || ui.get_navigation_panel_open()
                            || !ui.get_shell_focus_ready()
                        {
                            fail_code(&mut state, "compact-navigation-escape");
                        } else {
                            state.phase = Phase::Compact(CompactPhase::SeekNavigation(0, 0, false));
                        }
                    }
                    CompactPhase::NavigationTabs(page, remaining) => {
                        if !actions.borrow().is_empty() || !ui.get_navigation_panel_open()
                            || ui.get_language_panel_open() || ui.get_status_panel_open()
                        {
                            fail_code(&mut state, "compact-navigation-tab");
                        } else if remaining > 0 {
                            dispatch_probe_key(&ui, "\t");
                            state.phase = Phase::Compact(CompactPhase::NavigationTabs(page, remaining - 1));
                        } else {
                            dispatch_probe_key(&ui, "\n");
                            state.phase = Phase::Compact(CompactPhase::NavigationChosen(page));
                        }
                    }
                    CompactPhase::NavigationChosen(page) => {
                        let matches_page = {
                            let events = actions.borrow();
                            events.len() == 1 && events[0].0 == "page"
                                && events[0].1 == page.to_string()
                        };
                        if !matches_page || ui.get_navigation_panel_open() || !ui.get_shell_focus_ready() {
                            fail_code(&mut state, "compact-navigation-page");
                            return;
                        }
                        actions.borrow_mut().clear();
                        desk.set_page(i32::from(page));
                        state.phase = Phase::Compact(if page < 7 {
                            CompactPhase::SeekNavigation(page + 1, 0, false)
                        } else { CompactPhase::SeekStop(0) });
                    }
                    CompactPhase::SeekStop(count) | CompactPhase::SeekLanguage(count)
                    | CompactPhase::RestoredFocus(count) => {
                        if !actions.borrow().is_empty() || ui.get_navigation_panel_open()
                            || ui.get_language_panel_open() || ui.get_status_panel_open()
                            || desk.get_running() || desk.get_paused()
                        {
                            fail_code(&mut state, "compact-focus-context");
                        } else if ui.get_language_trigger_focused() {
                            if matches!(step, CompactPhase::SeekStop(_)) {
                                // Stop follows Language in the confirmed header order.
                                desk.set_running(true);
                                dispatch_probe_key(&ui, "\t");
                                state.phase = Phase::Compact(CompactPhase::StopFocus);
                            } else {
                                dispatch_probe_key(&ui, "\n");
                                state.phase = Phase::Compact(if matches!(step, CompactPhase::SeekLanguage(_)) {
                                    CompactPhase::LanguageOpen
                                } else { CompactPhase::RestoredOpen });
                            }
                        } else if count >= 48 {
                            fail_code(&mut state, "compact-focus-unreachable");
                        } else {
                            dispatch_probe_key(&ui, "\t");
                            state.phase = Phase::Compact(match step {
                                CompactPhase::SeekStop(_) => CompactPhase::SeekStop(count + 1),
                                CompactPhase::SeekLanguage(_) => CompactPhase::SeekLanguage(count + 1),
                                _ => CompactPhase::RestoredFocus(count + 1),
                            });
                        }
                    }
                    CompactPhase::StopFocus => {
                        if !actions.borrow().is_empty() || ui.get_navigation_panel_open()
                            || ui.get_language_panel_open() || ui.get_status_panel_open() || !desk.get_running()
                        {
                            fail_code(&mut state, "compact-stop-focus");
                        } else {
                            dispatch_probe_key(&ui, "\n");
                            state.phase = Phase::Compact(CompactPhase::StopClicked);
                        }
                    }
                    CompactPhase::StopClicked | CompactPhase::Stopped => {
                        let stopped = {
                            let events = actions.borrow();
                            events.len() == 1 && events[0].0 == "stop" && events[0].1.is_empty()
                                && !desk.get_running() && desk.get_paused()
                        };
                        if !stopped {
                            fail_code(&mut state, "compact-stop");
                            return;
                        }
                        actions.borrow_mut().clear();
                        desk.set_paused(false);
                        if matches!(step, CompactPhase::StopClicked) {
                            state.phase = Phase::Compact(CompactPhase::SeekLanguage(0));
                        } else {
                            ui.window().set_size(LogicalSize::new(1200.0, 320.0));
                            state.phase = Phase::Compact(CompactPhase::Wide);
                        }
                    }
                    CompactPhase::LanguageOpen | CompactPhase::RestoredOpen => {
                        if !actions.borrow().is_empty() || !ui.get_language_panel_open()
                            || ui.get_status_panel_open() || ui.get_navigation_panel_open()
                        {
                            fail_code(&mut state, "compact-language-open");
                        } else {
                            dispatch_probe_key(&ui, "\u{1b}");
                            state.phase = Phase::Compact(if matches!(step, CompactPhase::LanguageOpen) {
                                CompactPhase::LanguageClosed
                            } else { CompactPhase::RestoredClosed });
                        }
                    }
                    CompactPhase::LanguageClosed | CompactPhase::RestoredClosed => {
                        if !actions.borrow().is_empty() || ui.get_language_panel_open()
                            || ui.get_status_panel_open() || ui.get_navigation_panel_open()
                            || !ui.get_shell_focus_ready()
                        {
                            fail_code(&mut state, "compact-language-focus");
                        } else if matches!(step, CompactPhase::LanguageClosed) {
                            desk.set_running(true);
                            dispatch_probe_key(&ui, "\u{1b}");
                            state.phase = Phase::Compact(CompactPhase::Stopped);
                        } else {
                            state.compact_hashes.clear();
                            state.phase = Phase::Configure;
                        }
                    }
                    CompactPhase::Wide => {
                        if let Err(code) = compact_snapshot(&ui, 1200.0, 320.0) {
                            fail_code(&mut state, code);
                        } else {
                            state.phase = Phase::Compact(CompactPhase::WideSeek(0));
                        }
                    }
                    CompactPhase::WideSeek(count) => {
                        if !actions.borrow().is_empty() || ui.get_navigation_panel_open()
                            || ui.get_language_panel_open() || ui.get_status_panel_open()
                        {
                            fail_code(&mut state, "compact-wide-context");
                        } else if ui.get_navigation_trigger_focused() {
                            dispatch_probe_key(&ui, "\n");
                            state.phase = Phase::Compact(CompactPhase::WideOpen);
                        } else if count >= 48 {
                            fail_code(&mut state, "compact-wide-focus");
                        } else {
                            dispatch_probe_key(&ui, "\t");
                            state.phase = Phase::Compact(CompactPhase::WideSeek(count + 1));
                        }
                    }
                    CompactPhase::WideOpen => {
                        if !actions.borrow().is_empty() || !ui.get_navigation_panel_open()
                            || !ui.get_navigation_focus_ready() || ui.get_language_panel_open()
                            || ui.get_status_panel_open()
                        {
                            fail_code(&mut state, "compact-wide-navigation");
                        } else {
                            dispatch_probe_key(&ui, "\u{1b}");
                            state.phase = Phase::Compact(CompactPhase::WideClosed);
                        }
                    }
                    CompactPhase::WideClosed => {
                        if !actions.borrow().is_empty() || ui.get_navigation_panel_open()
                            || !ui.get_shell_focus_ready()
                        {
                            fail_code(&mut state, "compact-wide-escape");
                        } else {
                            ui.window().set_size(LogicalSize::new(720.0, 480.0));
                            state.phase = Phase::Compact(CompactPhase::Restored);
                        }
                    }
                    CompactPhase::Restored => {
                        if let Err(code) = compact_snapshot(&ui, 720.0, 480.0) {
                            fail_code(&mut state, code);
                        } else {
                            state.phase = Phase::Compact(CompactPhase::RestoredFocus(0));
                        }
                    }
                }
            }

            Phase::CheckAction(case) => {
                let expected = case.escape_action();
                let failure = {
                    let events = actions.borrow();
                    if events.is_empty() { Some(EscapeFailure::Missing) }
                    else if events.len() != 1 { Some(EscapeFailure::Duplicate) }
                    else if events[0].0 != expected.0 { Some(EscapeFailure::Action) }
                    else if events[0].1 != expected.1 { Some(EscapeFailure::Value) }
                    else {
                        let desk = ui.global::<Desk>();
                        if case.view == 9 && (desk.get_confirming() || !desk.get_dirty()) {
                            Some(EscapeFailure::Confirmation)
                        } else if case.view == 8 && desk.get_consented() {
                            Some(EscapeFailure::Consent)
                        } else if case.view < 8 && desk.get_running() {
                            Some(EscapeFailure::Running)
                        } else { None }
                    }
                };
                if let Some(reason) = failure {
                    // Configure resets all synthetic state before the next case.
                    state.escape_failures.push((reason, case));
                } else {
                    state.count += 1;
                }
            }
        }
    });
    let loop_result = slint::run_event_loop();
    timer.stop();
    let (result, escape_failures, terminal) = {
        let mut state = probe.borrow_mut();
        (state.result.take(), std::mem::take(&mut state.escape_failures), state.terminal.take())
    };
    if loop_result.is_err() {
        println!(r#"{{"probe":"layout","status":"failed","code":"event-loop"}}"#);
        std::process::exit(1);
    }
    match result {
        Some(Ok(count)) => println!(
            r#"{{"probe":"layout","status":"passed","scale":{},"cases":{}}}"#, scale, count
        ),
        Some(Err((code, case))) => {
            if escape_failures.is_empty() {
                println!(
                    r#"{{"probe":"layout","status":"failed","code":"{}","scale":{},"layout":"{}","language":"{}","view":"{}"}}"#,
                    code, scale, if case.wide { "standard" } else { "narrow" },
                    LANGUAGES[case.language], VIEWS[case.view]
                );
            } else {
                // The first failure stays at the top level; later records contain fixed fields only.
                let mut additional = escape_failures.iter().skip(1)
                    .map(|&(reason, item)| failure_record(reason.code(), item, scale))
                    .collect::<Vec<_>>();
                if let Some((fatal_code, fatal_case)) = terminal {
                    additional.push(failure_record(fatal_code, fatal_case, scale));
                }
                let mut report = failure_record(code, case, scale);
                report["probe"] = serde_json::json!("layout");
                report["status"] = serde_json::json!("failed");
                report["additional"] = serde_json::json!(additional);
                println!("{report}");
            }
            std::process::exit(1);
        }
        None => {
            println!(r#"{{"probe":"layout","status":"failed","code":"incomplete"}}"#);
            std::process::exit(1);
        }
    }
}
