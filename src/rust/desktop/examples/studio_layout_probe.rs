//! Hosted synthetic Studio layout and keyboard probe. Never included in product bundles.
//! OpenAI-Codex_StudioLayoutQA

use slint::platform::WindowEvent;
use slint::{ComponentHandle, LogicalSize, Timer, TimerMode};
use std::cell::RefCell;
use std::collections::{HashMap, VecDeque};
use std::rc::Rc;
use std::time::{Duration, Instant};

slint::include_modules!();

const LANGUAGES: [&str; 5] = ["en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"];
const VIEWS: [&str; 8] = [
    "no-game", "game-editor", "knowledge-review", "video-delete-review",
    "video-delete-final", "migration-form", "migration-review", "knowledge-confirm",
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
    desk.set_page(5);
    desk.set_status("".into());
    desk.set_roots(slint::ModelRc::new(slint::VecModel::from(vec!["Synthetic workspace".into()])));
    desk.set_root_index(0);
    desk.set_dirty(false);
    desk.set_record_dirty(false);
    studio.set_tab(if matches!(case.view, 5 | 6) { 0 } else if matches!(case.view, 3 | 4) { 2 } else { 1 });
    studio.set_k_game_id(if matches!(case.view, 2 | 3 | 4 | 7) { GAME } else { "" }.into());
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
    studio.set_v_game_selected(matches!(case.view, 3 | 4));
    studio.set_v_verified(matches!(case.view, 3 | 4));
    studio.set_v_draft_owner(if matches!(case.view, 3 | 4) { GAME } else { "" }.into());
    studio.set_v_review_stage(match case.view { 3 => 1, 4 => 2, _ => 0 });
    studio.set_v_review_kind(if matches!(case.view, 3 | 4) { "delete_source" } else { "" }.into());
    studio.set_v_review_token(if matches!(case.view, 3 | 4) { TOKEN } else { "" }.into());
    studio.set_v_review_path(if matches!(case.view, 3 | 4) { "C:/合成/片段.mp4" } else { "" }.into());
    studio.set_v_review_detail(if matches!(case.view, 3 | 4) { "Synthetic 123 bytes" } else { "" }.into());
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
enum Phase { Configure, Prepare(Case), Inspect(Case), CheckCancel(Case), CheckConfirm(Case), CheckEntry(Case, u8), EntryActivate(Case, u8), FormInspect(Case) }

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
    let weak = ui.as_weak();
    let shared = state.clone();
    let timer = Timer::default();
    timer.start(TimerMode::Repeated, Duration::from_millis(200), move || {
        let Some(ui) = weak.upgrade() else { return };
        let mut s = shared.borrow_mut();
        let phase = s.phase;
        let case = match phase {
            Phase::Configure => {
                if let Some(case) = s.cases.pop_front() {
                    // Let the previous review unmount and clear its pending state first.
                    let studio = ui.global::<Studio>();
                    studio.set_v_review_stage(0);
                    studio.set_v_review_token("".into());
                    studio.set_k_reviewing(false);
                    studio.set_k_review_id("".into());
                    studio.set_m_reviewing(false);
                    actions.borrow_mut().clear();
                    s.phase = Phase::Prepare(case);
                } else {
                    s.result = Some(Ok(s.count));
                    let _ = slint::quit_event_loop();
                }
                return;
            }
            Phase::Prepare(c) | Phase::Inspect(c) | Phase::CheckCancel(c) | Phase::CheckConfirm(c)
            | Phase::CheckEntry(c, _) | Phase::EntryActivate(c, _) | Phase::FormInspect(c) => c,
        };
        let failure = if s.started.elapsed() > Duration::from_secs(600) {
            Some("timeout")
        } else {
            match phase {
                Phase::Prepare(_) => {
                    configure(&ui, case);
                    s.phase = Phase::Inspect(case);
                    None
                }
                Phase::Inspect(_) => match inspect(&ui, case, scale) {
                    Err(code) => Some(code),
                    Ok(hash) => {
                        let slot = (case.wide, case.view);
                        if case.lang == 0 && case.view != 5 { s.english.insert(slot, hash); }
                        if case.view != 5 && case.lang >= 2 && s.english.get(&slot) == Some(&hash) {
                            Some("language-unchanged")
                        } else if case.view != 5 && s.previous.get(&(case.wide, case.lang)) == Some(&hash) {
                            Some("view-unchanged")
                        } else {
                            s.previous.insert((case.wide, case.lang), hash);
                            actions.borrow_mut().clear();
                            if matches!(case.view, 0 | 5) {
                                key(&ui, "\t");
                                s.phase = Phase::CheckEntry(case, 0);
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
                },
                Phase::CheckCancel(_) => {
                    let expected = match case.view {
                        2 => "knowledge-cancel-review", 4 => "video-cancel-review",
                        _ => "studio-migration-cancel",
                    };
                    let events = actions.borrow();
                    if events.len() != 1 || events[0] != expected { Some("cancel-focus") }
                    else { s.count += 1; s.phase = Phase::Configure; None }
                }
                Phase::CheckConfirm(_) => {
                    // A Tab followed by Enter must explicitly reach the first confirmation.
                    if !actions.borrow().is_empty() { Some("unexpected-key-action") }
                    else { key(&ui, "\n"); s.phase = Phase::CheckEntry(case, 255); None }
                }
                Phase::CheckEntry(_, 255) => {
                    let events = actions.borrow();
                    if events.len() != 1 || events[0] != (if case.view == 7 { "knowledge-confirm" } else { "video-confirm-review" }) { Some("confirm-step-one") }
                    else { s.count += 1; s.phase = Phase::Configure; None }
                }
                Phase::CheckEntry(_, n) => {
                    if !actions.borrow().is_empty() { Some("unexpected-key-action") }
                    else { key(&ui, "\n"); s.phase = Phase::EntryActivate(case, n); None }
                }
                Phase::EntryActivate(_, n) => {
                    let events = std::mem::take(&mut *actions.borrow_mut());
                    let target = if case.view == 5 { "studio-migration-preview" } else { "knowledge-new-game" };
                    if events.iter().any(|op| op == target) {
                        if case.view == 5 { s.phase = Phase::FormInspect(case); }
                        else { s.count += 1; s.phase = Phase::Configure; }
                        None
                    } else if n >= 40 { Some("entry-keyboard") }
                    else { key(&ui, "\t"); s.phase = Phase::CheckEntry(case, n + 1); None }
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
