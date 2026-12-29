//! Hosted editor journey through the normal shell and workspace worker.
//! OpenAI-Codex_editor_journey_v
//! OpenAI-Codex_EditorBorrowX
//! OpenAI-Codex_EditorConfirmAO
//! OpenAI-Codex_EditorLocationAP
//!
//! This probe accepts only the fixed synthetic fixture in the isolated home.
//! It never prints paths, document text, or worker replies.

use super::{absent, action, checked_directory, plain_file, Desk, DeskWindow};
use slint::{ComponentHandle, Model, Timer, TimerMode};
use std::cell::RefCell;
use std::fs;
use std::path::{Path, PathBuf};
use std::rc::Rc;
use std::time::{Duration, Instant};

const TARGET: &str = "00-target.jsonl";
const OTHER: &str = "01-untouched.jsonl";
const OTHER_BYTES: &str = "{\"v\":\"保留\"}\n";

// Lines 0..=120 have CRLF, LF, CR in rotation; line 120 ends with CRLF.
// The BOM belongs to the file, and is stripped from the editor document.
fn document(edited: bool) -> String {
    let mut text = String::new();
    for i in 0..=120 {
        let value = match (edited, i) {
            (true, 0) => "已改000".to_owned(),
            (true, 80) => "已改080".to_owned(),
            _ => format!("繁中{i:03}"),
        };
        text.push_str(&format!("{{\"i\":{i},\"v\":\"{value}\"}}"));
        text.push_str(match i % 3 { 0 => "\r\n", 1 => "\n", _ => "\r" });
    }
    text
}

fn file_bytes(edited: bool) -> Vec<u8> {
    let mut bytes = vec![0xef, 0xbb, 0xbf];
    bytes.extend_from_slice(document(edited).as_bytes());
    bytes
}

// Check length before reading. All paths are fixed children of the checked root.
fn matches_file(path: &Path, expected: &[u8]) -> bool {
    checked_directory(match path.parent() { Some(parent) => parent, None => return false })
        && plain_file(path) == Ok(true)
        && fs::metadata(path).is_ok_and(|m| m.len() == expected.len() as u64)
        && fs::read(path).is_ok_and(|bytes| bytes == expected)
}

fn files_match(root: &Path, edited: bool) -> bool {
    matches_file(&root.join(TARGET), &file_bytes(edited))
        && matches_file(&root.join(OTHER), OTHER_BYTES.as_bytes())
}

fn backup_matches(root: &Path) -> bool {
    let directory = root.join(".shadowplayer-backups");
    if !checked_directory(&directory) { return false; }
    let Ok(entries) = fs::read_dir(&directory) else { return false };
    let mut count = 0;
    for entry in entries {
        let Ok(entry) = entry else { return false };
        let name = entry.file_name();
        let Some(name) = name.to_str() else { return false };
        let Some(prefix) = name.strip_suffix("-00-target.jsonl.bak") else { return false };
        // The service names backups with a nanosecond timestamp and UUID hex.
        let Some((time, uuid)) = prefix.split_once('-') else { return false };
        if time.is_empty() || !time.bytes().all(|b| b.is_ascii_digit())
            || uuid.len() != 32 || !uuid.bytes().all(|b| b.is_ascii_hexdigit())
            || !matches_file(&entry.path(), &file_bytes(false))
        { return false; }
        count += 1;
        if count > 1 { return false; }
    }
    count == 1
}

fn hosted() -> bool {
    std::env::var_os("GITHUB_ACTIONS").as_deref() == Some(std::ffi::OsStr::new("true"))
        && std::env::var_os("RUNNER_ENVIRONMENT").as_deref()
            == Some(std::ffi::OsStr::new("github-hosted"))
        && std::env::var_os("RUNNER_OS").as_deref()
            == Some(std::ffi::OsStr::new(if cfg!(windows) { "Windows" } else { "Linux" }))
}

fn file_index(ui: &DeskWindow, name: &str) -> Option<usize> {
    let files = ui.global::<Desk>().get_files();
    if files.row_count() > 2 { return None; }
    let mut found = None;
    for i in 0..files.row_count() {
        if files.row_data(i)?.as_str() == name {
            if found.is_some() { return None; }
            found = Some(i);
        }
    }
    found
}

// TextInput may return LF on either platform. The production page callback
// maps this single contiguous change back to the original line endings.
fn edit_page(ui: &DeskWindow, from: &str, to: &str) -> Result<String, &'static str> {
    let desk = ui.global::<Desk>();
    let id = desk.get_editor_page_id().to_string();
    let original = desk.get_editor_page_text().to_string();
    if id.is_empty() || original.matches(from).count() != 1 { return Err("editor_state"); }
    let edited = original.replace("\r\n", "\n").replace('\r', "\n").replacen(from, to, 1);
    // Match the Slint edited callback and its current page token.
    desk.set_editor_page_text(edited.as_str().into());
    action(ui, "edit-page", &format!("{id}:{edited}"));
    Ok(id)
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Stage {
    Profile, Consent, Page, Root, Open, FirstEdit, Next, Stale, SecondEdit,
    SavePrompt, Cancel, SaveAgain, Saving, TempEdit, DiscardPrompt, Discarded,
    ReloadPrompt, Reloaded, Other, Reopened, Done,
}

impl Stage {
    fn code(self) -> &'static str {
        match self {
            Self::Profile | Self::Consent | Self::Page | Self::Root => "editor_environment",
            Self::Open | Self::FirstEdit | Self::SecondEdit | Self::TempEdit => "editor_state",
            Self::Next | Self::Stale => "editor_navigation",
            Self::SavePrompt | Self::Cancel | Self::SaveAgain => "editor_cancel",
            Self::Saving => "editor_save",
            Self::DiscardPrompt | Self::Discarded | Self::ReloadPrompt | Self::Reloaded
                | Self::Other | Self::Reopened | Self::Done => "editor_reload",
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum PromptKind { Save, Discard, Reload }

// OpenAI-Codex_EditorConfirmAO: Match the actual English workspace prompt.
fn prompt_text_matches(kind: PromptKind, title: &str, detail: &str, button: &str, root: &str) -> bool {
    let (expected_title, expected_detail) = match kind {
        PromptKind::Save => ("Confirm overwrite",
            "The selected document will be written. A recovery copy is retained by the workspace service. The editor also contains unsaved changes."),
        PromptKind::Discard => ("Discard unsaved changes?",
            "The current editor draft will be discarded if this action succeeds."),
        PromptKind::Reload => ("Reload the selected file?",
            "Read the selected file again. No changes will be written."),
    };
    title == expected_title && detail == format!("{expected_detail}\n{root}\n{TARGET}") && button == "Confirm"
}

fn current_prompt(ui: &DeskWindow, kind: PromptKind, page_id: &str, root: &Path) -> bool {
    let desk = ui.global::<Desk>();
    let workspace_path = desk.get_workspace_path();
    // Match the displayed location to the synthetic workspace and selected file.
    desk.get_confirming() && desk.get_page() == 5 && desk.get_lang() == 0
        && Path::new(workspace_path.as_str()) == root
        && desk.get_file_name().as_str() == TARGET && file_index(ui, TARGET).is_some()
        && !page_id.is_empty() && desk.get_editor_page_id().as_str() == page_id
        && desk.get_dirty() == (kind != PromptKind::Reload)
        && prompt_text_matches(kind, desk.get_prompt().as_str(),
            desk.get_prompt_detail().as_str(), desk.get_confirm_label().as_str(), workspace_path.as_str())
}


struct Probe {
    root: PathBuf,
    stage: Stage,
    started: Instant,
    entered: Instant,
    old_id: String,
    current_id: String,
    page_text: String,
    failure: Option<&'static str>,
    completed: bool,
}

impl Probe {
    fn go(&mut self, stage: Stage) {
        self.stage = stage;
        self.entered = Instant::now();
    }

    fn fail(&mut self, code: &'static str) {
        self.failure = Some(code);
        self.go(Stage::Done);
        let _ = slint::quit_event_loop();
    }

    fn edit(&mut self, ui: &DeskWindow, from: &str, to: &str, next: Stage) {
        match edit_page(ui, from, to) {
            Ok(id) => { self.old_id = id; self.go(next); }
            Err(code) => self.fail(code),
        }
    }

    fn step(&mut self, ui: &DeskWindow) {
        if self.stage == Stage::Done { return; }
        // Match the hosted video probe's bounds, allowing slow worker startup.
        if self.started.elapsed() > Duration::from_secs(360)
            || self.entered.elapsed() > Duration::from_secs(90)
        { self.fail("editor_timeout"); return; }
        let desk = ui.global::<Desk>();
        let ready = !desk.get_busy() && !desk.get_confirming();
        let target = desk.get_file_name().to_string() == TARGET;
        match self.stage {
            Stage::Profile => {
                if !desk.get_profile_ready() || !ready { return; }
                if desk.get_consented() || desk.get_root_index() != -1 || desk.get_trained()
                    || desk.get_remember_preferences() || desk.get_check_updates()
                { self.fail("editor_environment"); return; }
                self.go(Stage::Consent);
                action(ui, "accept", r#"{"remember":false,"lang":0}"#);
            }
            Stage::Consent => {
                if !ready || !desk.get_consented() { return; }
                self.go(Stage::Page);
                action(ui, "page", "5");
            }
            Stage::Page => {
                if !ready || desk.get_page() != 5 { return; }
                let Some(root) = self.root.to_str().map(str::to_owned) else { self.fail("editor_environment"); return };
                self.go(Stage::Root);
                action(ui, "root-open", &root);
            }
            Stage::Root => {
                if !ready || desk.get_root_index() < 0 { return; }
                if Path::new(desk.get_workspace_path().as_str()) != self.root
                    || desk.get_files().row_count() != 2
                    || file_index(ui, OTHER).is_none()
                { self.fail("editor_fixture"); return; }
                let Some(index) = file_index(ui, TARGET) else { self.fail("editor_fixture"); return };
                self.go(Stage::Open);
                action(ui, "file-open", &index.to_string());
            }
            Stage::Open => {
                if !ready || !target || desk.get_editor_page_id().is_empty() { return; }
                if desk.get_error() || desk.get_document().as_str() != document(false)
                    || !desk.get_editor_has_next() || desk.get_editor_has_previous()
                { self.fail("editor_state"); return; }
                self.edit(ui, "繁中000", "已改000", Stage::FirstEdit);
            }
            Stage::FirstEdit => {
                if !ready || desk.get_editor_page_id().as_str() == self.old_id || !desk.get_dirty() { return; }
                if !desk.get_editor_page_text().contains("已改000") || !files_match(&self.root, false) {
                    self.fail("editor_bytes"); return;
                }
                self.current_id = desk.get_editor_page_id().to_string();
                self.old_id = self.current_id.clone();
                self.go(Stage::Next);
                action(ui, "editor-next", &self.current_id);
            }
            Stage::Next => {
                if !ready || desk.get_editor_page_id().as_str() == self.current_id
                    || !desk.get_editor_has_previous() { return; }
                if !desk.get_dirty() || !desk.get_editor_page_text().contains("繁中080")
                    || !desk.get_document().contains("已改000") || !files_match(&self.root, false)
                { self.fail("editor_navigation"); return; }
                self.current_id = desk.get_editor_page_id().to_string();
                self.page_text = desk.get_editor_page_text().to_string();
                // Replay a delayed callback with the retired page ID. The same
                // public action used by Slint must refuse it without changing data.
                self.go(Stage::Stale);
                action(ui, "edit-page", &format!("{}:stale", self.old_id));
            }
            Stage::Stale => {
                if !desk.get_error() { return; }
                if !ready || desk.get_editor_page_id().as_str() != self.current_id
                    || desk.get_editor_page_text().as_str() != self.page_text
                    || !desk.get_dirty() || !files_match(&self.root, false)
                { self.fail("editor_navigation"); return; }
                self.edit(ui, "繁中080", "已改080", Stage::SecondEdit);
            }
            Stage::SecondEdit => {
                if !ready || desk.get_editor_page_id().as_str() == self.old_id || !desk.get_dirty() { return; }
                if !desk.get_editor_page_text().contains("已改080") || !files_match(&self.root, false)
                    || !desk.get_can_save()
                { self.fail("editor_state"); return; }
                self.current_id = desk.get_editor_page_id().to_string();
                self.go(Stage::SavePrompt);
                action(ui, "save", desk.get_document().as_str());
            }
            Stage::SavePrompt => {
                if !desk.get_confirming() { return; }
                if !current_prompt(ui, PromptKind::Save, &self.current_id, &self.root) { self.fail("editor_cancel"); return; }
                self.go(Stage::Cancel);
                action(ui, "confirm", "no");
            }
            Stage::Cancel => {
                if !ready { return; }
                if !desk.get_dirty() || desk.get_editor_page_id().as_str() != self.current_id
                    || !desk.get_editor_page_text().contains("已改080") || !files_match(&self.root, false)
                { self.fail("editor_cancel"); return; }
                self.go(Stage::SaveAgain);
                action(ui, "save", desk.get_document().as_str());
            }
            Stage::SaveAgain => {
                if !desk.get_confirming() { return; }
                if !current_prompt(ui, PromptKind::Save, &self.current_id, &self.root) { self.fail("editor_cancel"); return; }
                self.go(Stage::Saving);
                action(ui, "confirm", "yes");
            }
            Stage::Saving => {
                if !ready || desk.get_dirty() { return; }
                if desk.get_error() || desk.get_document().as_str() != document(true) {
                    self.fail("editor_save"); return;
                }
                if !files_match(&self.root, true) { self.fail("editor_bytes"); return; }
                if !backup_matches(&self.root) { self.fail("editor_backup"); return; }
                self.edit(ui, "已改000", "暫改000", Stage::TempEdit);
            }
            Stage::TempEdit => {
                if !ready || desk.get_editor_page_id().as_str() == self.old_id || !desk.get_dirty() { return; }
                if !files_match(&self.root, true) { self.fail("editor_bytes"); return; }
                if !target || desk.get_editor_page_id().is_empty()
                    || !desk.get_editor_page_text().contains("暫改000")
                { self.fail("editor_reload"); return; }
                self.current_id = desk.get_editor_page_id().to_string();
                self.go(Stage::DiscardPrompt);
                action(ui, "discard", "");
            }
            Stage::DiscardPrompt => {
                if !desk.get_confirming() { return; }
                if !current_prompt(ui, PromptKind::Discard, &self.current_id, &self.root) { self.fail("editor_reload"); return; }
                self.go(Stage::Discarded);
                action(ui, "confirm", "yes");
            }
            Stage::Discarded => {
                if !ready || desk.get_dirty() { return; }
                if desk.get_document().as_str() != document(true) || !files_match(&self.root, true) {
                    self.fail("editor_reload"); return;
                }
                if !target || desk.get_editor_page_id().is_empty() || !backup_matches(&self.root)
                { self.fail("editor_reload"); return; }
                self.current_id = desk.get_editor_page_id().to_string();
                self.go(Stage::ReloadPrompt);
                action(ui, "reload-file", "");
            }
            Stage::ReloadPrompt => {
                if !desk.get_confirming() { return; }
                if !current_prompt(ui, PromptKind::Reload, &self.current_id, &self.root) { self.fail("editor_reload"); return; }
                self.go(Stage::Reloaded);
                action(ui, "confirm", "yes");
            }
            Stage::Reloaded => {
                if !ready || !target || desk.get_editor_page_id().is_empty() { return; }
                if desk.get_error() || desk.get_document().as_str() != document(true)
                    || !files_match(&self.root, true)
                { self.fail("editor_reload"); return; }
                let Some(index) = file_index(ui, OTHER) else { self.fail("editor_reload"); return };
                self.go(Stage::Other);
                action(ui, "file-open", &index.to_string());
            }
            Stage::Other => {
                if !ready || desk.get_file_name().as_str() != OTHER { return; }
                if desk.get_error() || desk.get_document().as_str() != OTHER_BYTES {
                    self.fail("editor_reload"); return;
                }
                let Some(index) = file_index(ui, TARGET) else { self.fail("editor_reload"); return };
                self.go(Stage::Reopened);
                action(ui, "file-open", &index.to_string());
            }
            Stage::Reopened => {
                if !ready || !target || desk.get_editor_page_id().is_empty() { return; }
                if desk.get_error() || desk.get_dirty() || desk.get_document().as_str() != document(true)
                    || !desk.get_editor_has_next() || !files_match(&self.root, true)
                { self.fail("editor_reload"); return; }
                if !backup_matches(&self.root) { self.fail("editor_backup"); return; }
                self.completed = true;
                self.go(Stage::Done);
                action(ui, "exit", "");
            }
            Stage::Done => {}
        }
    }
}

pub(super) fn run(zip: PathBuf) {
    let Some(home) = zip.parent() else {
        eprintln!("SHADOWPLAYER_JOURNEY_FAILED editor_environment");
        std::process::exit(1);
    };
    let root = home.join("editor");
    if !hosted() || !checked_directory(&root) || !absent(&root.join(".shadowplayer-backups")) {
        eprintln!("SHADOWPLAYER_JOURNEY_FAILED editor_environment");
        std::process::exit(1);
    }
    if !files_match(&root, false) {
        eprintln!("SHADOWPLAYER_JOURNEY_FAILED editor_fixture");
        std::process::exit(1);
    }
    let probe = Rc::new(RefCell::new(Probe { root: root.clone(), stage: Stage::Profile,
        started: Instant::now(), entered: Instant::now(), old_id: String::new(),
        current_id: String::new(), page_text: String::new(), failure: None, completed: false }));
    let timer = Rc::new(Timer::default());
    let hook_probe = Rc::clone(&probe);
    let hook_timer = Rc::clone(&timer);
    let result = super::shell::run_with_hook(false, move |ui: &DeskWindow| {
        let weak_ui = ui.as_weak();
        let weak_timer = Rc::downgrade(&hook_timer);
        hook_timer.start(TimerMode::Repeated, Duration::from_millis(20), move || {
            let Some(ui) = weak_ui.upgrade() else {
                if let Some(timer) = weak_timer.upgrade() { timer.stop(); }
                return;
            };
            let mut probe = hook_probe.borrow_mut();
            probe.step(&ui);
            if probe.stage == Stage::Done {
                if let Some(timer) = weak_timer.upgrade() { timer.stop(); }
            }
        });
    });
    timer.stop();
    let probe = probe.borrow();
    if matches!(result, Ok(true)) && probe.completed && probe.failure.is_none()
        && files_match(&root, true) && backup_matches(&root)
    {
        println!("SHADOWPLAYER_JOURNEY_EDITOR_OK");
    } else {
        eprintln!("SHADOWPLAYER_JOURNEY_FAILED {}", probe.failure.unwrap_or("editor_reload"));
        std::process::exit(1);
    }
}
