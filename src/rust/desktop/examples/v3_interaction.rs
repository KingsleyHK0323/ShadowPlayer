//! Synthetic native interaction checks. No product controllers or filesystem access.
//! OpenAI-Codex_main_rules
//! OpenAI-Codex_main_catalog

use slint::{ComponentHandle, LogicalSize, Timer, TimerMode};
use slint::platform::WindowEvent;
use std::cell::{Cell, RefCell};
use std::collections::VecDeque;
use std::io::Write;
use std::rc::Rc;
use std::time::{Duration, Instant};

slint::include_modules!();

#[derive(Clone, Copy)]
struct Case { width: u32, height: u32, scale: i32, light: bool }

#[derive(Clone, Copy)]
enum Step {
    Setup(Case), Stop, ConfirmStop, Menu, OpenSearch, ChooseSearch(usize),
    Settings, Category, Show(i32), Snapshot(i32),
}

// Keep the 20 logical steps per case stable. Each frame yields to the UI event
// loop before a newly mounted or refocused control receives the next input.
#[derive(Clone, Copy)]
enum Frame {
    Setup(Case), ShowConfirmation, FocusStop(bool), Stop, FocusUnlock, Unlock, VerifyUnlock,
    FocusMenu, OpenMenu, EscapeMenu, ReopenFocus, FocusHome, ChooseHome, VerifyHome,
    FocusSearch, OpenSearch, VerifySearch, TypeQuery(usize), FocusResult, ChooseResult, VerifyResult(usize),
    CategoryAnchor, FocusCategory, ChooseCategory, Show(i32), Snapshot(i32),
}

impl Step {
    fn frames(self) -> VecDeque<Frame> {
        use Frame::*;
        match self {
            Self::Setup(case) => [Setup(case)].into(),
            Self::Stop => [FocusStop(false), Stop, FocusUnlock, Unlock, VerifyUnlock].into(),
            Self::ConfirmStop => [ShowConfirmation, FocusStop(true), Stop, FocusUnlock, Unlock, VerifyUnlock].into(),
            Self::Menu => [FocusMenu, OpenMenu, EscapeMenu, ReopenFocus, OpenMenu, FocusHome, ChooseHome, VerifyHome].into(),
            Self::OpenSearch => [FocusSearch, OpenSearch, VerifySearch].into(),
            Self::ChooseSearch(i) => [TypeQuery(i), FocusResult, ChooseResult, VerifyResult(i)].into(),
            Self::Settings => [Show(6)].into(),
            Self::Category => [CategoryAnchor, FocusCategory, ChooseCategory].into(),
            Self::Show(page) => [Show(page)].into(),
            Self::Snapshot(page) => [Snapshot(page)].into(),
        }
    }
}

const STEP_COUNT: usize = 240;
const SEARCH: [&str; 3] = ["game library", "learning evaluation", "data centre"];
const PAGES: [i32; 3] = [8, 9, 10];

fn fail(code: &'static str, step: usize) -> ! {
    // Unix preserves only the low byte of the exit code. Reserve 241+ for startup
    // and contract failures, leaving each in-progress step distinguishable.
    let exit = match (code, step) {
        (_, 1..=STEP_COUNT) => step as i32,
        ("window-create", _) => 241,
        ("window-show", _) => 242,
        ("step-contract", _) => 243,
        _ => 244,
    };
    let mut output = std::io::stdout().lock();
    let _ = writeln!(output, "v3-interaction: {code}-step-{step}");
    let _ = output.flush();
    std::process::exit(exit);
}

fn key(ui: &DeskWindow, text: &str) {
    ui.window().dispatch_event(WindowEvent::KeyPressed { text: text.into() });
    ui.window().dispatch_event(WindowEvent::KeyReleased { text: text.into() });
}

fn seek(ui: &DeskWindow, focused: impl Fn() -> bool) -> bool {
    for _ in 0..160 {
        if focused() { return true; }
        key(ui, "\t");
    }
    focused()
}

fn snapshot(ui: &DeskWindow) -> Result<u64, &'static str> {
    let image = ui.window().take_snapshot().map_err(|_| "snapshot-unavailable")?;
    let (w, h) = (image.width() as usize, image.height() as usize);
    if w < 100 || h < 100 || w.checked_mul(h) != Some(image.as_slice().len()) {
        return Err("snapshot-empty");
    }
    // Check the interior below the toolbar, excluding the window border.
    let mut colors = [false; 4096];
    let mut hash = 14695981039346656037u64;
    for y in (90..h.saturating_sub(45)).step_by(3) {
        for x in (12..w.saturating_sub(12)).step_by(3) {
            let p = image.as_slice()[y * w + x];
            colors[((p.r as usize >> 4) << 8) | ((p.g as usize >> 4) << 4) | (p.b as usize >> 4)] = true;
            for byte in [p.r, p.g, p.b] { hash = (hash ^ u64::from(byte)).wrapping_mul(1099511628211); }
        }
    }
    if colors.iter().filter(|v| **v).count() < 4 { return Err("snapshot-content"); }
    Ok(hash)
}

fn main() {
    let ui = match DeskWindow::new() {
        Ok(ui) => ui,
        Err(_) => fail("window-create", 0),
    };
    ui.set_windows_typography(cfg!(target_os = "windows"));
    let actions = Rc::new(RefCell::new(Vec::<(String, String)>::new()));
    let received = actions.clone();
    let weak = ui.as_weak();
    ui.global::<Desk>().on_action(move |op, value| {
        let op = op.to_string();
        let value = value.to_string();
        if let Some(ui) = weak.upgrade() {
            let desk = ui.global::<Desk>();
            match op.as_str() {
                "emergency" => { desk.set_emergency(true); desk.set_confirming(false); }
                "unlock-emergency" => desk.set_emergency(false),
                "page" => if let Ok(page) = value.parse::<i32>() {
                    if page != desk.get_page() { desk.set_page(page); }
                },
                _ => {}
            }
        }
        received.borrow_mut().push((op, value));
    });
    let mut steps = VecDeque::new();
    for (width, height) in [(1200, 760), (624, 320), (850, 480)] {
        for scale in [100, 200] {
            for light in [false, true] {
                steps.extend([Step::Setup(Case { width, height, scale, light }), Step::Stop,
                    Step::ConfirmStop, Step::Menu]);
                for i in 0..3 { steps.extend([Step::OpenSearch, Step::ChooseSearch(i)]); }
                steps.extend([Step::Settings, Step::Category]);
                for page in [6, 8, 9, 10] { steps.extend([Step::Show(page), Step::Snapshot(page)]); }
            }
        }
    }
    if steps.len() != STEP_COUNT { fail("step-contract", 0); }
    let steps = RefCell::new(steps.into_iter().map(Step::frames).collect::<VecDeque<_>>());
    let waiting = Cell::new(0u8);
    let result = Rc::new(RefCell::new(None::<Result<usize, &'static str>>));
    let output = result.clone();
    let progress = Rc::new(Cell::new(0usize));
    let count = progress.clone();
    let size = Cell::new((0u32, 0u32));
    let hashes = RefCell::new(Vec::<(i32, u64)>::new());
    let deadline = Instant::now() + Duration::from_secs(120);
    let timer = Timer::default();
    let weak = ui.as_weak();
    if ui.show().is_err() { fail("window-show", 0); }
    timer.start(TimerMode::Repeated, Duration::from_millis(75), move || {
        let Some(ui) = weak.upgrade() else { return };
        let outcome = (|| -> Result<bool, &'static str> {
            if Instant::now() >= deadline { return Err("deadline"); }
            let frame = steps.borrow().front().and_then(|step| step.front()).copied().ok_or("step-contract")?;
            let desk = ui.global::<Desk>();
            // No key is sent during a mount wait. Never retry an action or clear
            // its callbacks until the entire logical step has been verified.
            let pending = match frame {
                Frame::FocusStop(true) if !ui.get_confirmation_cancel_focused() => Some("confirm-cancel-focus"),
                Frame::VerifySearch if !ui.get_search_input_initialized() => Some("search-mount"),
                _ => None,
            };
            if let Some(code) = pending {
                if waiting.get() >= 20 { return Err(code); }
                waiting.set(waiting.get() + 1);
                return Ok(false);
            }
            waiting.set(0);
            match frame {
                Frame::Setup(case) => {
                    size.set((case.width, case.height));
                    ui.window().set_size(LogicalSize::new(case.width as f32, case.height as f32));
                    desk.set_ui_scale(case.scale);
                    desk.set_light_appearance(case.light);
                    desk.set_lang(0);
                    desk.set_consented(true);
                    desk.set_reset_required(false);
                    desk.set_confirming(false);
                    desk.set_emergency(false);
                    desk.set_sidebar_hidden(true);
                    desk.set_page(0);
                    hashes.borrow_mut().clear();
                }
                Frame::ShowConfirmation => desk.set_confirming(true),
                Frame::FocusStop(confirming) => {
                    if desk.get_confirming() != confirming { return Err("confirm-state"); }
                    let (width, height) = size.get();
                    if ui.get_stop_right() <= 0.0 || ui.get_stop_right() > width as f32
                        || ui.get_stop_bottom() <= 0.0 || ui.get_stop_bottom() > height as f32
                    { return Err("stop-bounds"); }
                    if !seek(&ui, || ui.get_stop_trigger_focused()) { return Err("stop-focus"); }
                }
                Frame::Stop => {
                    if !ui.get_stop_trigger_focused() { return Err("stop-focus"); }
                    key(&ui, "\n");
                }
                Frame::FocusUnlock => {
                    if !matches!(actions.borrow().as_slice(), [(op, value)] if op == "emergency" && value.is_empty())
                        || !desk.get_emergency() || desk.get_confirming() { return Err("stop-action"); }
                    if !seek(&ui, || ui.get_stop_trigger_focused()) { return Err("unlock-focus"); }
                }
                Frame::Unlock => {
                    if !ui.get_stop_trigger_focused() { return Err("unlock-focus"); }
                    key(&ui, "\n");
                }
                Frame::VerifyUnlock => {
                    if !matches!(actions.borrow().as_slice(), [_, (op, value)] if op == "unlock-emergency" && value.is_empty())
                        || desk.get_emergency() { return Err("unlock-action"); }
                }
                Frame::FocusMenu => {
                    if !seek(&ui, || ui.get_navigation_trigger_focused()) { return Err("menu-focus"); }
                }
                Frame::OpenMenu => {
                    if !ui.get_navigation_trigger_focused() { return Err("menu-focus"); }
                    key(&ui, "\n");
                }
                Frame::EscapeMenu => {
                    if !ui.get_navigation_panel_open() || !ui.get_navigation_focus_ready() {
                        return Err("menu-open");
                    }
                    key(&ui, "\u{1b}");
                }
                Frame::ReopenFocus => {
                    if ui.get_navigation_panel_open() { return Err("menu-close"); }
                    if !ui.get_shell_focus_ready() || !actions.borrow().is_empty() {
                        return Err("menu-escape-focus");
                    }
                    if desk.get_page() != 0 || !seek(&ui, || ui.get_navigation_trigger_focused()) {
                        return Err("menu-reopen-focus");
                    }
                }
                Frame::FocusHome => {
                    if !ui.get_navigation_panel_open() || !ui.get_navigation_focus_ready() {
                        return Err("menu-reopen");
                    }
                    key(&ui, "\t");
                }
                Frame::ChooseHome => {
                    // Re-select Home without a page change from the host.
                    if !ui.get_navigation_panel_open() { return Err("menu-item-focus"); }
                    key(&ui, "\n");
                }
                Frame::VerifyHome => {
                    if !matches!(actions.borrow().as_slice(), [(op, value)] if op == "page" && value == "0")
                        || desk.get_page() != 0 { return Err("menu-same-action"); }
                    if ui.get_navigation_panel_open() { return Err("menu-same-close"); }
                    if !ui.get_shell_focus_ready() { return Err("menu-same-focus"); }
                }
                Frame::FocusSearch => {
                    if !seek(&ui, || ui.get_search_trigger_focused()) { return Err("search-focus"); }
                }
                Frame::OpenSearch => {
                    if !ui.get_search_trigger_focused() { return Err("search-focus"); }
                    key(&ui, "\n");
                }
                Frame::VerifySearch => {
                    if !ui.get_search_panel_open() { return Err("search-open"); }
                }
                Frame::TypeQuery(i) => {
                    for ch in SEARCH[i].chars() { key(&ui, &ch.to_string()); }
                }
                Frame::FocusResult => {
                    key(&ui, "\t");
                    key(&ui, "\t");
                }
                Frame::ChooseResult => {
                    if !ui.get_search_panel_open() { return Err("search-result-focus"); }
                    key(&ui, "\n");
                }
                Frame::VerifyResult(i) => {
                    if desk.get_page() != PAGES[i] || ui.get_search_panel_open()
                        || !matches!(actions.borrow().as_slice(), [(op, value)]
                            if op == "page" && value == &PAGES[i].to_string())
                    { return Err("search-destination"); }
                }
                Frame::CategoryAnchor => {
                    if !seek(&ui, || ui.get_stop_trigger_focused()) { return Err("category-anchor"); }
                }
                Frame::FocusCategory => {
                    // Traverse the category search and filters without activating them.
                    if !ui.get_stop_trigger_focused() { return Err("category-anchor"); }
                    let (width, _) = size.get();
                    let tabs = if width >= 880 { 4 } else { 7 };
                    for _ in 0..tabs { key(&ui, "\t"); }
                }
                Frame::ChooseCategory => {
                    key(&ui, "\n");
                    if !matches!(actions.borrow().as_slice(), [(op, value)] if op == "prefs-category" && value == "0") {
                        return Err("settings-category");
                    }
                }
                Frame::Show(page) => desk.set_page(page),
                Frame::Snapshot(page) => {
                    if desk.get_page() != page { return Err("page-state"); }
                    let hash = snapshot(&ui)?;
                    if hashes.borrow().iter().any(|(_, previous)| *previous == hash) { return Err("page-content-identical"); }
                    hashes.borrow_mut().push((page, hash));
                }
            }
            if Instant::now() >= deadline { return Err("deadline"); }
            let mut queue = steps.borrow_mut();
            let step = queue.front_mut().ok_or("step-contract")?;
            let _ = step.pop_front();
            if step.is_empty() {
                let _ = queue.pop_front();
                count.set(count.get() + 1);
                actions.borrow_mut().clear();
            }
            Ok(queue.is_empty())
        })();
        match outcome {
            Ok(false) => {}
            Ok(true) => { *output.borrow_mut() = Some(Ok(count.get())); let _ = slint::quit_event_loop(); }
            Err(code) => { *output.borrow_mut() = Some(Err(code)); let _ = slint::quit_event_loop(); }
        }
    });
    let loop_ok = slint::run_event_loop().is_ok();
    timer.stop();
    let outcome = result.borrow_mut().take();
    let failed_step = if progress.get() < STEP_COUNT { progress.get() + 1 } else { 0 };
    match (loop_ok, outcome) {
        (true, Some(Ok(STEP_COUNT))) => {
            println!("v3-interaction: passed ({STEP_COUNT} steps)");
            let _ = std::io::stdout().flush();
        }
        (true, Some(Ok(_))) => fail("step-contract", 0),
        (_, Some(Err(code))) => fail(code, failed_step),
        _ => fail("event-loop", failed_step),
    }
}
