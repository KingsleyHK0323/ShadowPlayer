//! Hosted first-journey probe. This example is not included in product bundles.
//! OpenAI-Codex_PracticeFeedbackAF
//! OpenAI-Codex_JourneyProbe
//! OpenAI-Codex_ManualJourneyAC
//! OpenAI-Codex_ManualBlurJourneyAC
//! OpenAI-Codex_JourneyKeys
//! OpenAI-Codex_JourneyLanguage
//! OpenAI-Codex_JourneyReadiness
//! OpenAI-Codex_windows_journey_audit
//! OpenAI-Codex_StudioJourneyR
//! OpenAI-Codex_SourceCode03
//! OpenAI-Codex_main_rules
//! OpenAI-Codex_FirstExportAO
//! OpenAI-Codex_ZipJourneyAI
//! OpenAI-Codex_editor_wire_v
//! OpenAI-Codex_KeyboardJourneyAZ

#[path = "../src/cadence.rs"]
mod cadence;
#[path = "../src/devices.rs"]
mod devices;
#[path = "../src/messages.rs"]
mod messages;
#[path = "../src/monitor.rs"]
mod monitor;
#[path = "../src/practice.rs"]
mod practice;
#[path = "../src/profile.rs"]
mod profile;
#[path = "../src/shell.rs"]
mod shell;
#[path = "../src/worker.rs"]
mod worker;
#[cfg(windows)]
#[path = "../src/windows_file_info.rs"]
mod windows_file_info;
#[path = "../src/video_features.rs"]
mod video_features;
#[path = "../src/video_decoder.rs"]
mod video_decoder;
#[path = "../src/workspace_pages.rs"]
mod workspace_pages;
#[path = "../src/workspace.rs"]
mod workspace;
#[path = "support/editor_journey.rs"]
mod editor_journey;
#[path = "support/studio_journey.rs"]
mod studio_journey;
#[path = "support/video_journey.rs"]
mod video_journey;

use slint::platform::WindowEvent;
use slint::{ComponentHandle, Timer, TimerMode};
use std::cell::{Cell, RefCell};
use std::fs;
use std::path::{Component, Path, PathBuf};
use std::rc::Rc;
use std::time::{Duration, Instant};

slint::include_modules!();

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mode {
    Teach,
    Replay,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Phase {
    Profile,
    OpenTeach,
    TeachPage,
    TeachReady,
    ProbeReady,
    ConflictPaused,
    ConflictReleased,
    ConflictResume,
    ConflictIdle,
    BlurPaused,
    BlurFocus,
    BlurReleased,
    BlurResume,
    BlurIdle,
    ProbeLeft,
    ProbeStopped,
    ProbeRejected,
    Left,
    Release,
    Paused,
    PauseHold,
    Resume,
    ResumeHold,
    ResumeInput,
    StopTeach,
    TrainButton,
    Training,
    TrainingLanguage,
    OpenImitate,
    ImitatePage,
    ImitateStart,
    Imitating,
    StopImitate,
    Workspace,
    ExportPrompt,
    CancelExport,
    ExportAgain,
    Exporting,
    ExportLanguage,
    LoadPrompt,
    LoadRead,
    LoadPreview,
    LoadCancelled,
    Loading,
    Exiting,
}

impl Phase {
    fn code(self) -> &'static str {
        match self {
            Self::Profile => "profile",
            Self::OpenTeach | Self::TeachPage | Self::TeachReady => "teach_start",
            Self::ProbeReady | Self::ConflictPaused | Self::ConflictReleased
            | Self::ConflictResume | Self::ConflictIdle | Self::BlurPaused | Self::BlurFocus
            | Self::BlurReleased | Self::BlurResume | Self::BlurIdle | Self::ProbeLeft
            | Self::ProbeStopped | Self::ProbeRejected => "readiness",
            Self::Left | Self::Release => "teach_input",
            Self::Paused | Self::PauseHold | Self::Resume | Self::ResumeHold
            | Self::ResumeInput => "pause",
            Self::StopTeach | Self::TrainButton | Self::Training => "training",
            Self::TrainingLanguage => "training_language",
            Self::OpenImitate | Self::ImitatePage | Self::ImitateStart | Self::Imitating | Self::StopImitate => "imitate",
            Self::Workspace | Self::ExportPrompt | Self::CancelExport
            | Self::ExportAgain | Self::Exporting => "export",
            Self::ExportLanguage => "export_language",
            Self::LoadPrompt | Self::LoadRead | Self::LoadPreview | Self::LoadCancelled | Self::Loading => "load",
            Self::Exiting => "exit",
        }
    }

    fn timeout(self) -> Duration {
        Duration::from_secs(match self {
            Self::Profile | Self::Training | Self::TrainingLanguage | Self::Exporting
            | Self::ExportLanguage | Self::Loading => 40,
            _ => 15,
        })
    }
}

fn plain_file(path: &Path) -> Result<bool, &'static str> {
    match fs::symlink_metadata(path) {
        Ok(metadata) => {
            if metadata.file_type().is_symlink() { return Err("unsafe_path"); }
            #[cfg(windows)]
            {
                use std::os::windows::fs::MetadataExt;
                if metadata.file_attributes() & 0x400 != 0 { return Err("unsafe_path"); }
            }
            if !metadata.is_file() { return Err("unsafe_path"); }
            Ok(metadata.len() > 0)
        }
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(false),
        Err(_) => Err("file_access"),
    }
}

fn absent(path: &Path) -> bool {
    matches!(fs::symlink_metadata(path), Err(e) if e.kind() == std::io::ErrorKind::NotFound)
}

fn checked_directory(path: &Path) -> bool {
    if !path.is_absolute() || path.components().any(|c| matches!(c, Component::ParentDir | Component::CurDir)) {
        return false;
    }
    #[cfg(windows)]
    if !matches!(path.components().next(), Some(Component::Prefix(p))
        if matches!(p.kind(), std::path::Prefix::Disk(_))) { return false; }
    for ancestor in path.ancestors() {
        let Ok(metadata) = fs::symlink_metadata(ancestor) else { return false };
        if !metadata.is_dir() || metadata.file_type().is_symlink() { return false; }
        #[cfg(windows)]
        {
            use std::os::windows::fs::MetadataExt;
            if metadata.file_attributes() & 0x400 != 0 { return false; }
        }
    }
    true
}

fn checked_tree(path: &Path, _allow_internal_links: bool) -> bool {
    if !checked_directory(path) { return false; }
    let mut pending = vec![path.to_path_buf()];
    let mut entries = 0usize;
    while let Some(directory) = pending.pop() {
        let Ok(children) = fs::read_dir(directory) else { return false };
        for child in children {
            let Ok(child) = child else { return false };
            entries += 1;
            if entries > 100_000 { return false; }
            let child_path = child.path();
            let Ok(metadata) = fs::symlink_metadata(&child_path) else { return false };
            if metadata.file_type().is_symlink() {
                #[cfg(target_os = "linux")]
                {
                    // The host verifies relative PyInstaller links inside _internal.
                    let internal = path.join("_internal");
                    if !_allow_internal_links || !child_path.starts_with(&internal) { return false; }
                    let Ok(target) = fs::read_link(&child_path) else { return false };
                    let Ok(root) = fs::canonicalize(&internal) else { return false };
                    let Ok(resolved) = fs::canonicalize(&child_path) else { return false };
                    if target.is_absolute() || !resolved.starts_with(root) { return false; }
                    continue;
                }
                #[cfg(not(target_os = "linux"))]
                return false;
            }
            #[cfg(windows)]
            {
                use std::os::windows::fs::MetadataExt;
                if metadata.file_attributes() & 0x400 != 0 { return false; }
            }
            if metadata.is_dir() { pending.push(child_path); }
            else if !metadata.is_file() { return false; }
        }
    }
    true
}

fn isolated_path() -> Result<PathBuf, &'static str> {
    if std::env::var_os("SHADOWPLAYER_JOURNEY").as_deref() != Some(std::ffi::OsStr::new("1")) {
        return Err("environment");
    }
    let home = PathBuf::from(std::env::var_os("HOME").ok_or("environment")?);
    if home.file_name() != Some(std::ffi::OsStr::new("home")) || !checked_directory(&home) {
        return Err("environment");
    }
    let work = home.parent().ok_or("environment")?;
    if !work.file_name().and_then(|name| name.to_str())
        .is_some_and(|name| name.starts_with("shadowplayer-journey-"))
    { return Err("environment"); }
    let bundle = work.join("bundle");
    #[cfg(windows)]
    let config = PathBuf::from(std::env::var_os("LOCALAPPDATA").ok_or("environment")?);
    #[cfg(target_os = "linux")]
    let config = std::env::var_os("XDG_CONFIG_HOME").map(PathBuf::from)
        .unwrap_or_else(|| home.join(".config"));
    #[cfg(not(any(windows, target_os = "linux")))]
    return Err("environment");
    #[cfg(any(windows, target_os = "linux"))]
    {
        let expected_config = home.join(if cfg!(windows) { "localappdata" } else { "config" });
        if config != expected_config || !checked_tree(&home, false) || !checked_tree(&bundle, true) {
            return Err("environment");
        }
        // The production worker resolves the engine relative to the current executable.
        let exe = std::env::current_exe().map_err(|_| "environment")?;
        let probe = bundle.join(if cfg!(windows) { "first_journey.exe" } else { "first_journey" });
        let engine = bundle.join(if cfg!(windows) { "ShadowPlayerEngine.exe" } else { "ShadowPlayerEngine" });
        if exe != probe || !plain_file(&probe)? || !plain_file(&engine)?
            || !checked_directory(&bundle.join("_internal"))
        { return Err("engine_location"); }
        Ok(home.join("journey.zip"))
    }
}

fn action(ui: &DeskWindow, op: &str, value: &str) {
    ui.global::<Desk>().invoke_action(op.into(), value.into());
}

// These events go only to this synthetic Slint window, never to the OS.
// Slint represents the arrow keys with the Unicode function-key codes.
const LEFT: &str = "\u{f702}";
const RIGHT: &str = "\u{f703}";
const ESCAPE: &str = "\u{1b}";

fn key_event(ui: &DeskWindow, key: &str, pressed: bool) {
    let event = if pressed {
        WindowEvent::KeyPressed { text: key.into() }
    } else {
        WindowEvent::KeyReleased { text: key.into() }
    };
    ui.window().dispatch_event(event);
}

fn tap_key(ui: &DeskWindow, key: &str) {
    key_event(ui, key, true);
    key_event(ui, key, false);
}

// These are the independently expected user-visible messages from the production flows.
const TRAINING_STATUS: [&str; 5] = [
    "Training complete.", "Training complete.", "訓練完成。", "訓練完成。", "训练完成。",
];
const EXPORT_STATUS: [&str; 5] = [
    "Local ZIP exported.", "Local ZIP exported.", "本機 ZIP 已匯出。", "本機 ZIP 已匯出。", "本地 ZIP 已导出。",
];

/// Independent SHA-256 for the small hosted fixture, checked against a standard vector.
fn journey_sha256(data: &[u8]) -> String {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
        0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
        0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
        0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
        0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
        0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
    ];
    fn block(h: &mut [u32; 8], bytes: &[u8], k: &[u32; 64]) {
        let mut w = [0u32; 64];
        for (i, word) in bytes.chunks_exact(4).enumerate() {
            w[i] = u32::from_be_bytes([word[0], word[1], word[2], word[3]]);
        }
        for i in 16..64 {
            let x = w[i - 15];
            let y = w[i - 2];
            let a = x.rotate_right(7) ^ x.rotate_right(18) ^ (x >> 3);
            let b = y.rotate_right(17) ^ y.rotate_right(19) ^ (y >> 10);
            w[i] = w[i - 16].wrapping_add(a).wrapping_add(w[i - 7]).wrapping_add(b);
        }
        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut z] = *h;
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ (!e & g);
            let t1 = z.wrapping_add(s1).wrapping_add(ch).wrapping_add(k[i]).wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let t2 = s0.wrapping_add((a & b) ^ (a & c) ^ (b & c));
            z = g; g = f; f = e; e = d.wrapping_add(t1);
            d = c; c = b; b = a; a = t1.wrapping_add(t2);
        }
        for (slot, value) in h.iter_mut().zip([a, b, c, d, e, f, g, z]) {
            *slot = slot.wrapping_add(value);
        }
    }
    let mut h = [0x6a09e667u32, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
        0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    let mut chunks = data.chunks_exact(64);
    for chunk in &mut chunks { block(&mut h, chunk, &K); }
    let tail = chunks.remainder();
    let mut padded = [0u8; 128];
    padded[..tail.len()].copy_from_slice(tail);
    padded[tail.len()] = 0x80;
    let size = if tail.len() < 56 { 64 } else { 128 };
    padded[size - 8..size].copy_from_slice(&(data.len() as u64 * 8).to_be_bytes());
    for chunk in padded[..size].chunks_exact(64) { block(&mut h, chunk, &K); }
    h.iter().map(|word| format!("{word:08x}")).collect()
}

// Read only the first stored member of the hosted export. The engine validates the
// entire archive; this independent view supplies expected metadata to the probe.
fn journey_zip_manifest(bytes: &[u8]) -> Option<serde_json::Value> {
    let u16_at = |offset: usize| -> Option<usize> {
        Some(u16::from_le_bytes(bytes.get(offset..offset + 2)?.try_into().ok()?) as usize)
    };
    let u32_at = |offset: usize| -> Option<usize> {
        Some(u32::from_le_bytes(bytes.get(offset..offset + 4)?.try_into().ok()?) as usize)
    };
    if bytes.len() > 2 * 1024 * 1024 || bytes.get(..4)? != b"PK\x03\x04"
        || u16_at(6)? != 0 || u16_at(8)? != 0 || u16_at(28)? != 0
    { return None; }
    let size = u32_at(18)?;
    if size != u32_at(22)? || size == 0 || size > 16 * 1024 || u16_at(26)? != 13
        || bytes.get(30..43)? != b"manifest.json"
    { return None; }
    serde_json::from_slice(bytes.get(43..43usize.checked_add(size)?)?).ok()
}

// OpenAI-Codex_FirstExportAO: Export from this fresh journey has one confirmation.
fn export_prompt_matches(ui: &DeskWindow, path: &str) -> bool {
    let desk = ui.global::<Desk>();
    matches!(desk.get_lang(), 0 | 1) && desk.get_page() == 5
        && desk.get_trained() && !desk.get_busy() && !desk.get_error() && desk.get_confirming()
        && desk.get_prompt().to_string() == "Confirm local ZIP export"
        && desk.get_confirm_label().to_string() == "Confirm"
        && desk.get_prompt_detail().to_string() == format!(
            "Write the current trained examples to a new local ZIP. Existing files will not be overwritten.\n{path}")
}

fn zip_preview_detail(ui: &DeskWindow, path: &str, file: &[u8]) -> Option<String> {
    let manifest = journey_zip_manifest(file)?;
    let version = manifest.get("version")?.as_u64()?;
    let count = manifest.get("count")?.as_u64()?;
    // This journey exports a v5 base model without temporal or visual data.
    // The local export consent makes "Additional data" true in the preview.
    if version != 5 || !(1..=2048).contains(&count)
        || manifest.pointer("/sample_counts/total")?.as_u64()? != count
        || manifest.pointer("/temporal/count")?.as_u64()? != 0
        || manifest.pointer("/provenance/consent_scope")?.as_str()? != "this_local_export_only"
    { return None; }
    let quality = match manifest.get("teach_quality") {
        Some(value) if value.is_object() => true,
        None => false,
        _ => return None,
    };
    let desk = ui.global::<Desk>();
    if !matches!(desk.get_lang(), 0 | 1)
        || desk.get_prompt().to_string() != "Adopt the base model?"
        || desk.get_confirm_label().to_string() != "Adopt"
    { return None; }
    let detail = desk.get_prompt_detail().to_string();
    let sha = journey_sha256(file);
    let quality = if quality { "Yes" } else { "No" };
    // Match every displayed field and the adoption scope in the actual review.
    let expected = format!(
        "{path}\nOnly the base imitation model will be adopted. Other data, capture and AI will not be enabled.\n\
         Version: {version} · Bytes: {}\nSHA-256 {sha}\nBase rows: {count}\n\
         Temporal model: No · Temporal rows: 0\nVisual projects: 0 · Visual examples: 0\n\
         Review: No · Quality: {quality} · Additional data: Yes", file.len());
    (detail == expected).then_some(detail)
}
struct LanguageCheck {
    original: i32,
    next: usize,
    awaiting: bool,
    stable: bool,
    samples: i32,
    hits: i32,
    rounds: i32,
    zip: Option<Vec<u8>>,
}

fn journey_zip_bytes(path: &Path) -> Result<Vec<u8>, &'static str> {
    if plain_file(path) != Ok(true) { return Err("export_file"); }
    let length = fs::metadata(path).map_err(|_| "export_file")?.len();
    // The hosted journey uses a small synthetic model.
    if length > 64 * 1024 * 1024 { return Err("export_file"); }
    let bytes = fs::read(path).map_err(|_| "export_file")?;
    if bytes.len() as u64 != length { return Err("export_file"); }
    Ok(bytes)
}

impl LanguageCheck {
    fn new(ui: &DeskWindow, zip: Option<Vec<u8>>) -> Result<Self, &'static str> {
        let desk = ui.global::<Desk>();
        let original = desk.get_lang();
        if !(0..5).contains(&original) || !desk.get_trained() || desk.get_busy()
            || desk.get_running() || desk.get_confirming() || desk.get_error()
        { return Err("language_state"); }
        Ok(Self { original, next: 0, awaiting: false, stable: false,
            samples: desk.get_samples(), hits: desk.get_hits(), rounds: desk.get_rounds(), zip })
    }

    fn step(&mut self, ui: &DeskWindow, path: &Path) -> Result<bool, &'static str> {
        let desk = ui.global::<Desk>();
        if desk.get_busy() { return Ok(false); }
        if !desk.get_trained() || desk.get_running() || desk.get_confirming() || desk.get_error()
            || desk.get_samples() != self.samples || desk.get_hits() != self.hits
            || desk.get_rounds() != self.rounds
        { return Err("language_state"); }
        let target = if self.next < 5 { self.next as i32 } else { self.original };
        if !self.awaiting {
            action(ui, "language", &target.to_string());
            self.awaiting = true;
            self.stable = false;
            return Ok(false);
        }
        let expected = if self.zip.is_some() { &EXPORT_STATUS } else { &TRAINING_STATUS };
        if desk.get_lang() != target || desk.get_status().to_string() != expected[target as usize] {
            self.stable = false;
            return Ok(false);
        }
        // Observe the same result on two timer ticks before advancing.
        if !self.stable { self.stable = true; return Ok(false); }
        if let Some(expected) = self.zip.as_ref() {
            if journey_zip_bytes(path)? != *expected { return Err("language_export"); }
        }
        if self.next == 5 { return Ok(true); }
        self.next += 1;
        self.awaiting = false;
        self.stable = false;
        Ok(false)
    }
}

// Exercise exact boundaries without changing the hosted keyboard journey's samples.
// No engine is created by this isolated practice ledger.
fn check_readiness_boundary() -> Result<(), &'static str> {
    let mut probe = practice::Practice::default();
    if !probe.start(false) { return Err("readiness_start"); }
    probe.set_manual_input(-1, true);
    for _ in 0..12 { probe.tick(16); }
    if probe.snapshot().samples != 12 || probe.training_ready() || !probe.samples_need_variety() {
        return Err("readiness_single");
    }
    // Keep the same round and introduce one different action.
    probe.set_manual_input(1, true);
    probe.tick(16);
    probe.stop();
    if probe.snapshot().samples != 13 || !probe.training_ready() || probe.samples_need_variety() {
        return Err("readiness_varied");
    }
    Ok(())
}

// Report only fixed state categories. The probe never prints profile contents or paths.
fn profile_wait_code(ui: &DeskWindow) -> &'static str {
    let desk = ui.global::<Desk>();
    if desk.get_error() { "profile_ui_error" }
    else if desk.get_busy() { "profile_busy" }
    else if !desk.get_profile_ready()
        && desk.get_status() == messages::profile_status(desk.get_lang(), messages::ProfileMessage::Unverified)
    { "profile_unverified" }
    else if !desk.get_profile_ready() { "profile_not_ready" }
    else if desk.get_notice_text().is_empty() { "profile_notice" }
    else { "profile_state" }
}

// OpenAI-Codex_JourneyAV: classify only the published state and counters.
fn imitation_interruption(mode: Mode, running: bool, paused: bool, supported: i32,
    insufficient: i32, conflicting: i32) -> Option<&'static str>
{
    if running && !paused { return None; }
    let state = if paused { 0 } else if supported > 0 { 4 } else if conflicting > 0 { 2 }
        else if insufficient > 0 { 3 } else { 1 };
    Some(match (mode, state) {
        (Mode::Teach, 0) => "imitate_paused",
        (Mode::Teach, 2) => "imitate_stopped_conflict",
        (Mode::Teach, 3) => "imitate_stopped_insufficient",
        (Mode::Teach, 4) => "imitate_stopped_supported",
        (Mode::Teach, _) => "imitate_stopped",
        (Mode::Replay, 0) => "replay_imitate_paused",
        (Mode::Replay, 2) => "replay_imitate_stopped_conflict",
        (Mode::Replay, 3) => "replay_imitate_stopped_insufficient",
        (Mode::Replay, 4) => "replay_imitate_stopped_supported",
        (Mode::Replay, _) => "replay_imitate_stopped",
    })
}
struct Journey {
    mode: Mode,
    phase: Phase,
    started: Instant,
    entered: Instant,
    zip: PathBuf,
    count: i32,
    probe_samples: i32,
    x: f32,
    failure: Option<&'static str>,
    completed: bool,
    load_confirmed: bool,
    load_cancelled: bool,
    preview_detail: Option<String>,
    held: Option<&'static str>,
    conflict_right: bool,
    blur_tabs: u8,
    focus_tabs: u8,
    focus_wait: u8,
    focus_stable: u8,
    language_check: Option<LanguageCheck>,
}

impl Journey {
    fn new(mode: Mode, zip: PathBuf) -> Self {
        let now = Instant::now();
        Self { mode, phase: Phase::Profile, started: now, entered: now, zip,
            count: 0, probe_samples: 0, x: 0.0, failure: None, completed: false, load_confirmed: false,
            load_cancelled: false, preview_detail: None,
            held: None, conflict_right: false, blur_tabs: 0, focus_tabs: 0, focus_wait: 0,
            focus_stable: 0, language_check: None }
    }

    fn go(&mut self, phase: Phase) {
        self.phase = phase;
        self.entered = Instant::now();
        self.focus_tabs = 0;
        self.focus_wait = 0;
        self.focus_stable = 0;
    }

    // Observe only the five published focus identities. Never activate an
    // unobserved control, and leave time for each Tab to reach the UI.
    fn onboarding_enter(&mut self, ui: &DeskWindow, focus: &Cell<i32>, target: i32) -> bool {
        if self.entered.elapsed() < Duration::from_millis(100) { return false; }
        if self.focus_wait > 0 {
            self.focus_wait -= 1;
            self.focus_stable = 0;
            return false;
        }
        if focus.get() == target {
            self.focus_stable = self.focus_stable.saturating_add(1);
            if self.focus_stable < 3 { return false; }
            // Clear before dispatch so a synchronous new focus is retained.
            focus.set(0);
            tap_key(ui, "\n");
            return true;
        }
        self.focus_stable = 0;
        if self.focus_tabs >= 96 {
            self.fail(ui, self.phase.code());
            return false;
        }
        self.focus_tabs += 1;
        self.focus_wait = 4;
        tap_key(ui, "\t");
        false
    }

    fn hold_key(&mut self, ui: &DeskWindow, key: &'static str) {
        if self.held.is_some() {
            self.fail(ui, "key_overlap");
            return;
        }
        self.held = Some(key);
        key_event(ui, key, true);
    }

    fn release_key(&mut self, ui: &DeskWindow) {
        if self.conflict_right {
            self.conflict_right = false;
            key_event(ui, RIGHT, false);
        }
        if let Some(key) = self.held.take() {
            key_event(ui, key, false);
        }
    }

    fn fail(&mut self, ui: &DeskWindow, code: &'static str) {
        self.failure = Some(code);
        self.go(Phase::Exiting);
        let desk = ui.global::<Desk>();
        if desk.get_confirming() { action(ui, "confirm", "no"); }
        self.release_key(ui);
        // Cleanup only. A failed keyboard step can never become a success.
        action(ui, "stop", "");
        action(ui, "exit", "");
        // A failed probe may have an unexpected modal. Never confirm a discard.
        if desk.get_confirming() { let _ = slint::quit_event_loop(); }
    }

    fn finish(&mut self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        if self.held.is_some() || self.conflict_right || desk.get_confirming() || desk.get_dirty() || desk.get_running() {
            self.fail(ui, "exit_state");
            return;
        }
        self.completed = true;
        self.go(Phase::Exiting);
        action(ui, "exit", "");
    }

    fn begin_language(&mut self, ui: &DeskWindow, phase: Phase, zip: Option<Vec<u8>>) {
        match LanguageCheck::new(ui, zip) {
            Ok(check) => { self.language_check = Some(check); self.go(phase); }
            Err(code) => self.fail(ui, code),
        }
    }

    fn step(&mut self, ui: &DeskWindow, focus: &Cell<i32>) {
        if self.phase == Phase::Exiting { return; }
        if self.started.elapsed() > Duration::from_secs(120) || self.entered.elapsed() > self.phase.timeout() {
            let code = if self.phase == Phase::Profile { profile_wait_code(ui) } else { self.phase.code() };
            self.fail(ui, code);
            return;
        }
        let desk = ui.global::<Desk>();
        let path = match self.zip.to_str() {
            Some(path) => path.to_owned(),
            None => { self.fail(ui, "path_encoding"); return; }
        };
        match self.phase {
            Phase::Profile => {
                if desk.get_error() { self.fail(ui, "profile_ui_error"); return; }
                if !desk.get_profile_ready() || desk.get_busy() { return; }
                if desk.get_notice_text().is_empty() { self.fail(ui, "profile_notice"); return; }
                if desk.get_consented() || desk.get_reset_required() || desk.get_trained() || desk.get_samples() != 0
                    || desk.get_remember_preferences() || desk.get_check_updates()
                { self.fail(ui, "profile_state"); return; }
                self.go(if self.mode == Mode::Teach { Phase::OpenTeach } else { Phase::LoadPrompt });
                action(ui, "accept", r#"{"remember":false,"lang":0}"#);
            }
            Phase::OpenTeach => {
                if !desk.get_consented() || desk.get_busy() || desk.get_confirming() { return; }
                if desk.get_error() || desk.get_page() != 0 || desk.get_running()
                    || desk.get_paused() || desk.get_samples() != 0 || desk.get_trained()
                    || desk.get_remember_preferences() || desk.get_check_updates()
                { self.fail(ui, "teach_start"); return; }
                if self.onboarding_enter(ui, focus, 1) { self.go(Phase::TeachPage); }
            }
            Phase::TeachPage => {
                if desk.get_busy() || desk.get_confirming() || desk.get_page() != 2 { return; }
                if !desk.get_consented() || desk.get_error() || desk.get_remember_preferences()
                    || desk.get_check_updates() || desk.get_trained() || desk.get_running()
                    || desk.get_paused() || desk.get_samples() != 0
                { self.fail(ui, "consent_state"); return; }
                if desk.get_selected_devices() & 1 == 0 {
                    self.fail(ui, "keyboard_selection"); return;
                }
                if self.onboarding_enter(ui, focus, 2) { self.go(Phase::ProbeReady); }
            }
            Phase::ProbeReady => {
                if self.entered.elapsed() < Duration::from_millis(150) { return; }
                if desk.get_page() != 2 || !desk.get_running() || desk.get_paused()
                    || desk.get_samples() != 0 || desk.get_trained() || desk.get_error() || !desk.get_teach_pending()
                { self.fail(ui, "readiness_start"); return; }
                // Dispatch both presses in this callback, before any practice tick.
                self.go(Phase::ConflictPaused);
                self.hold_key(ui, LEFT);
                if self.failure.is_some() { return; }
                self.conflict_right = true;
                key_event(ui, RIGHT, true);
                if desk.get_samples() != 0 || desk.get_trained() || desk.get_busy() {
                    self.fail(ui, "readiness_start");
                }
            }
            Phase::ConflictPaused => {
                if desk.get_page() != 2 || !desk.get_running() || !desk.get_paused()
                    || desk.get_samples() != 0 || desk.get_trained() || desk.get_busy()
                    || self.held != Some(LEFT) || !self.conflict_right
                { self.fail(ui, "readiness_input"); return; }
                self.release_key(ui);
                self.go(Phase::ConflictReleased);
            }
            Phase::ConflictReleased => {
                if desk.get_page() != 2 || !desk.get_running() || !desk.get_paused()
                    || desk.get_samples() != 0 || desk.get_trained() || desk.get_busy()
                    || self.held.is_some() || self.conflict_right
                { self.fail(ui, "pause_samples"); return; }
                if self.entered.elapsed() >= Duration::from_millis(100) {
                    self.go(Phase::ConflictResume);
                    action(ui, "pause", "resume");
                }
            }
            Phase::ConflictResume => {
                if desk.get_page() != 2 || !desk.get_running() || desk.get_samples() != 0
                    || desk.get_trained() || desk.get_busy()
                { self.fail(ui, "resume_samples"); return; }
                if !desk.get_paused() { self.go(Phase::ConflictIdle); }
            }
            Phase::ConflictIdle => {
                if desk.get_page() != 2 || !desk.get_running() || desk.get_paused()
                    || desk.get_samples() != 0 || desk.get_trained() || desk.get_busy()
                    || self.held.is_some() || self.conflict_right
                { self.fail(ui, "resume_samples"); return; }
                // Resume alone must not record. Focus was restored by the Teach resume.
                if self.entered.elapsed() >= Duration::from_millis(150) {
                    if ui.get_language_trigger_focused() { self.fail(ui, "readiness_input"); return; }
                    self.go(Phase::BlurPaused);
                    self.hold_key(ui, LEFT);
                    if self.failure.is_some() { return; }
                    if desk.get_paused() { self.fail(ui, "readiness_input"); return; }
                    // Tab is dispatched in the same callback while Left remains held.
                    tap_key(ui, "\t");
                    self.blur_tabs = 1;
                    if desk.get_samples() != 0 || desk.get_trained() || desk.get_busy() {
                        self.fail(ui, "readiness_input");
                    }
                }
            }
            Phase::BlurPaused => {
                // Observe the pause before releasing Left or issuing another event.
                if desk.get_page() != 2 || !desk.get_running() || !desk.get_paused()
                    || desk.get_samples() != 0 || desk.get_trained() || desk.get_busy()
                    || self.held != Some(LEFT)
                { self.fail(ui, "readiness_input"); return; }
                // A click may request pause after blur already paused the session.
                action(ui, "pause", "pause");
                if !desk.get_running() || !desk.get_paused() || desk.get_samples() != 0
                    || desk.get_trained() || desk.get_busy()
                { self.fail(ui, "readiness_input"); return; }
                self.go(Phase::BlurFocus);
            }
            Phase::BlurFocus => {
                if desk.get_page() != 2 || !desk.get_running() || !desk.get_paused()
                    || desk.get_samples() != 0 || desk.get_trained() || desk.get_busy()
                    || self.held != Some(LEFT)
                { self.fail(ui, "readiness_input"); return; }
                // The exposed language trigger proves focus reached a different control.
                // Traverse by observed focus, independent of layout and scale.
                if ui.get_language_trigger_focused() {
                    self.release_key(ui);
                    self.go(Phase::BlurReleased);
                } else if self.blur_tabs >= 40 {
                    self.fail(ui, "readiness_input");
                } else {
                    tap_key(ui, "\t");
                    self.blur_tabs += 1;
                }
            }
            Phase::BlurReleased => {
                if desk.get_page() != 2 || !desk.get_running() || !desk.get_paused()
                    || desk.get_samples() != 0 || desk.get_trained() || desk.get_busy()
                    || self.held.is_some() || self.conflict_right
                { self.fail(ui, "pause_samples"); return; }
                if self.entered.elapsed() >= Duration::from_millis(100) {
                    self.go(Phase::BlurResume);
                    action(ui, "pause", "resume");
                }
            }
            Phase::BlurResume => {
                if desk.get_page() != 2 || !desk.get_running() || desk.get_samples() != 0
                    || desk.get_trained() || desk.get_busy()
                { self.fail(ui, "resume_samples"); return; }
                if !desk.get_paused() { self.go(Phase::BlurIdle); }
            }
            Phase::BlurIdle => {
                if desk.get_page() != 2 || !desk.get_running() || desk.get_paused()
                    || desk.get_samples() != 0 || desk.get_trained() || desk.get_busy()
                    || self.held.is_some() || self.conflict_right
                { self.fail(ui, "resume_samples"); return; }
                // Neither the release nor the explicit resume may create a sample.
                if self.entered.elapsed() >= Duration::from_millis(150) {
                    self.x = desk.get_player_x();
                    self.go(Phase::ProbeLeft);
                    self.hold_key(ui, LEFT);
                }
            }
            Phase::ProbeLeft => {
                if !desk.get_running() || desk.get_paused() { self.fail(ui, "readiness_input"); return; }
                if desk.get_samples() >= 40 && !desk.get_teach_pending() && desk.get_player_x() < self.x - 0.003 {
                    // Stop while still holding Left so no released action enters this ledger.
                    self.go(Phase::ProbeStopped);
                    tap_key(ui, ESCAPE);
                }
            }
            Phase::ProbeStopped => {
                if desk.get_running() || desk.get_busy() { return; }
                self.release_key(ui);
                if self.entered.elapsed() < Duration::from_millis(40) { return; }
                if desk.get_samples() < 40 || desk.get_trained() || desk.get_training_ready()
                    || !desk.get_samples_need_variety() || desk.get_confirming()
                { self.fail(ui, "readiness_single"); return; }
                self.probe_samples = desk.get_samples();
                self.go(Phase::ProbeRejected);
                action(ui, "train", "");
                // The shell publishes busy synchronously on submission, before polling a reply.
                if desk.get_busy() || desk.get_trained() || desk.get_status().to_string() == "Training locally." {
                    self.fail(ui, "readiness_submitted");
                }
            }
            Phase::ProbeRejected => {
                if desk.get_busy() || desk.get_trained() || desk.get_samples() != self.probe_samples
                    || desk.get_status().to_string() == "Training locally."
                { self.fail(ui, "readiness_submitted"); return; }
                if self.entered.elapsed() < Duration::from_millis(100) { return; }
                // A new round replaces the probe only on its first valid input.
                self.go(Phase::TeachReady);
                action(ui, "teach", "");
                if !desk.get_running() || desk.get_paused() || desk.get_samples() != self.probe_samples {
                    self.fail(ui, "teach_start");
                }
            }
            Phase::TeachReady => {
                if self.entered.elapsed() < Duration::from_millis(150) { return; }
                if desk.get_page() != 2 || !desk.get_running() || desk.get_paused()
                    || desk.get_samples() != self.probe_samples || desk.get_error()
                { self.fail(ui, "teach_start"); return; }
                // Start teaching must have moved focus to the arena itself.
                self.x = desk.get_player_x();
                self.go(Phase::Left);
                self.hold_key(ui, LEFT);
            }
            Phase::Left => {
                if !desk.get_running() || desk.get_paused() { self.fail(ui, "teach_interrupted"); return; }
                // OpenAI-Codex_JourneyAV: separate the left and right feature regions.
                if desk.get_samples() >= 16 && desk.get_samples() < self.probe_samples
                    && desk.get_player_x() < self.x - 0.26 && desk.get_player_x() < self.x - 0.003
                {
                    if desk.get_teach_pending() { self.fail(ui, "teach_pending"); return; }
                    // The first valid input replaced the probe. Preserve the original journey below.
                    self.probe_samples = 0;
                    // Pause while the key is still held. The release happens after
                    // the host has revoked input, not before the pause.
                    self.go(Phase::Paused);
                    action(ui, "pause", "");
                }
            }
            Phase::Paused => {
                if !desk.get_running() || desk.get_page() != 2 {
                    self.fail(ui, "pause_state"); return;
                }
                if desk.get_paused() {
                    if self.held != Some(LEFT) { self.fail(ui, "pause_key"); return; }
                    self.count = desk.get_samples();
                    self.release_key(ui);
                    self.go(Phase::PauseHold);
                }
            }
            Phase::PauseHold => {
                if !desk.get_paused() || desk.get_samples() != self.count || self.held.is_some() {
                    self.fail(ui, "pause_samples"); return;
                }
                if self.entered.elapsed() >= Duration::from_millis(100) {
                    self.go(Phase::Resume);
                    action(ui, "pause", "");
                }
            }
            Phase::Resume => {
                if !desk.get_running() || desk.get_samples() != self.count || self.held.is_some() {
                    self.fail(ui, "resume_samples"); return;
                }
                if !desk.get_paused() { self.go(Phase::ResumeHold); }
            }
            Phase::ResumeHold => {
                if !desk.get_running() || desk.get_paused() || desk.get_samples() != self.count {
                    self.fail(ui, "resume_samples"); return;
                }
                // Resume alone must not record; request fresh input only after observing the hold.
                if self.entered.elapsed() >= Duration::from_millis(150) {
                    self.x = desk.get_player_x();
                    self.go(Phase::ResumeInput);
                    self.hold_key(ui, RIGHT);
                }
            }
            Phase::ResumeInput => {
                if !desk.get_running() || desk.get_paused() {
                    self.fail(ui, "teach_interrupted"); return;
                }
                if desk.get_samples() >= self.count + 8 && desk.get_player_x() > self.x + 0.003 {
                    self.count = desk.get_samples();
                    self.release_key(ui);
                    self.go(Phase::Release);
                }
            }
            Phase::Release => {
                if !desk.get_running() || desk.get_paused() { self.fail(ui, "teach_interrupted"); return; }
                if desk.get_samples() >= self.count + 4 {
                    if desk.get_samples() < 12 { self.fail(ui, "sample_count"); return; }
                    self.go(Phase::StopTeach);
                    tap_key(ui, ESCAPE);
                }
            }
            Phase::StopTeach => {
                if desk.get_running() || desk.get_busy() { return; }
                if desk.get_samples() < 12 || desk.get_trained() {
                    self.fail(ui, "sample_count"); return;
                }
                self.go(Phase::TrainButton);
            }
            Phase::TrainButton => {
                if desk.get_busy() || desk.get_confirming() { return; }
                if desk.get_error() || desk.get_page() != 2 || desk.get_running() || desk.get_paused()
                    || desk.get_samples() < 12 || desk.get_trained() || !desk.get_training_ready()
                { self.fail(ui, "training"); return; }
                if self.onboarding_enter(ui, focus, 3) { self.go(Phase::Training); }
            }
            Phase::Training => {
                if desk.get_trained() && !desk.get_busy()
                    && desk.get_status().to_string() == "Training complete."
                {
                    self.begin_language(ui, Phase::TrainingLanguage, None);
                } else if desk.get_error() { self.fail(ui, "training"); }
            }
            Phase::TrainingLanguage | Phase::ExportLanguage => {
                let result = self.language_check.as_mut().ok_or("language_state")
                    .and_then(|check| check.step(ui, &self.zip));
                match result {
                    Ok(false) => {}
                    Ok(true) => {
                        self.language_check = None;
                        if self.phase == Phase::TrainingLanguage {
                            self.go(Phase::OpenImitate);
                        } else {
                            self.finish(ui);
                        }
                    }
                    Err(code) => self.fail(ui, code),
                }
            }
            Phase::OpenImitate => {
                if desk.get_busy() || desk.get_confirming() { return; }
                if desk.get_error() || desk.get_page() != 2 || !desk.get_trained()
                    || desk.get_running() || desk.get_paused()
                { self.fail(ui, "imitate"); return; }
                if self.onboarding_enter(ui, focus, 4) { self.go(Phase::ImitatePage); }
            }
            Phase::ImitatePage => {
                if desk.get_page() != 3 || desk.get_busy() || !desk.get_trained() { return; }
                if self.mode == Mode::Teach {
                    if desk.get_confirming() { return; }
                    if desk.get_error() || desk.get_running() || desk.get_paused()
                    { self.fail(ui, "imitate"); return; }
                    if self.onboarding_enter(ui, focus, 5) { self.go(Phase::ImitateStart); }
                } else {
                    self.go(Phase::ImitateStart);
                    action(ui, "imitate", "");
                }
            }
            Phase::ImitateStart => {
                if desk.get_running() && !desk.get_paused() {
                    self.x = desk.get_player_x();
                    self.go(Phase::Imitating);
                }
            }
            Phase::Imitating => {
                if let Some(code) = imitation_interruption(self.mode, desk.get_running(), desk.get_paused(),
                    desk.get_imitation_supported(), desk.get_imitation_insufficient(), desk.get_imitation_conflicting())
                {
                    self.fail(ui, code);
                    return;
                }
                // The taught first direction is left. Require a real supported displacement.
                if desk.get_player_x() < self.x - 0.002 {
                    if desk.get_imitation_supported() <= 0 || desk.get_imitation_insufficient() < 0
                        || desk.get_imitation_conflicting() < 0 || desk.get_teach_pending()
                    { self.fail(ui, "imitation_feedback"); return; }
                    self.count = desk.get_imitation_supported();
                    self.go(Phase::StopImitate);
                    tap_key(ui, ESCAPE);
                }
            }
            Phase::StopImitate => {
                if desk.get_running() || desk.get_busy() { return; }
                if desk.get_imitation_supported() < self.count || self.count <= 0 || desk.get_teach_pending() {
                    self.fail(ui, "imitation_feedback"); return;
                }
                if self.mode == Mode::Replay { self.finish(ui); }
                else {
                    self.go(Phase::Workspace);
                    action(ui, "page", "5");
                }
            }
            Phase::Workspace => {
                if desk.get_page() != 5 || desk.get_busy() { return; }
                if !absent(&self.zip) { self.fail(ui, "export_exists"); return; }
                self.go(Phase::ExportPrompt);
                action(ui, "export", &path);
            }
            Phase::ExportPrompt => {
                if desk.get_confirming() {
                    if !absent(&self.zip) { self.fail(ui, "export_early"); return; }
                    if !export_prompt_matches(ui, &path) { self.fail(ui, "export"); return; }
                    self.go(Phase::CancelExport);
                    action(ui, "confirm", "no");
                } else if desk.get_error() { self.fail(ui, "export"); }
            }
            Phase::CancelExport => {
                if desk.get_confirming() || desk.get_busy() { return; }
                if !absent(&self.zip) { self.fail(ui, "cancel_wrote"); return; }
                if desk.get_error() || desk.get_page() != 5 || !matches!(desk.get_lang(), 0 | 1)
                    || !desk.get_trained()
                { self.fail(ui, "export"); return; }
                self.go(Phase::ExportAgain);
                action(ui, "export", &path);
            }
            Phase::ExportAgain => {
                if desk.get_confirming() {
                    if !absent(&self.zip) { self.fail(ui, "export_early"); return; }
                    if !export_prompt_matches(ui, &path) { self.fail(ui, "export"); return; }
                    self.go(Phase::Exporting);
                    action(ui, "confirm", "yes");
                } else if desk.get_error() { self.fail(ui, "export"); }
            }
            Phase::Exporting => {
                if desk.get_busy() { return; }
                // No second export confirmation is authorized by this journey.
                if desk.get_confirming() { self.fail(ui, "export"); return; }
                if desk.get_status().to_string() == "Local ZIP exported." {
                    match journey_zip_bytes(&self.zip) {
                        Ok(bytes) => self.begin_language(ui, Phase::ExportLanguage, Some(bytes)),
                        Err(code) => self.fail(ui, code),
                    }
                } else if desk.get_error() { self.fail(ui, "export"); }
            }
            Phase::LoadPrompt => {
                if !desk.get_consented() || desk.get_busy() { return; }
                if desk.get_trained() || plain_file(&self.zip) != Ok(true) {
                    self.fail(ui, "load_state"); return;
                }
                if desk.get_page() != 5 { action(ui, "page", "5"); return; }
                self.go(Phase::LoadRead);
                action(ui, "load", &path);
            }
            Phase::LoadRead => {
                if desk.get_trained() { self.fail(ui, "load_confirmation"); return; }
                if desk.get_confirming() {
                    if !matches!(desk.get_lang(), 0 | 1) || desk.get_page() != 5
                        || desk.get_prompt().to_string() != "Read the local ZIP for review?"
                        || desk.get_confirm_label().to_string() != "Confirm"
                        || desk.get_prompt_detail().to_string() != format!(
                            "Read and validate the local ZIP to show its contents for review. No model will be adopted at this stage.\n{path}")
                    { self.fail(ui, "load_confirmation"); return; }
                    self.go(Phase::LoadPreview);
                    action(ui, "confirm", "yes");
                } else if desk.get_error() { self.fail(ui, "load"); }
            }
            Phase::LoadPreview => {
                if desk.get_trained() { self.fail(ui, "load_confirmation"); return; }
                if desk.get_confirming() {
                    let detail = journey_zip_bytes(&self.zip).ok()
                        .and_then(|bytes| zip_preview_detail(ui, &path, &bytes));
                    let Some(detail) = detail else { self.fail(ui, "load_confirmation"); return; };
                    if !self.load_cancelled {
                        self.preview_detail = Some(detail);
                        self.go(Phase::LoadCancelled);
                        action(ui, "confirm", "no");
                    } else {
                        if self.preview_detail.as_ref() != Some(&detail) {
                            self.fail(ui, "load_confirmation"); return;
                        }
                        self.load_confirmed = true;
                        self.go(Phase::Loading);
                        action(ui, "confirm", "yes");
                    }
                } else if desk.get_error() { self.fail(ui, "load"); }
            }
            Phase::LoadCancelled => {
                if desk.get_trained() { self.fail(ui, "load_confirmation"); return; }
                if desk.get_confirming() || desk.get_busy() { return; }
                if desk.get_error() { self.fail(ui, "load"); return; }
                self.load_cancelled = true;
                self.go(Phase::LoadPrompt);
            }
            Phase::Loading => {
                if desk.get_confirming() { self.fail(ui, "load_confirmation"); return; }
                if desk.get_trained() && !self.load_confirmed {
                    self.fail(ui, "load_confirmation"); return;
                }
                if desk.get_trained() && !desk.get_busy() {
                    self.go(Phase::ImitatePage);
                    action(ui, "page", "3");
                } else if desk.get_error() { self.fail(ui, "load"); }
            }
            Phase::Exiting => {}
        }
    }
}

fn main() {
    let args: Vec<_> = std::env::args().skip(1).collect();
    if matches!(args.as_slice(), [arg] if arg == "editor") {
        let zip = match isolated_path() {
            Ok(path) => path,
            Err(code) => { eprintln!("SHADOWPLAYER_JOURNEY_FAILED {code}"); std::process::exit(1); }
        };
        editor_journey::run(zip);
        return;
    }
    if matches!(args.as_slice(), [arg] if arg == "video") {
        let zip = match isolated_path() {
            Ok(path) => path,
            Err(_) => { eprintln!("SHADOWPLAYER_JOURNEY_FAILED video_environment"); std::process::exit(1); }
        };
        video_journey::run(zip);
        return;
    }
    if matches!(args.as_slice(), [arg] if arg == "studio") {
        let zip = match isolated_path() {
            Ok(path) => path,
            Err(code) => { eprintln!("SHADOWPLAYER_JOURNEY_FAILED {code}"); std::process::exit(1); }
        };
        studio_journey::run(zip);
        return;
    }
    let mode = match args.as_slice() {
        [arg] if arg == "teach" => Mode::Teach,
        [arg] if arg == "replay" => Mode::Replay,
        _ => { eprintln!("SHADOWPLAYER_JOURNEY_FAILED arguments"); std::process::exit(1); }
    };
    let zip = match isolated_path() {
        Ok(path) => path,
        Err(code) => { eprintln!("SHADOWPLAYER_JOURNEY_FAILED {code}"); std::process::exit(1); }
    };
    if (mode == Mode::Teach && !absent(&zip))
        || (mode == Mode::Replay && plain_file(&zip) != Ok(true))
    {
        eprintln!("SHADOWPLAYER_JOURNEY_FAILED initial_file");
        std::process::exit(1);
    }

    // OpenAI-Codex_ZipJourneyAI: Check the local digest helper in the hosted probe.
    if mode == Mode::Replay && journey_sha256(b"abc") !=
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    { eprintln!("SHADOWPLAYER_JOURNEY_FAILED load_confirmation"); std::process::exit(1); }
    if mode == Mode::Teach {
        if let Err(code) = check_readiness_boundary() {
            eprintln!("SHADOWPLAYER_JOURNEY_FAILED {code}");
            std::process::exit(1);
        }
    }
    let journey = Rc::new(RefCell::new(Journey::new(mode, zip)));
    let timer = Rc::new(Timer::default());
    let hook_journey = Rc::clone(&journey);
    let hook_timer = Rc::clone(&timer);
    let focus = Rc::new(Cell::new(0));
    let result = shell::run_with_hook(false, move |ui: &DeskWindow| {
        // Keep focus callbacks independent of the borrowed journey state.
        let focus_callback = Rc::clone(&focus);
        ui.global::<Desk>().on_onboarding_focus(move |id, focused| {
            if !(1..=5).contains(&id) { return; }
            if focused { focus_callback.set(id); }
            else if focus_callback.get() == id { focus_callback.set(0); }
        });
        let weak_ui = ui.as_weak();
        let weak_timer = Rc::downgrade(&hook_timer);
        hook_timer.start(TimerMode::Repeated, Duration::from_millis(20), move || {
            let Some(ui) = weak_ui.upgrade() else {
                if let Some(timer) = weak_timer.upgrade() { timer.stop(); }
                return;
            };
            let mut journey = hook_journey.borrow_mut();
            journey.step(&ui, &focus);
            if journey.phase == Phase::Exiting {
                if let Some(timer) = weak_timer.upgrade() { timer.stop(); }
            }
        });
    });
    timer.stop();
    let journey = journey.borrow();
    if matches!(result, Ok(true)) && journey.completed && journey.failure.is_none() {
        println!("{}", if mode == Mode::Teach {
            "SHADOWPLAYER_JOURNEY_TEACH_OK"
        } else { "SHADOWPLAYER_JOURNEY_REPLAY_OK" });
    } else {
        eprintln!("SHADOWPLAYER_JOURNEY_FAILED {}", journey.failure.unwrap_or("shutdown"));
        std::process::exit(1);
    }
}

#[cfg(test)]
mod journey_interruption_tests {
    use super::{imitation_interruption, Mode};

    #[test]
    fn published_state_classifies_without_inferring_a_cause() {
        assert_eq!(imitation_interruption(Mode::Teach, true, false, 0, 0, 0), None);
        assert_eq!(imitation_interruption(Mode::Teach, true, true, 1, 0, 0), Some("imitate_paused"));
        assert_eq!(imitation_interruption(Mode::Teach, false, false, 0, 1, 1), Some("imitate_stopped_conflict"));
        assert_eq!(imitation_interruption(Mode::Teach, false, false, 0, 1, 0), Some("imitate_stopped_insufficient"));
        assert_eq!(imitation_interruption(Mode::Teach, false, false, 1, 1, 1), Some("imitate_stopped_supported"));
        assert_eq!(imitation_interruption(Mode::Teach, false, false, 0, 0, 0), Some("imitate_stopped"));
        assert_eq!(imitation_interruption(Mode::Replay, true, true, 0, 0, 0), Some("replay_imitate_paused"));
        assert_eq!(imitation_interruption(Mode::Replay, false, false, 0, 0, 1), Some("replay_imitate_stopped_conflict"));
        assert_eq!(imitation_interruption(Mode::Replay, false, false, 0, 1, 0), Some("replay_imitate_stopped_insufficient"));
        assert_eq!(imitation_interruption(Mode::Replay, false, false, 1, 0, 0), Some("replay_imitate_stopped_supported"));
        assert_eq!(imitation_interruption(Mode::Replay, false, false, 0, 0, 0), Some("replay_imitate_stopped"));
    }
}
