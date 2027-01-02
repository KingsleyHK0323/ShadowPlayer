//! Synthetic native interaction checks. No product controllers or filesystem access.
//! OpenAI-Codex_main_rules

use slint::{ComponentHandle, LogicalSize, Timer, TimerMode};
use slint::platform::WindowEvent;
use std::cell::{Cell, RefCell};
use std::collections::VecDeque;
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

const SEARCH: [&str; 3] = ["game library", "learning evaluation", "data centre"];
const PAGES: [i32; 3] = [8, 9, 10];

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
        Err(_) => { eprintln!("v3-interaction: window-create-step-0"); std::process::exit(1); }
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
                "page" => if let Ok(page) = value.parse::<i32>() { desk.set_page(page); },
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
    let steps = RefCell::new(steps);
    let result = Rc::new(RefCell::new(None::<Result<usize, &'static str>>));
    let output = result.clone();
    let progress = Rc::new(Cell::new(0usize));
    let count = progress.clone();
    let size = Cell::new((0u32, 0u32));
    let hashes = RefCell::new(Vec::<(i32, u64)>::new());
    let deadline = Instant::now() + Duration::from_secs(120);
    let timer = Timer::default();
    let weak = ui.as_weak();
    if ui.show().is_err() { eprintln!("v3-interaction: window-show-step-0"); std::process::exit(1); }
    timer.start(TimerMode::Repeated, Duration::from_millis(120), move || {
        let Some(ui) = weak.upgrade() else { return };
        let outcome = (|| -> Result<bool, &'static str> {
            if Instant::now() >= deadline { return Err("deadline"); }
            let Some(step) = steps.borrow_mut().pop_front() else { return Ok(true) };
            let desk = ui.global::<Desk>();
            actions.borrow_mut().clear();
            match step {
                Step::Setup(case) => {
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
                Step::Stop | Step::ConfirmStop => {
                    let (width, height) = size.get();
                    if ui.get_stop_right() <= 0.0 || ui.get_stop_right() > width as f32
                        || ui.get_stop_bottom() <= 0.0 || ui.get_stop_bottom() > height as f32
                    { return Err("stop-bounds"); }
                    if matches!(step, Step::ConfirmStop) {
                        desk.set_confirming(true);
                    }
                    if !seek(&ui, || ui.get_stop_trigger_focused()) { return Err("stop-focus"); }
                    key(&ui, "\n");
                    if !actions.borrow().iter().any(|(op, value)| op == "emergency" && value.is_empty())
                        || !desk.get_emergency() { return Err("stop-action"); }
                    if !seek(&ui, || ui.get_stop_trigger_focused()) { return Err("unlock-focus"); }
                    key(&ui, "\n");
                    if !actions.borrow().iter().any(|(op, value)| op == "unlock-emergency" && value.is_empty())
                        || desk.get_emergency() { return Err("unlock-action"); }
                }
                Step::Menu => {
                    if !seek(&ui, || ui.get_navigation_trigger_focused()) { return Err("menu-focus"); }
                    key(&ui, "\n");
                    if !ui.get_navigation_panel_open() { return Err("menu-open"); }
                    key(&ui, "\u{1b}");
                    if ui.get_navigation_panel_open() { return Err("menu-close"); }
                }
                Step::OpenSearch => {
                    if !seek(&ui, || ui.get_search_trigger_focused()) { return Err("search-focus"); }
                    key(&ui, "\n");
                    if !ui.get_search_panel_open() { return Err("search-open"); }
                }
                Step::ChooseSearch(i) => {
                    for ch in SEARCH[i].chars() { key(&ui, &ch.to_string()); }
                    key(&ui, "\t");
                    key(&ui, "\t");
                    key(&ui, "\n");
                    if desk.get_page() != PAGES[i] || ui.get_search_panel_open()
                        || !actions.borrow().iter().any(|(op, value)| op == "page" && value == &PAGES[i].to_string())
                    { return Err("search-destination"); }
                }
                Step::Settings => { desk.set_page(6); }
                Step::Category => {
                    // From the toolbar, traverse the category search and filters without activating them.
                    if !seek(&ui, || ui.get_stop_trigger_focused()) { return Err("category-anchor"); }
                    let (width, _) = size.get();
                    let tabs = if width >= 880 { 4 } else { 7 };
                    for _ in 0..tabs { key(&ui, "\t"); }
                    key(&ui, "\n");
                    if !actions.borrow().iter().any(|(op, value)| op == "prefs-category" && value == "0") {
                        return Err("settings-category");
                    }
                }
                Step::Show(page) => { desk.set_page(page); }
                Step::Snapshot(page) => {
                    if desk.get_page() != page { return Err("page-state"); }
                    let hash = snapshot(&ui)?;
                    if hashes.borrow().iter().any(|(_, previous)| *previous == hash) { return Err("page-content-identical"); }
                    hashes.borrow_mut().push((page, hash));
                }
            }
            count.set(count.get() + 1);
            Ok(false)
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
    match (loop_ok, outcome) {
        (true, Some(Ok(steps))) => println!("v3-interaction: passed ({steps} steps)"),
        (_, Some(Err(code))) => { eprintln!("v3-interaction: {code}-step-{}", progress.get() + 1); std::process::exit(1); }
        _ => { eprintln!("v3-interaction: event-loop-step-{}", progress.get() + 1); std::process::exit(1); }
    }
}
