//! Hosted synthetic Studio layout and keyboard probe. Never included in product bundles.
//! OpenAI-Codex_StudioLayoutQA
//! OpenAI-Codex_studio_probe_u
//! OpenAI-Codex_restore_entry_probe_y

use slint::platform::WindowEvent;
use slint::{ComponentHandle, LogicalSize, Timer, TimerMode};
use std::cell::RefCell;
use std::collections::{HashMap, VecDeque};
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
    studio.set_k_fields(slint::ModelRc::new(slint::VecModel::from(if case.view == 1 {
        vec![KnowledgeField {
            id: "game-name".into(), label: "遊戲名称 · Synthetic".into(),
            kind: "text".into(), value: "合成遊戲".into(), mandatory: true, readonly: false,
            type_label: "".into(), help: "".into(), error: "".into(),
            choices: slint::ModelRc::default(),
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
    studio.set_v_annotation_time(if case.view == 11 { "1200" } else { "" }.into());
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

#[derive(Clone, Copy)]
enum Phase {
    Configure, Prepare(Case), PrimeArea(Case), WaitArea(Case), Inspect(Case), CheckCancel(Case), CheckConfirm(Case),
    CheckConfirmed(Case), FormInspect(Case),
    TabToEntry(Case, u8), CheckMigrationOpen(Case, u64),
    TabToMigrationPreview(Case, u8), CheckEntryTarget(Case), CheckRestoreFocus(Case), CheckRestoreTarget(Case),
    SeekLanguage(Case, u8), TabToReview(Case, u8), CheckReview(Case, u64),
    TabToAnnotation(Case, u8), CheckAnnotation(Case),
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

struct Probe {
    cases: VecDeque<Case>,
    phase: Phase,
    english: HashMap<(bool, usize), u64>,
    previous: HashMap<(bool, usize), u64>,
    count: usize,
    result: Option<Result<usize, (&'static str, Case)>>,
    started: Instant,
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
    let ui = match DeskWindow::new() {
        Ok(ui) => ui,
        Err(_) => {
            println!(r#"{{"probe":"studio-layout","status":"failed","code":"window-create"}}"#);
            std::process::exit(1);
        }
    };
    // Capture operation names only. Never print callback values or synthetic paths.
    let actions = Rc::new(RefCell::new(Vec::<String>::new()));
    let received = actions.clone();
    ui.global::<Desk>().on_action(move |op, _| received.borrow_mut().push(op.to_string()));
    if ui.show().is_err() {
        println!(r#"{{"probe":"studio-layout","status":"failed","code":"window-show"}}"#);
        std::process::exit(1);
    }
    let state = Rc::new(RefCell::new(Probe {
        cases: cases(), phase: Phase::Configure, english: HashMap::new(),
        previous: HashMap::new(), count: 0, result: None, started: Instant::now(),
    }));
    // Recreate only views with private expansion state, so each case starts closed.
    let active = Rc::new(RefCell::new(ui));
    let shared = state.clone();
    let timer = Timer::default();
    timer.start(TimerMode::Repeated, Duration::from_millis(200), move || {
        let Some(ui) = active.borrow().as_weak().upgrade() else { return };
        let mut s = shared.borrow_mut();
        let phase = s.phase;
        let case = match phase {
            Phase::Configure => {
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
                } else {
                    s.result = Some(Ok(s.count));
                    let _ = slint::quit_event_loop();
                }
                return;
            }
            Phase::Prepare(c) | Phase::PrimeArea(c) | Phase::WaitArea(c) | Phase::Inspect(c)
            | Phase::CheckCancel(c) | Phase::CheckConfirm(c)
            | Phase::CheckConfirmed(c) | Phase::FormInspect(c)
            | Phase::TabToEntry(c, _) | Phase::CheckMigrationOpen(c, _)
            | Phase::TabToMigrationPreview(c, _) | Phase::CheckEntryTarget(c)
            | Phase::CheckRestoreFocus(c) | Phase::CheckRestoreTarget(c)
            | Phase::SeekLanguage(c, _) | Phase::TabToReview(c, _) | Phase::CheckReview(c, _)
            | Phase::TabToAnnotation(c, _) | Phase::CheckAnnotation(c)
            | Phase::TabToTarget(c, _) | Phase::CheckTarget(c) | Phase::CheckAreaCancel(c) => c,
        };
        let failure = if s.started.elapsed() > Duration::from_secs(600) {
            Some("timeout")
        } else {
            match phase {
                Phase::Prepare(_) => {
                    if matches!(case.view, 0 | 5 | 8 | 9 | 10 | 11) {
                        match DeskWindow::new() {
                            Err(_) => Some("window-create"),
                            Ok(next) => {
                                let received = actions.clone();
                                next.global::<Desk>().on_action(move |op, _| received.borrow_mut().push(op.to_string()));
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
                Phase::Inspect(_) => if !actions.borrow().is_empty() { Some("unexpected-config-action") }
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
                    // The cold game panel exposes New game directly. Files exposes the migration form.
                    if !actions.borrow().is_empty() || ui.get_language_panel_open() || ui.get_status_panel_open() {
                        Some("unexpected-key-action")
                    } else if n == 13 {
                        if case.view == 0 {
                            key(&ui, "\n");
                            s.phase = Phase::CheckEntryTarget(case);
                            None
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
                    } else {
                        key(&ui, "\t");
                        s.phase = Phase::TabToEntry(case, n + 1);
                        None
                    }
                }
                Phase::CheckMigrationOpen(_, before) => {
                    if !actions.borrow().is_empty() || ui.get_language_panel_open() || ui.get_status_panel_open() {
                        Some("unexpected-entry-action")
                    } else {
                        match inspect(&ui, case, scale) {
                            Err(code) => Some(code),
                            Ok(hash) if hash == before => Some("migration-not-open"),
                            Ok(_) => {
                                key(&ui, "\t");
                                s.phase = Phase::TabToMigrationPreview(case, 1);
                                None
                            }
                        }
                    }
                }
                Phase::TabToMigrationPreview(_, n) => {
                    if !actions.borrow().is_empty() { Some("unexpected-key-action") }
                    else if n == 4 {
                        key(&ui, "\n");
                        s.phase = Phase::CheckEntryTarget(case);
                        None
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
                    if !actions.borrow().is_empty() { Some("unexpected-key-action") }
                    else if n == 14 {
                        match inspect(&ui, case, scale) {
                            Err(code) => Some(code),
                            Ok(hash) => {
                                key(&ui, "\n");
                                s.phase = Phase::CheckReview(case, hash);
                                None
                            }
                        }
                    } else {
                        key(&ui, "\t");
                        s.phase = Phase::TabToReview(case, n + 1);
                        None
                    }
                }
                Phase::CheckReview(_, before) => {
                    if !actions.borrow().is_empty() { Some("unexpected-review-action") }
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
                    if !actions.borrow().is_empty() { Some("unexpected-key-action") }
                    else if n == 7 {
                        key(&ui, "\n");
                        s.phase = Phase::CheckAnnotation(case);
                        None
                    } else {
                        key(&ui, "\t");
                        s.phase = Phase::TabToAnnotation(case, n + 1);
                        None
                    }
                }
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
                    if events.len() != 1 || events[0] != "video-save-annotation" {
                        Some("annotation-focus")
                    } else {
                        s.count += 1;
                        s.phase = Phase::Configure;
                        None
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
        if let Some(code) = failure {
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
