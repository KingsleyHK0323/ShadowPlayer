//! Hosted, isolated video journey. No product test hooks or external input.
//! OpenAI-Codex_SourceCode03
//! OpenAI-Codex_JourneyVideoFixV
//! OpenAI-Codex_EvidenceJourneyW
//! OpenAI-Codex_MomentJourneyX
//! OpenAI-Codex_SourceCode01
//! OpenAI-Codex_VideoJourneyAK
//! OpenAI-Codex_CacheJourneyAP
//! OpenAI-Codex_DuplicateJourneyAX
//! The fixture uses the production decoder's source fingerprint.

use super::{absent, action, checked_directory, plain_file, tap_key, Desk, DeskWindow, Studio};
use slint::{ComponentHandle, Model, Timer, TimerMode};
use std::cell::RefCell;
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::rc::Rc;
use std::time::{Duration, Instant};

type VideoResult<T> = Result<T, &'static str>;

fn pin(text: Option<&str>) -> VideoResult<[u8; 32]> {
    let text = text.ok_or("video_tools")?;
    if text.len() != 64 || !text.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)) {
        return Err("video_tools");
    }
    let mut result = [0u8; 32];
    for (out, pair) in result.iter_mut().zip(text.as_bytes().chunks_exact(2)) {
        *out = u8::from_str_radix(std::str::from_utf8(pair).map_err(|_| "video_tools")?, 16)
            .map_err(|_| "video_tools")?;
    }
    Ok(result)
}

// The decoder verifies file identity and local-path safety. The hosted Python
// fixture checks the installed tool digests before and after this phase.
fn bounded_file(path: &Path, limit: u64) -> VideoResult<()> {
    if !checked_directory(path.parent().ok_or("video_fixture")?) || plain_file(path) != Ok(true) {
        return Err("video_fixture");
    }
    let metadata = fs::symlink_metadata(path).map_err(|_| "video_fixture")?;
    if !metadata.is_file() || metadata.len() == 0 || metadata.len() > limit {
        return Err("video_fixture");
    }
    Ok(())
}

fn fixture_digest(path: &Path) -> VideoResult<[u8; 32]> {
    bounded_file(path, 1_048_576)?;
    let digest = super::video_decoder::fingerprint_source(path, Duration::from_secs(30))
        .map_err(|_| "video_fixture")?;
    bounded_file(path, 1_048_576)?;
    Ok(digest)
}

fn hosted() -> bool {
    std::env::var_os("GITHUB_ACTIONS").as_deref() == Some(std::ffi::OsStr::new("true"))
        && std::env::var_os("RUNNER_ENVIRONMENT").as_deref() == Some(std::ffi::OsStr::new("github-hosted"))
        && std::env::var_os("RUNNER_OS").as_deref()
            == Some(std::ffi::OsStr::new(if cfg!(windows) { "Windows" } else { "Linux" }))
}

// Python prepares and verifies this fixture before the hosted video phase.
// Accept only the fixed isolated home and installed-tool copies. Never create
// or overwrite media here; the production decoder verifies the tools again.
fn fixture(home: &Path) -> VideoResult<(PathBuf, [u8; 32])> {
    if !hosted() || !checked_directory(home) { return Err("video_environment"); }
    let allowed = ["tmp", "appdata", "localappdata", "config", "cache", "data",
        "state", "runtime", "studio", "journey.zip", "synthetic.mp4"];
    let mut count = 0usize;
    for entry in fs::read_dir(home).map_err(|_| "video_environment")? {
        let entry = entry.map_err(|_| "video_environment")?;
        count += 1;
        if count > allowed.len() || !entry.file_name().to_str()
            .is_some_and(|name| allowed.contains(&name)) { return Err("video_environment"); }
    }
    if !checked_directory(&home.join("studio")) || plain_file(&home.join("journey.zip")) != Ok(true) {
        return Err("video_environment");
    }
    let output = home.join("synthetic.mp4");
    if plain_file(&output) != Ok(true) { return Err("video_fixture"); }
    let bundle = home.parent().ok_or("video_tools")?.join("bundle");
    let exe = std::env::current_exe().map_err(|_| "video_tools")?;
    if exe.parent() != Some(bundle.as_path()) { return Err("video_tools"); }
    let tools = bundle.join("VideoTools");
    if !checked_directory(&tools) { return Err("video_tools"); }
    let suffix = if cfg!(windows) { ".exe" } else { "" };
    let encoder = tools.join(format!("ffmpeg{suffix}"));
    let probe = tools.join(format!("ffprobe{suffix}"));
    pin(option_env!("SHADOWPLAYER_FFMPEG_SHA256"))?;
    pin(option_env!("SHADOWPLAYER_FFPROBE_SHA256"))?;
    bounded_file(&encoder, 512 * 1024 * 1024).map_err(|_| "video_tools")?;
    bounded_file(&probe, 512 * 1024 * 1024).map_err(|_| "video_tools")?;
    let digest = fixture_digest(&output)?;
    Ok((output, digest))
}

const GAME: &str = "Journey synthetic game";
const ENTRY: &str = "Journey manual entry";
const ALTERNATE: &str = "Journey corrected entry";
const DUPLICATE_NOTICE: &str = "This annotation already exists. Select it to make a correction.";

fn id(value: &str) -> bool {
    value.len() == 32 && value.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Stage {
    Profile, Consent, Page, Root, GameTab, SelectGame, VideoTab, ClipDraft, Clip,
    NewAlt, AltName, AltReview, AltSaved,
    MaskDraft, Mask, AreaDraft, AreaReview, AreaReady, Analyze, LabelZeroDraft,
    LabelZero, LabelHalfDraft, LabelHalf, DuplicateDraft, DuplicateRefused, ReviewPick, ReviewClear, ReviewRepick, CorrectionDraft,
    Corrected, ConfirmPick, Confirmed, RejectPick, Rejected, RejectInspect, RejectClear,
    OriginalPick, OriginalConfirmed, RestorePick, RestoreDraft, Restored, RestoreConfirmPick, RestoreConfirmed,
    ExportDraft, Exported, CachePreview, CacheSelect, CacheReview, CacheCancel, CacheReopen, CacheConfirmKey, CacheConfirmed,
    Return, Reload, ReloadSelect, Exit, Done,
}
#[derive(Clone, Copy)]
enum GuardFailure { Error, Authorized, Running, Preview, Page }
impl Stage {
    fn guard_code(self, failure: GuardFailure) -> &'static str {
        match (self, failure) {
            (Self::Return, GuardFailure::Error) => "video_return_error",
            (Self::Return, GuardFailure::Authorized) => "video_return_authorized",
            (Self::Return, GuardFailure::Running) => "video_return_running",
            (Self::Return, GuardFailure::Preview) => "video_return_preview",
            (Self::Return, GuardFailure::Page) => "video_return_page",
            (Self::Reload, GuardFailure::Error) => "video_reload_error",
            (Self::Reload, GuardFailure::Authorized) => "video_reload_authorized",
            (Self::Reload, GuardFailure::Running) => "video_reload_running",
            (Self::Reload, GuardFailure::Preview) => "video_reload_preview",
            (Self::Reload, GuardFailure::Page) => "video_reload_page",
            (Self::ReloadSelect, GuardFailure::Error) => "video_reload_select_error",
            (Self::ReloadSelect, GuardFailure::Authorized) => "video_reload_select_authorized",
            (Self::ReloadSelect, GuardFailure::Running) => "video_reload_select_running",
            (Self::ReloadSelect, GuardFailure::Preview) => "video_reload_select_preview",
            (Self::ReloadSelect, GuardFailure::Page) => "video_reload_select_page",
            _ => self.code(),
        }
    }
    fn timeout_code(self, ready: bool, tab: i32, verified: bool, game_selected: bool, clip_index: i32) -> &'static str {
        match self {
            Self::ExportDraft => "video_export_draft_timeout",
            Self::Exported => "video_export_wait_timeout",
            Self::Return => "video_return_timeout",
            Self::Reload if !ready => "video_reload_busy_timeout",
            Self::Reload if tab != 2 => "video_reload_tab_timeout",
            Self::Reload if !verified => "video_reload_verify_timeout",
            Self::Reload if !game_selected => "video_reload_game_timeout",
            Self::Reload => "video_reload_wait",
            Self::ReloadSelect if !ready => "video_reload_select_busy_timeout",
            Self::ReloadSelect if clip_index != 0 => "video_reload_select_timeout",
            Self::ReloadSelect => "video_reload_select",
            _ => self.code(),
        }
    }
    fn code(self) -> &'static str {
        match self {
            Self::Profile | Self::Consent => "video_profile",
            Self::Page | Self::Root => "video_root",
            Self::GameTab => "video_game",
            Self::SelectGame | Self::NewAlt | Self::AltName | Self::AltReview | Self::AltSaved => "video_entry",
            Self::VideoTab => "video_select",
            Self::ClipDraft | Self::Clip => "video_clip",
            Self::MaskDraft | Self::Mask => "video_mask",
            Self::AreaDraft | Self::AreaReview | Self::AreaReady => "video_scope",
            Self::Analyze | Self::LabelZeroDraft | Self::LabelZero
                | Self::LabelHalfDraft | Self::LabelHalf | Self::DuplicateDraft | Self::DuplicateRefused
                | Self::ReviewPick | Self::ReviewClear
                | Self::ReviewRepick | Self::CorrectionDraft | Self::Corrected | Self::ConfirmPick
                | Self::Confirmed | Self::RejectPick | Self::Rejected | Self::RejectInspect
                | Self::RejectClear | Self::OriginalPick | Self::OriginalConfirmed | Self::RestorePick
                | Self::RestoreDraft | Self::Restored | Self::RestoreConfirmPick | Self::RestoreConfirmed => "video_analyze",
            Self::ExportDraft => "video_export_draft",
            Self::Exported => "video_export_wait",
            Self::CachePreview => "video_cache_preview",
            Self::CacheSelect => "video_cache_select",
            Self::CacheReview => "video_cache_review",
            Self::CacheCancel => "video_cache_cancel",
            Self::CacheReopen => "video_cache_reopen",
            Self::CacheConfirmKey => "video_cache_confirmed",
            Self::CacheConfirmed => "video_cache_confirmed",
            Self::Return => "video_return",
            Self::Reload => "video_reload_wait",
            Self::ReloadSelect => "video_reload_select",
            Self::Exit | Self::Done => "video_exit",
        }
    }
}

struct Probe {
    stage: Stage,
    started: Instant,
    entered: Instant,
    root: PathBuf,
    clip: PathBuf,
    digest: [u8; 32],
    clip_id: String,
    game: String,
    entry: String,
    alternate: String,
    knowledge: Vec<Vec<String>>,
    observations: Vec<(String, String, String)>,
    duplicate_draft: Vec<String>,
    cache_draft: Vec<String>,
    cache_moments: Vec<(String, String, String)>,
    cache_export: Vec<u8>,
    cache_token: String,
    failure: Option<&'static str>,
    completed: bool,
}

// Compare only this hosted fixture's bounded export and the visible editor values.
fn export_bytes(path: &Path) -> Option<Vec<u8>> {
    const LIMIT: u64 = 32 * 1024 * 1024 + 65_536;
    bounded_file(path, LIMIT).ok()?;
    let size = fs::symlink_metadata(path).ok()?.len();
    let mut bytes = Vec::new();
    fs::File::open(path).ok()?.take(LIMIT + 1).read_to_end(&mut bytes).ok()?;
    bounded_file(path, LIMIT).ok()?;
    (bytes.len() as u64 == size && size <= LIMIT).then_some(bytes)
}

fn cache_draft(ui: &DeskWindow) -> Vec<String> {
    let s = ui.global::<Studio>();
    [
        s.get_v_video_path().to_string(),
        s.get_v_clip_start().to_string(),
        s.get_v_clip_end().to_string(),
        s.get_v_region_left().to_string(),
        s.get_v_region_top().to_string(),
        s.get_v_region_right().to_string(),
        s.get_v_region_bottom().to_string(),
        s.get_v_mask_left().to_string(),
        s.get_v_mask_top().to_string(),
        s.get_v_mask_right().to_string(),
        s.get_v_mask_bottom().to_string(),
        s.get_v_annotation_time().to_string(),
        s.get_v_annotation_input_time().to_string(),
        s.get_v_annotation_label().to_string(),
        s.get_v_annotation_value().to_string(),
        s.get_v_configuration_name().to_string(),
        s.get_v_configuration_value().to_string(),
        s.get_v_catalog_query().to_string(),
        s.get_v_sync_source_clip().to_string(),
        s.get_v_sync_target_clip().to_string(),
        s.get_v_sync_source_time().to_string(),
        s.get_v_sync_target_time().to_string(),
        s.get_v_transfer_path().to_string(),
        s.get_v_binding_label().to_string(),
        s.get_v_object_label().to_string(),
        s.get_v_card_label().to_string(),
        s.get_v_binding_index().to_string(),
        s.get_v_object_index().to_string(),
        s.get_v_card_index().to_string(),
    ].into_iter().collect()
}

fn cache_moments(ui: &DeskWindow) -> Option<Vec<(String, String, String)>> {
    let rows = ui.global::<Studio>().get_v_moments();
    if rows.row_count() != 2 { return None; }
    (0..2).map(|i| {
        let r = rows.row_data(i)?;
        Some((r.title.to_string(), r.detail.to_string(), r.status.to_string()))
    }).collect()
}

fn knowledge_rows(ui: &DeskWindow) -> Option<Vec<Vec<String>>> {
    let studio = ui.global::<Studio>();
    let mut result = Vec::new();
    for rows in [studio.get_k_rows(), studio.get_k_steps()] {
        if rows.row_count() > 100 { return None; }
        result.push(vec![rows.row_count().to_string()]);
        for i in 0..rows.row_count() {
            let r = rows.row_data(i)?;
            result.push([r.id, r.title, r.detail, r.origin, r.version, r.cost, r.effect,
                r.trigger, r.profile, r.combination, r.duration, r.device, r.conflict_id,
                r.conflict_text].iter().map(ToString::to_string).collect());
        }
    }
    Some(result)
}

fn observations(ui: &DeskWindow, entry: &str) -> Option<Vec<(String, String, String)>> {
    let rows = ui.global::<Studio>().get_v_observations();
    if rows.row_count() != 2 { return None; }
    let mut result = Vec::new();
    for i in 0..2 {
        let row = rows.row_data(i)?;
        let detail = row.detail.to_string();
        let expected = format!("{} ms · {entry}", if i == 0 { 0 } else { 500 });
        if !id(row.title.as_str()) || detail != expected || row.status.as_str() != "Confirmed" { return None; }
        result.push((row.title.to_string(), detail, row.status.to_string()));
    }
    if result[0].0 == result[1].0 { return None; }
    Some(result)
}

// Parse the English projection emitted by studio_video_view::Moment::row.
// OpenAI-Codex_SceneCueHostZ
// Parse the complete English detail. Local estimates are optional and never trusted as input.
fn moment_change(detail: &str, at: u64, size: (u32, u32)) -> Option<u16> {
    fn unsigned(s: &str) -> Option<u64> {
        let n = s.parse::<u64>().ok()?;
        (n.to_string() == s).then_some(n)
    }
    fn signed(s: &str) -> Option<i32> {
        let n = s.parse::<i32>().ok()?;
        (format!("{n:+}") == s && (-65535..=65535).contains(&n)).then_some(n)
    }
    let (base, local) = match detail.split_once(" · Central region ") {
        Some((base, suffix)) => (base, Some(suffix)),
        None => (detail, None),
    };
    let (change, movement) = base.strip_prefix("Image change: ")?.split_once(" / 1000 · ")?;
    let value = u16::try_from(unsigned(change)?).ok()?;
    if value > 1000 { return None; }
    if movement != "Image-wide displacement cannot be estimated" {
        let (horizontal, vertical) = movement.split_once(" · ")?;
        signed(horizontal.strip_prefix("Estimated image-wide horizontal displacement: ")?
            .strip_suffix(" pixels")?)?;
        signed(vertical.strip_prefix("Estimated image-wide vertical displacement: ")?
            .strip_suffix(" pixels")?)?;
    }
    if let Some(local) = local {
        if local == "cannot be confirmed" {
            if at == 0 { return None; }
        } else {
            let (times, rest) = local.strip_prefix("estimate ")?.split_once(" ms · ")?;
            let (start, end) = times.split_once('→')?;
            let (start, end) = (unsigned(start)?, unsigned(end)?);
            if end != at || start >= end || end - start > 250 || size.0 < 64 || size.1 < 64 {
                return None;
            }
            let (x, rest) = rest.strip_prefix("Horizontal: ")?.split_once(" pixels · Vertical: ")?;
            let (y, change) = rest.split_once(" pixels · Image change: ")?;
            let (x, y) = (signed(x)?, signed(y)?);
            let change = unsigned(change.strip_suffix(" / 1000")?)?;
            let (cw, ch) = (size.0 / 16, size.1 / 16);
            if (x == 0 && y == 0) || x.unsigned_abs() > cw.checked_mul(2)?
                || y.unsigned_abs() > ch.checked_mul(2)? || x.unsigned_abs() % cw != 0
                || y.unsigned_abs() % ch != 0 || !(1..=1000).contains(&change) { return None; }
        }
    }
    Some(value)
}

// Select only the actual retained moments exposed by the current grant.
fn moment_index(ui: &DeskWindow, at: &str) -> Option<usize> {
    let s = ui.global::<Studio>();
    let rows = s.get_v_moments();
    if rows.row_count() != 2 || s.get_v_observation_index() != -1 { return None; }
    let mut selected = None;
    for (i, expected) in ["0", "500"].iter().enumerate() {
        let row = rows.row_data(i)?;
        let change = moment_change(row.detail.as_str(), expected.parse().ok()?, (64, 48))?;
        if row.title.as_str() != *expected || row.status.as_str() != "Annotation window: 0–999 ms"
            || (i == 0 && (change != 0 || row.detail.as_str()
                != "Image change: 0 / 1000 · Image-wide displacement cannot be estimated"))
            || (i == 1 && (change == 0 || !row.detail.as_str().ends_with(" · Central region cannot be confirmed"))) { return None; }
        if *expected == at { selected = Some(i); }
    }
    selected
}

impl Probe {
    fn go(&mut self, stage: Stage) { self.stage = stage; self.entered = Instant::now(); }
    fn fail(&mut self, code: &'static str) {
        self.failure = Some(code);
        self.go(Stage::Done);
        let _ = slint::quit_event_loop();
    }
    fn clip_matches(&self, ui: &DeskWindow) -> bool {
        let studio = ui.global::<Studio>();
        let clips = studio.get_v_clips();
        let storage = studio.get_v_storage_items();
        clips.row_count() == 1 && storage.row_count() == 1 && studio.get_v_clip_index() == 0
            && clips.row_data(0).is_some_and(|r| Path::new(r.path.as_str()) == self.clip.as_path()
                && r.start.as_str() == "0" && r.end.as_str() == "1000")
            && storage.row_data(0).is_some_and(|r| id(r.title.as_str())
                && (self.clip_id.is_empty() || r.title.as_str() == self.clip_id)
                && pin(Some(r.clip_sha256.as_str())) == Ok(self.digest)
                && Path::new(r.path.as_str()) == self.clip.as_path())
    }
    fn mask_matches(&self, ui: &DeskWindow) -> bool {
        let rows = ui.global::<Studio>().get_v_masks();
        rows.row_count() == 1 && rows.row_data(0).is_some_and(|r| r.detail.as_str() == "0, 0, 8, 8")
    }
    // Recheck the selected manual label and the exact authorized clip before each save.
    fn annotation_matches(&self, ui: &DeskWindow, target: &str, name: &str) -> bool {
        let s = ui.global::<Studio>();
        let catalog = s.get_v_catalog();
        self.clip_matches(ui) && self.mask_matches(ui) && s.get_v_region_authorized()
            && s.get_v_region_summary().as_str() == "0, 0, 64, 48"
            && s.get_v_can_compose() && s.get_v_binding_index() == -1 && s.get_v_card_index() == -1
            && s.get_v_object_label().as_str() == name && s.get_v_catalog_query().is_empty()
            && s.get_v_annotation_label().is_empty() && s.get_v_annotation_value().is_empty()
            && usize::try_from(s.get_v_object_index()).ok().and_then(|i| catalog.row_data(i))
                .is_some_and(|r| r.status.as_str() == "object_id"
                    && r.detail.as_str() == target && r.title.as_str() == name)
    }
    // A selection is valid only while the exact visible row and its readable details agree.
    fn picked(&self, ui: &DeskWindow, index: usize, target: &str, name: &str) -> bool {
        let s = ui.global::<Studio>();
        let rows = s.get_v_observations();
        let detail = s.get_v_evidence_description();
        s.get_v_observation_index() == index as i32 && s.get_v_can_confirm() && s.get_v_can_correct()
            && rows.row_count() == 2 && rows.row_data(index).is_some_and(|r|
                self.observations.get(index).is_some_and(|old| r.title.as_str() == old.0))
            && detail.contains(target) && detail.contains(name)
    }
    // The signed offset must remain visible after correction and subsequent review.
    fn picked_offset(&self, ui: &DeskWindow, index: usize, target: &str, name: &str, offset: &str) -> bool {
        self.picked(ui, index, target, name)
            && ui.global::<Studio>().get_v_evidence_description().as_str().split_whitespace()
                .any(|part| part.trim_matches(|c: char| matches!(c, ',' | ';' | ':' | '(' | ')')) == offset)
    }
    fn reviewed_rows(&self, ui: &DeskWindow, status: &str) -> bool {
        let rows = ui.global::<Studio>().get_v_observations();
        rows.row_count() == 2 && self.observations.len() == 2
            && rows.row_data(0).is_some_and(|r| r.title.as_str() == self.observations[0].0
                && r.detail.as_str() == format!("0 ms · {}", self.alternate) && r.status.as_str() == status)
            && rows.row_data(1).is_some_and(|r| r.title.as_str() == self.observations[1].0
                && r.detail.as_str() == format!("500 ms · {}", self.entry) && r.status.as_str() == "Confirmed")
    }
    fn restored_rows(&self, ui: &DeskWindow, status: &str) -> bool {
        let rows = ui.global::<Studio>().get_v_observations();
        rows.row_count() == 2 && self.observations.len() == 2
            && rows.row_data(0).is_some_and(|r| r.title.as_str() == self.observations[0].0
                && r.detail.as_str() == format!("0 ms · {}", self.entry) && r.status.as_str() == status)
            && rows.row_data(1).is_some_and(|r| r.title.as_str() == self.observations[1].0
                && r.detail.as_str() == format!("500 ms · {}", self.entry) && r.status.as_str() == "Confirmed")
    }
    // OpenAI-Codex_DuplicateJourneyAX: Recheck the live scope and the untouched manual draft.
    fn duplicate_matches(&self, ui: &DeskWindow) -> bool {
        let desk = ui.global::<Desk>();
        let s = ui.global::<Studio>();
        desk.get_page() == 5 && desk.get_root_index() >= 0 && desk.get_roots().row_count() == 1
            && Path::new(desk.get_workspace_path().as_str()) == self.root
            && s.get_tab() == 2 && s.get_k_game_id().as_str() == self.game
            && s.get_v_draft_owner().as_str() == self.game && s.get_v_game_selected()
            && s.get_v_verified() && s.get_v_can_edit()
            && self.annotation_matches(ui, &self.entry, ENTRY)
            && s.get_v_observation_index() == -1 && s.get_v_evidence_description().is_empty()
            && !s.get_v_can_confirm() && !s.get_v_can_correct()
            && s.get_v_annotation_time().as_str() == "0" && s.get_v_annotation_input_time().is_empty()
            && observations(ui, &self.entry).as_ref() == Some(&self.observations)
    }

    fn cache_data_matches(&self, ui: &DeskWindow) -> bool {
        let s = ui.global::<Studio>();
        s.get_k_game_id().as_str() == self.game && self.clip_matches(ui) && self.mask_matches(ui)
            && observations(ui, &self.entry).as_ref() == Some(&self.observations)
            && cache_draft(ui) == self.cache_draft
            && fixture_digest(&self.clip) == Ok(self.digest)
            && export_bytes(&self.root.join("journey.spvideo")).as_ref() == Some(&self.cache_export)
    }

    fn cache_live_matches(&self, ui: &DeskWindow) -> bool {
        let s = ui.global::<Studio>();
        self.cache_data_matches(ui) && s.get_v_region_authorized()
            && s.get_v_region_summary().as_str() == "0, 0, 64, 48"
            && cache_moments(ui).as_ref() == Some(&self.cache_moments)
            && s.get_v_observation_index() == -1 && s.get_v_has_preview()
            && s.get_v_time_label().as_str() == "500 ms"
    }

    fn cache_review_matches(&self, ui: &DeskWindow) -> Option<String> {
        let s = ui.global::<Studio>();
        let token = s.get_v_review_token().to_string();
        let row = s.get_v_storage_items().row_data(0)?;
        let bytes = row.size.as_str().parse::<u64>().ok()?;
        let sha: String = self.digest.iter().map(|b| format!("{b:02x}")).collect();
        let expected = format!("Clear in-memory cache\nConfirmation stage: 1\nSource path: {}\nSHA-256: {sha}\nBytes: {bytes}\nReferences: 1\nThis only clears session memory. It does not free disk space or delete the original video.", self.clip.to_str()?);
        // OpenAI-Codex_CacheJourneyAP: Check the exposed prerequisites of Slint review-valid.
        let desk = ui.global::<Desk>();
        (desk.get_page() == 5 && !desk.get_confirming() && s.get_tab() == 2 && s.get_v_verified()
            && s.get_v_game_selected() && s.get_v_draft_owner().as_str() == self.game
            && !s.get_v_can_discard_draft() && !s.get_v_busy() && !s.get_m_reviewing()
            && !s.get_r_reviewing() && s.get_r_token().is_empty() && !s.get_v_recovery_manual()
            && s.get_v_recovery_id().is_empty() && s.get_v_recovery_state().is_empty()
            && self.cache_live_matches(ui) && s.get_v_storage_index() == 0 && row.title.as_str() == self.clip_id
            && row.path.as_str() == self.clip.to_str()? && row.clip_sha256.as_str() == sha
            && bytes > 0 && fs::symlink_metadata(&self.clip).ok()?.len() == bytes && row.size.as_str() == bytes.to_string() && row.references.as_str() == "1"
            && s.get_v_review_stage() == 1 && s.get_v_review_kind().as_str() == "clear_cache"
            && s.get_v_review_path().as_str() == self.clip.to_str()?
            && s.get_v_review_detail().as_str() == expected && id(&token)).then_some(token)
    }

    fn step(&mut self, ui: &DeskWindow) {
        if self.stage == Stage::Done { return; }
        if self.started.elapsed() > Duration::from_secs(360) || self.entered.elapsed() > Duration::from_secs(90) {
            let s = ui.global::<Studio>();
            let ready = !ui.global::<Desk>().get_busy() && !ui.global::<Desk>().get_confirming()
                && !s.get_k_busy() && !s.get_v_busy();
            self.fail(self.stage.timeout_code(ready, s.get_tab(), s.get_v_verified(),
                s.get_v_game_selected(), s.get_v_clip_index())); return;
        }
        let desk = ui.global::<Desk>();
        let studio = ui.global::<Studio>();
        let guard = if desk.get_error() { Some(GuardFailure::Error) }
            else if desk.get_authorized() { Some(GuardFailure::Authorized) }
            else if desk.get_running() { Some(GuardFailure::Running) }
            else if studio.get_v_has_preview() && !matches!(self.stage, Stage::CachePreview | Stage::CacheSelect
                | Stage::CacheReview | Stage::CacheCancel | Stage::CacheReopen | Stage::CacheConfirmKey | Stage::CacheConfirmed)
            { Some(GuardFailure::Preview) } else { None };
        if let Some(reason) = guard { self.fail(self.stage.guard_code(reason)); return; }
        if !matches!(self.stage, Stage::Profile | Stage::Consent | Stage::Page) && desk.get_page() != 5 {
            self.fail(self.stage.guard_code(GuardFailure::Page)); return;
        }
        let ready = !desk.get_busy() && !desk.get_confirming() && !studio.get_k_busy() && !studio.get_v_busy();
        match self.stage {
            Stage::Profile => {
                if !desk.get_profile_ready() || !ready { return; }
                if desk.get_consented() || desk.get_reset_required() || desk.get_trained()
                    || desk.get_samples() != 0 || desk.get_remember_preferences() || desk.get_check_updates()
                    || desk.get_root_index() != -1 || desk.get_roots().row_count() != 0
                { self.fail("video_profile"); return; }
                self.go(Stage::Consent);
                action(ui, "accept", r#"{"remember":false,"lang":0}"#);
            }
            Stage::Consent => {
                if !ready || !desk.get_consented() { return; }
                if desk.get_remember_preferences() || desk.get_check_updates() { self.fail("video_profile"); return; }
                self.go(Stage::Page); action(ui, "page", "5");
            }
            Stage::Page => {
                if !ready || desk.get_page() != 5 { return; }
                if desk.get_dirty() || desk.get_record_dirty() { self.fail("video_root"); return; }
                let Some(root) = self.root.to_str().map(str::to_owned) else { self.fail("video_root"); return; };
                self.go(Stage::Root); action(ui, "root-open", &root);
            }
            Stage::Root => {
                if !ready || desk.get_root_index() < 0 { return; }
                if Path::new(desk.get_workspace_path().as_str()) != self.root || !checked_directory(&self.root)
                    || desk.get_roots().row_count() != 1 { self.fail("video_root"); return; }
                self.go(Stage::GameTab); action(ui, "studio-tab", "1");
            }
            Stage::GameTab => {
                if !ready || studio.get_tab() != 1 { return; }
                let games = studio.get_k_games();
                if games.row_count() == 0 { return; }
                let Some(game) = games.row_data(0).filter(|g| games.row_count() == 1 && g.title.as_str() == GAME
                    && id(g.id.as_str())) else { self.fail("video_game"); return; };
                self.game = game.id.to_string();
                self.go(Stage::SelectGame); action(ui, "knowledge-game", &self.game);
            }
            Stage::SelectGame => {
                if !ready || studio.get_k_game_id().as_str() != self.game { return; }
                let rows = studio.get_k_rows();
                let Some(row) = rows.row_data(0).filter(|r| rows.row_count() == 1
                    && r.title.as_str() == ENTRY && !r.id.is_empty()) else { return; };
                self.entry = row.id.to_string();
                self.go(Stage::NewAlt); action(ui, "knowledge-new", "");
            }
            Stage::NewAlt => {
                if !ready || !studio.get_k_editing() { return; }
                let fields = studio.get_k_fields();
                if fields.row_count() > 100 || !(0..fields.row_count()).any(|i| fields.row_data(i)
                    .is_some_and(|f| f.id.as_str() == "name" && !f.readonly)) {
                    self.fail("video_entry"); return;
                }
                self.go(Stage::AltName); action(ui, "field-name", ALTERNATE);
            }
            Stage::AltName => {
                if !ready || !studio.get_k_can_save() { return; }
                let fields = studio.get_k_fields();
                if fields.row_count() > 100 || !(0..fields.row_count()).any(|i| fields.row_data(i)
                    .is_some_and(|f| f.id.as_str() == "name" && f.value.as_str() == ALTERNATE)) {
                    self.fail("video_entry"); return;
                }
                self.go(Stage::AltReview); action(ui, "knowledge-save", "");
            }
            Stage::AltReview => {
                if !ready || !studio.get_k_reviewing() || !studio.get_k_can_confirm() { return; }
                let token = studio.get_k_review_id().to_string();
                if token.is_empty() { self.fail("video_entry"); return; }
                self.go(Stage::AltSaved); action(ui, "knowledge-confirm", &token);
            }
            Stage::AltSaved => {
                if !ready || studio.get_k_reviewing() || studio.get_k_editing() { return; }
                let rows = studio.get_k_rows();
                if studio.get_k_game_id().as_str() != self.game || rows.row_count() != 2 {
                    self.fail("video_entry"); return;
                }
                let mut alternate = None;
                let mut original = false;
                for i in 0..rows.row_count() {
                    let Some(row) = rows.row_data(i) else { self.fail("video_entry"); return; };
                    if row.id.as_str() == self.entry && row.title.as_str() == ENTRY { original = true; }
                    else if row.title.as_str() == ALTERNATE && id(row.id.as_str()) && alternate.is_none() {
                        alternate = Some(row.id.to_string());
                    } else { self.fail("video_entry"); return; }
                }
                let Some(alternate) = alternate.filter(|a| original && *a != self.entry) else {
                    self.fail("video_entry"); return;
                };
                self.alternate = alternate;
                let Some(snapshot) = knowledge_rows(ui) else { self.fail("video_entry"); return; };
                self.knowledge = snapshot;
                self.go(Stage::VideoTab); action(ui, "studio-tab", "2");
            }
            Stage::VideoTab => {
                if !ready || studio.get_tab() != 2 || !studio.get_v_game_selected() || !studio.get_v_verified() { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_v_clips().row_count() != 0
                    || studio.get_v_region_authorized() || studio.get_v_has_preview()
                { self.fail("video_select"); return; }
                let Some(path) = self.clip.to_str() else { self.fail("video_fixture"); return; };
                studio.set_v_video_path(path.into()); studio.set_v_clip_start("0".into()); studio.set_v_clip_end("1000".into());
                self.go(Stage::ClipDraft); action(ui, "video-draft-changed", "");
            }
            Stage::ClipDraft => {
                if !ready { return; }
                if Path::new(studio.get_v_video_path().as_str()) != self.clip
                    || studio.get_v_clip_start().as_str() != "0" || studio.get_v_clip_end().as_str() != "1000"
                { self.fail("video_clip"); return; }
                self.go(Stage::Clip); action(ui, "video-add-clip", "");
            }
            Stage::Clip => {
                if !ready || !studio.get_v_verified() || !self.clip_matches(ui) { return; }
                let Some(row) = studio.get_v_storage_items().row_data(0) else { self.fail("video_clip"); return; };
                self.clip_id = row.title.to_string();
                studio.set_v_mask_left("0".into()); studio.set_v_mask_top("0".into());
                studio.set_v_mask_right("8".into()); studio.set_v_mask_bottom("8".into());
                self.go(Stage::MaskDraft); action(ui, "video-draft-changed", "");
            }
            Stage::MaskDraft => {
                if !ready { return; }
                self.go(Stage::Mask); action(ui, "video-add-mask", "");
            }
            Stage::Mask => {
                if !ready || !studio.get_v_verified() || !self.mask_matches(ui) { return; }
                if !self.clip_matches(ui) || !studio.get_v_mask_left().is_empty()
                    || !studio.get_v_mask_top().is_empty() || !studio.get_v_mask_right().is_empty()
                    || !studio.get_v_mask_bottom().is_empty() { self.fail("video_mask"); return; }
                studio.set_v_region_left("0".into()); studio.set_v_region_top("0".into());
                studio.set_v_region_right("64".into()); studio.set_v_region_bottom("48".into());
                self.go(Stage::AreaDraft); action(ui, "video-draft-changed", "");
            }
            Stage::AreaDraft => {
                if !ready { return; }
                self.go(Stage::AreaReview); action(ui, "video-review-area", "");
            }
            Stage::AreaReview => {
                if !ready || studio.get_v_review_stage() == 0 { return; }
                let token = studio.get_v_review_token().to_string();
                if studio.get_v_region_authorized() || !self.clip_matches(ui) || !self.mask_matches(ui)
                    || studio.get_v_review_stage() != 1 || studio.get_v_review_kind().as_str() != "area" || !id(&token)
                { self.fail("video_scope"); return; }
                self.go(Stage::AreaReady); action(ui, "video-confirm-review", &token);
            }
            Stage::AreaReady => {
                if !ready || !studio.get_v_region_authorized() || !studio.get_v_can_analyze() { return; }
                if !self.clip_matches(ui) || !self.mask_matches(ui)
                    || studio.get_v_region_summary().as_str() != "0, 0, 64, 48" { self.fail("video_scope"); return; }
                self.go(Stage::Analyze); action(ui, "video-analyze", "");
            }
            Stage::Analyze => {
                if !ready || studio.get_v_status().as_str() != "Processed 2 frames; retained 2 representative frames." { return; }
                if !studio.get_v_region_authorized() || !self.clip_matches(ui) || !self.mask_matches(ui)
                    || studio.get_v_region_summary().as_str() != "0, 0, 64, 48" { self.fail("video_analyze"); return; }
                let catalog = studio.get_v_catalog();
                if catalog.row_count() > 100 || !studio.get_v_catalog_query().is_empty()
                    || studio.get_v_binding_index() != -1 || studio.get_v_card_index() != -1
                { self.fail("video_entry"); return; }
                let mut matches = (0..catalog.row_count()).filter(|&i| catalog.row_data(i).is_some_and(|r|
                    r.status.as_str() == "object_id" && r.detail.as_str() == self.entry && r.title.as_str() == ENTRY));
                let Some(index) = matches.next() else { self.fail("video_entry"); return; };
                if matches.next().is_some() { self.fail("video_entry"); return; }
                let Some(moment) = moment_index(ui, "0") else { self.fail("video_analyze"); return; };
                action(ui, "video-select-moment", &moment.to_string());
                action(ui, "video-select-object", &index.to_string());
                self.go(Stage::LabelZeroDraft); action(ui, "video-draft-changed", "");
            }
            Stage::LabelZeroDraft | Stage::LabelHalfDraft => {
                if !ready || !studio.get_v_can_compose() { return; }
                let zero = self.stage == Stage::LabelZeroDraft;
                if !self.annotation_matches(ui, &self.entry, ENTRY)
                    || studio.get_v_observations().row_count() != if zero { 0 } else { 1 }
                    || !studio.get_v_annotation_input_time().is_empty()
                    || studio.get_v_annotation_time().as_str() != if zero { "0" } else { "500" } {
                    self.fail("video_analyze"); return;
                }
                self.go(if zero { Stage::LabelZero } else { Stage::LabelHalf });
                action(ui, "video-save-annotation", "");
            }
            Stage::LabelZero => {
                if !ready || studio.get_v_observations().row_count() != 1 { return; }
                let rows = studio.get_v_observations();
                let Some(row) = rows.row_data(0) else { self.fail("video_analyze"); return; };
                if !id(row.title.as_str()) || row.detail.as_str() != format!("0 ms · {}", self.entry)
                    || row.status.as_str() != "Confirmed" { self.fail("video_analyze"); return; }
                self.observations.push((row.title.to_string(), row.detail.to_string(), row.status.to_string()));
                let Some(moment) = moment_index(ui, "500") else { self.fail("video_analyze"); return; };
                action(ui, "video-select-moment", &moment.to_string());
                self.go(Stage::LabelHalfDraft); action(ui, "video-draft-changed", "");
            }
            Stage::LabelHalf => {
                if !ready || studio.get_v_observations().row_count() != 2 { return; }
                let Some(rows) = observations(ui, &self.entry) else { self.fail("video_analyze"); return; };
                if rows.first() != self.observations.first() { self.fail("video_analyze"); return; }
                self.observations = rows;
                // Recreate the first manual annotation through the normal selection actions.
                let Some(moment) = moment_index(ui, "0") else { self.fail("video_analyze"); return; };
                let catalog = studio.get_v_catalog();
                if catalog.row_count() > 100 || !studio.get_v_catalog_query().is_empty() {
                    self.fail("video_entry"); return;
                }
                let mut matches = (0..catalog.row_count()).filter(|&i| catalog.row_data(i).is_some_and(|r|
                    r.status.as_str() == "object_id" && r.detail.as_str() == self.entry && r.title.as_str() == ENTRY));
                let Some(index) = matches.next() else { self.fail("video_entry"); return; };
                if matches.next().is_some() { self.fail("video_entry"); return; }
                action(ui, "video-select-moment", &moment.to_string());
                action(ui, "video-select-object", &index.to_string());
                self.go(Stage::DuplicateDraft); action(ui, "video-draft-changed", "");
            }
            Stage::DuplicateDraft => {
                if !ready || !studio.get_v_can_compose() { return; }
                if !self.duplicate_matches(ui) || studio.get_v_status().as_str() == DUPLICATE_NOTICE {
                    self.fail("video_analyze"); return;
                }
                self.duplicate_draft = cache_draft(ui);
                self.go(Stage::DuplicateRefused); action(ui, "video-save-annotation", "");
            }
            Stage::DuplicateRefused => {
                if !ready || studio.get_v_status().as_str() != DUPLICATE_NOTICE { return; }
                if !self.duplicate_matches(ui) || self.duplicate_draft.is_empty()
                    || cache_draft(ui) != self.duplicate_draft { self.fail("video_analyze"); return; }
                // Only an explicit selection may enter the existing review flow.
                self.go(Stage::ReviewPick); action(ui, "video-select-observation", "0");
            }
            Stage::ReviewPick => {
                if !ready || studio.get_v_observation_index() != 0 || studio.get_v_evidence_description().is_empty() { return; }
                if !self.picked(ui, 0, &self.entry, ENTRY)
                    || observations(ui, &self.entry).as_ref() != Some(&self.observations) {
                    self.fail("video_analyze"); return;
                }
                self.go(Stage::ReviewClear); action(ui, "video-clear-observation", "");
            }
            Stage::ReviewClear => {
                if !ready || studio.get_v_observation_index() != -1 { return; }
                if !studio.get_v_evidence_description().is_empty() || studio.get_v_can_confirm()
                    || studio.get_v_can_correct() || observations(ui, &self.entry).as_ref() != Some(&self.observations) {
                    self.fail("video_analyze"); return;
                }
                self.go(Stage::ReviewRepick); action(ui, "video-select-observation", "0");
            }
            Stage::ReviewRepick => {
                if !ready || studio.get_v_observation_index() != 0 || studio.get_v_evidence_description().is_empty() { return; }
                if !self.picked(ui, 0, &self.entry, ENTRY) { self.fail("video_analyze"); return; }
                let catalog = studio.get_v_catalog();
                if catalog.row_count() > 100 || !studio.get_v_catalog_query().is_empty() { self.fail("video_entry"); return; }
                let mut rows = (0..catalog.row_count()).filter(|&i| catalog.row_data(i).is_some_and(|r|
                    r.status.as_str() == "object_id" && r.detail.as_str() == self.alternate && r.title.as_str() == ALTERNATE));
                let Some(index) = rows.next() else { self.fail("video_entry"); return; };
                if rows.next().is_some() { self.fail("video_entry"); return; }
                action(ui, "video-select-object", &index.to_string());
                studio.set_v_annotation_input_time("80".into());
                self.go(Stage::CorrectionDraft); action(ui, "video-draft-changed", "");
            }
            Stage::CorrectionDraft => {
                if !ready { return; }
                if !self.picked(ui, 0, &self.entry, ENTRY) || !self.annotation_matches(ui, &self.alternate, ALTERNATE)
                    || studio.get_v_annotation_time().as_str() != "0"
                    || studio.get_v_annotation_input_time().as_str() != "80" { self.fail("video_analyze"); return; }
                self.go(Stage::Corrected); action(ui, "video-correct-observation", "0");
            }
            Stage::Corrected => {
                if !ready || studio.get_v_observation_index() != -1 || !self.reviewed_rows(ui, "Corrected") { return; }
                self.go(Stage::ConfirmPick); action(ui, "video-select-observation", "0");
            }
            Stage::ConfirmPick => {
                if !ready || studio.get_v_observation_index() != 0 || studio.get_v_evidence_description().is_empty() { return; }
                if !self.picked_offset(ui, 0, &self.alternate, ALTERNATE, "+80") { self.fail("video_analyze"); return; }
                self.go(Stage::Confirmed); action(ui, "video-confirm-observation", "0");
            }
            Stage::Confirmed => {
                if !ready || studio.get_v_observation_index() != -1 || !self.reviewed_rows(ui, "Corrected") { return; }
                self.go(Stage::RejectPick); action(ui, "video-select-observation", "0");
            }
            Stage::RejectPick => {
                if !ready || studio.get_v_observation_index() != 0 || studio.get_v_evidence_description().is_empty() { return; }
                if !self.picked_offset(ui, 0, &self.alternate, ALTERNATE, "+80") { self.fail("video_analyze"); return; }
                self.go(Stage::Rejected); action(ui, "video-reject-observation", "0");
            }
            Stage::Rejected => {
                if !ready || studio.get_v_observation_index() != -1 || !self.reviewed_rows(ui, "Rejected") { return; }
                self.go(Stage::RejectInspect); action(ui, "video-select-observation", "0");
            }
            Stage::RejectInspect => {
                if !ready || studio.get_v_observation_index() != 0 || studio.get_v_evidence_description().is_empty() { return; }
                if !self.picked_offset(ui, 0, &self.alternate, ALTERNATE, "+80") || !self.reviewed_rows(ui, "Rejected") {
                    self.fail("video_analyze"); return;
                }
                self.go(Stage::RejectClear); action(ui, "video-clear-observation", "");
            }
            Stage::RejectClear => {
                if !ready || studio.get_v_observation_index() != -1 { return; }
                if !studio.get_v_evidence_description().is_empty() || studio.get_v_can_confirm()
                    || studio.get_v_can_correct() || !self.reviewed_rows(ui, "Rejected") { self.fail("video_analyze"); return; }
                self.go(Stage::OriginalPick); action(ui, "video-select-observation", "1");
            }
            Stage::OriginalPick => {
                if !ready || studio.get_v_observation_index() != 1 || studio.get_v_evidence_description().is_empty() { return; }
                if !self.picked(ui, 1, &self.entry, ENTRY) { self.fail("video_analyze"); return; }
                self.go(Stage::OriginalConfirmed); action(ui, "video-confirm-observation", "1");
            }
            Stage::OriginalConfirmed => {
                if !ready || studio.get_v_observation_index() != -1 || !self.reviewed_rows(ui, "Rejected") { return; }
                self.go(Stage::RestorePick); action(ui, "video-select-observation", "0");
            }
            Stage::RestorePick => {
                if !ready || studio.get_v_observation_index() != 0 || studio.get_v_evidence_description().is_empty() { return; }
                if !self.picked_offset(ui, 0, &self.alternate, ALTERNATE, "+80") || !self.reviewed_rows(ui, "Rejected") {
                    self.fail("video_analyze"); return;
                }
                let catalog = studio.get_v_catalog();
                if catalog.row_count() > 100 || !studio.get_v_catalog_query().is_empty() { self.fail("video_entry"); return; }
                let mut rows = (0..catalog.row_count()).filter(|&i| catalog.row_data(i).is_some_and(|r|
                    r.status.as_str() == "object_id" && r.detail.as_str() == self.entry && r.title.as_str() == ENTRY));
                let Some(index) = rows.next() else { self.fail("video_entry"); return; };
                if rows.next().is_some() { self.fail("video_entry"); return; }
                action(ui, "video-select-object", &index.to_string());
                // Restore the original input time explicitly; an empty value retains 80 ms.
                studio.set_v_annotation_input_time("0".into());
                self.go(Stage::RestoreDraft); action(ui, "video-draft-changed", "");
            }
            Stage::RestoreDraft => {
                if !ready { return; }
                if !self.picked(ui, 0, &self.alternate, ALTERNATE) || !self.annotation_matches(ui, &self.entry, ENTRY)
                    || studio.get_v_annotation_time().as_str() != "0"
                    || studio.get_v_annotation_input_time().as_str() != "0" { self.fail("video_analyze"); return; }
                self.go(Stage::Restored); action(ui, "video-correct-observation", "0");
            }
            Stage::Restored => {
                if !ready || studio.get_v_observation_index() != -1 || !self.restored_rows(ui, "Corrected") { return; }
                self.go(Stage::RestoreConfirmPick); action(ui, "video-select-observation", "0");
            }
            Stage::RestoreConfirmPick => {
                if !ready || studio.get_v_observation_index() != 0 || studio.get_v_evidence_description().is_empty() { return; }
                if !self.picked_offset(ui, 0, &self.entry, ENTRY, "+0") || !self.restored_rows(ui, "Corrected") {
                    self.fail("video_analyze"); return;
                }
                self.go(Stage::RestoreConfirmed); action(ui, "video-confirm-observation", "0");
            }
            Stage::RestoreConfirmed => {
                if !ready || studio.get_v_observation_index() != -1
                    || observations(ui, &self.entry).as_ref() != Some(&self.observations) { return; }
                let export = self.root.join("journey.spvideo");
                let Some(path) = export.to_str() else { self.fail("video_export"); return; };
                if !checked_directory(&self.root) || !absent(&export) { self.fail("video_export"); return; }
                // Select the retained second moment without modifying any saved review.
                let Some(moment) = moment_index(ui, "500") else { self.fail("video_export"); return; };
                action(ui, "video-select-moment", &moment.to_string());
                studio.set_v_transfer_path(path.into());
                self.go(Stage::ExportDraft); action(ui, "video-draft-changed", "");
            }
            Stage::ExportDraft => {
                if !ready { return; }
                let export = self.root.join("journey.spvideo");
                if !checked_directory(&self.root) || !absent(&export)
                    || export.to_str() != Some(studio.get_v_transfer_path().as_str())
                    || studio.get_v_annotation_time().as_str() != "500"
                    || !studio.get_v_annotation_input_time().is_empty()
                    || studio.get_v_observation_index() != -1
                    || observations(ui, &self.entry).as_ref() != Some(&self.observations)
                    || !studio.get_v_can_transfer() { self.fail("video_export"); return; }
                self.go(Stage::Exported); action(ui, "video-export", "");
            }
            Stage::Exported => {
                if !ready || studio.get_v_status().as_str() != "Changes saved." { return; }
                if !checked_directory(&self.root) || plain_file(&self.root.join("journey.spvideo")) != Ok(true)
                    || observations(ui, &self.entry).as_ref() != Some(&self.observations) { self.fail("video_export"); return; }
                let Some(export) = export_bytes(&self.root.join("journey.spvideo")) else { self.fail("video_cache_select"); return; };
                let Some(moments) = cache_moments(ui) else { self.fail("video_cache_select"); return; };
                if !studio.get_v_region_authorized() || moment_index(ui, "500").is_none()
                    || studio.get_v_region_summary().as_str() != "0, 0, 64, 48"
                { self.fail("video_cache_select"); return; }
                self.cache_export = export; self.cache_moments = moments; self.cache_draft = cache_draft(ui);
                // Seek through the public route to display a real, masked preview.
                self.go(Stage::CachePreview); action(ui, "video-seek", "0.5");
            }
            Stage::CachePreview => {
                if !ready || !studio.get_v_has_preview() { return; }
                if !self.cache_live_matches(ui) { self.fail("video_cache_preview"); return; }
                self.go(Stage::CacheSelect); action(ui, "video-select-storage", "0");
            }
            Stage::CacheSelect => {
                if !ready || studio.get_v_storage_index() != 0 { return; }
                if !self.cache_live_matches(ui) || !studio.get_v_can_clear_cache()
                    || studio.get_v_review_stage() != 0 || !studio.get_v_review_token().is_empty()
                { self.fail("video_cache_select"); return; }
                self.go(Stage::CacheReview); action(ui, "video-review-clear-cache", "0");
            }
            Stage::CacheReview => {
                if !ready || studio.get_v_review_stage() == 0 { return; }
                let Some(token) = self.cache_review_matches(ui) else { self.fail("video_cache_review"); return; };
                self.cache_token = token.clone();
                // Escape uses the review's cancel route. The dialog initially focuses Cancel.
                self.go(Stage::CacheCancel); tap_key(ui, "\u{1b}");
            }
            Stage::CacheCancel => {
                if !ready || studio.get_v_review_stage() != 0 { return; }
                if !studio.get_v_review_token().is_empty() || !studio.get_v_review_detail().is_empty()
                    || !self.cache_live_matches(ui) || studio.get_v_storage_index() != 0
                    || !studio.get_v_can_clear_cache()
                { self.fail("video_cache_cancel"); return; }
                self.go(Stage::CacheReopen); action(ui, "video-review-clear-cache", "0");
            }
            Stage::CacheReopen => {
                if !ready || studio.get_v_review_stage() == 0 { return; }
                let Some(token) = self.cache_review_matches(ui) else { self.fail("video_cache_reopen"); return; };
                if token == self.cache_token { self.fail("video_cache_reopen"); return; }
                // OpenAI-Codex_CacheJourneyAP: Tab from the default Cancel button.
                self.cache_token = token;
                self.go(Stage::CacheConfirmKey); tap_key(ui, "\t");
            }
            Stage::CacheConfirmKey => {
                if !ready || studio.get_v_review_stage() == 0 { return; }
                let Some(token) = self.cache_review_matches(ui) else { self.fail("video_cache_confirmed"); return; };
                if token != self.cache_token { self.fail("video_cache_confirmed"); return; }
                self.go(Stage::CacheConfirmed); tap_key(ui, "\n");
            }
            Stage::CacheConfirmed => {
                if !ready || studio.get_v_status().as_str() != "Changes saved." { return; }
                if !self.cache_data_matches(ui) || studio.get_v_storage_index() != 0
                    || studio.get_v_region_authorized() || studio.get_v_can_analyze()
                    || studio.get_v_moments().row_count() != 0 || studio.get_v_observation_index() != -1
                    || !studio.get_v_evidence_description().is_empty() || studio.get_v_can_confirm()
                    || studio.get_v_can_correct() || studio.get_v_prediction_current()
                    || studio.get_v_has_preview() || studio.get_v_preview_state() != 0
                    || studio.get_v_review_stage() != 0 || !studio.get_v_review_token().is_empty()
                    || !studio.get_v_review_detail().is_empty()
                { self.fail("video_cache_confirmed"); return; }
                self.go(Stage::Return); action(ui, "studio-tab", "1");
            }
            Stage::Return => {
                if !ready || studio.get_tab() != 1 || studio.get_k_game_id().is_empty() { return; }
                if studio.get_k_game_id().as_str() != self.game { self.fail("video_return_game"); return; }
                if knowledge_rows(ui).as_ref() != Some(&self.knowledge) { self.fail("video_return_knowledge"); return; }
                if studio.get_k_dirty() || studio.get_k_editing() || studio.get_k_reviewing()
                { self.fail("video_return_dirty"); return; }
                if studio.get_v_region_authorized() { self.fail("video_return_authority"); return; }
                self.go(Stage::Reload); action(ui, "studio-tab", "2");
            }
            Stage::Reload => {
                if !ready || studio.get_tab() != 2 || !studio.get_v_verified() || !studio.get_v_game_selected() { return; }
                if studio.get_k_game_id().as_str() != self.game { self.fail("video_reload_game"); return; }
                if studio.get_v_region_authorized() { self.fail("video_reload_authority"); return; }
                if fixture_digest(&self.clip) != Ok(self.digest) { self.fail("video_reload_fixture"); return; }
                // A fresh tab grants no media access. Select the persisted row explicitly.
                if studio.get_v_clips().row_count() != 1 { self.fail("video_reload_clips"); return; }
                if studio.get_v_clip_index() != 0 {
                    self.go(Stage::ReloadSelect); action(ui, "video-select-clip", "0"); return;
                }
                if !self.clip_matches(ui) { self.fail("video_reload_clip"); return; }
                if !self.mask_matches(ui) { self.fail("video_reload_mask"); return; }
                if observations(ui, &self.entry).as_ref() != Some(&self.observations)
                { self.fail("video_reload_observations"); return; }
                self.go(Stage::Exit);
            }
            Stage::ReloadSelect => {
                if !ready || studio.get_v_clip_index() != 0 { return; }
                if studio.get_k_game_id().as_str() != self.game { self.fail("video_reload_select_game"); return; }
                if studio.get_v_region_authorized() { self.fail("video_reload_select_authority"); return; }
                if !self.clip_matches(ui) { self.fail("video_reload_select_clip"); return; }
                if !self.mask_matches(ui) { self.fail("video_reload_select_mask"); return; }
                if observations(ui, &self.entry).as_ref() != Some(&self.observations)
                { self.fail("video_reload_select_observations"); return; }
                self.go(Stage::Exit);
            }
            Stage::Exit => {
                if !ready { return; }
                if desk.get_dirty() || desk.get_record_dirty() || studio.get_k_dirty()
                    || studio.get_v_region_authorized() || desk.get_confirming()
                { self.fail("video_exit"); return; }
                self.completed = true; self.go(Stage::Done); action(ui, "exit", "");
            }
            Stage::Done => {}
        }
    }
}

pub(super) fn run(zip: PathBuf) {
    let home = zip.parent().unwrap_or_else(|| Path::new(""));
    let root = home.join("studio");
    if !hosted() || !checked_directory(&root) {
        eprintln!("SHADOWPLAYER_JOURNEY_FAILED video_environment");
        std::process::exit(1);
    }
    let (clip, digest) = match fixture(home) {
        Ok(value) => value,
        Err(code) => { eprintln!("SHADOWPLAYER_JOURNEY_FAILED {code}"); std::process::exit(1); }
    };
    let probe = Rc::new(RefCell::new(Probe { stage: Stage::Profile, started: Instant::now(),
        entered: Instant::now(), root, clip, digest, clip_id: String::new(), game: String::new(), entry: String::new(), alternate: String::new(),
        knowledge: Vec::new(), observations: Vec::new(), duplicate_draft: Vec::new(), cache_draft: Vec::new(), cache_moments: Vec::new(),
        cache_export: Vec::new(), cache_token: String::new(), failure: None, completed: false }));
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
    if matches!(result, Ok(true)) && probe.completed && probe.failure.is_none() {
        println!("SHADOWPLAYER_JOURNEY_VIDEO_OK");
    } else {
        eprintln!("SHADOWPLAYER_JOURNEY_FAILED {}", probe.failure.unwrap_or("video_exit"));
        std::process::exit(1);
    }
}

#[cfg(test)]
mod scene_cue_detail_tests {
    use super::{moment_change, GuardFailure, Stage};

    #[test]
    fn reload_guards_identify_stage_and_reason() {
        assert_eq!(Stage::Return.guard_code(GuardFailure::Page), "video_return_page");
        assert_eq!(Stage::Reload.guard_code(GuardFailure::Authorized), "video_reload_authorized");
        assert_eq!(Stage::ReloadSelect.guard_code(GuardFailure::Preview), "video_reload_select_preview");
        assert_eq!(Stage::ReloadSelect.guard_code(GuardFailure::Error), "video_reload_select_error");
        assert_eq!(Stage::Reload.guard_code(GuardFailure::Running), "video_reload_running");
        assert_eq!(Stage::Analyze.guard_code(GuardFailure::Error), "video_analyze");
    }

    #[test]
    fn reload_timeouts_identify_only_the_waited_stage() {
        assert_eq!(Stage::ExportDraft.timeout_code(false, 0, false, false, -1), "video_export_draft_timeout");
        assert_eq!(Stage::Exported.timeout_code(false, 0, false, false, -1), "video_export_wait_timeout");
        assert_eq!(Stage::Return.timeout_code(false, 0, false, false, -1), "video_return_timeout");
        assert_eq!(Stage::Reload.timeout_code(false, 2, true, true, 0), "video_reload_busy_timeout");
        assert_eq!(Stage::Reload.timeout_code(true, 1, true, true, 0), "video_reload_tab_timeout");
        assert_eq!(Stage::Reload.timeout_code(true, 2, false, true, 0), "video_reload_verify_timeout");
        assert_eq!(Stage::Reload.timeout_code(true, 2, true, false, 0), "video_reload_game_timeout");
        assert_eq!(Stage::ReloadSelect.timeout_code(false, 2, true, true, 0), "video_reload_select_busy_timeout");
        assert_eq!(Stage::ReloadSelect.timeout_code(true, 2, true, true, -1), "video_reload_select_timeout");
    }

    #[test]
    fn checks_complete_local_estimates_and_legacy_detail() {
        let base = "Image change: 0 / 1000 · Image-wide displacement cannot be estimated";
        let estimate = format!("{base} · Central region estimate 460→500 ms · Horizontal: +8 pixels · Vertical: -8 pixels · Image change: 125 / 1000");
        assert_eq!(moment_change(base, 0, (64, 48)), Some(0));
        assert_eq!(moment_change(&format!("{base} · Central region cannot be confirmed"), 500, (64, 48)), Some(0));
        assert_eq!(moment_change(&estimate, 500, (128, 128)), Some(0));
        assert_eq!(moment_change(&estimate, 500, (64, 48)), None);
        assert_eq!(moment_change(&estimate, 501, (128, 128)), None);
        assert_eq!(moment_change(&format!("{base} · Central region cannot be confirmed"), 0, (64, 48)), None);
        for invalid in [
            estimate.replace("460→500", "500→500"),
            estimate.replace("460→500", "249→500"),
            estimate.replace("+8 pixels", "8 pixels"),
            estimate.replace("+8 pixels", "+9 pixels"),
            estimate.replace("-8 pixels", "-24 pixels"),
            estimate.replace("125 / 1000", "1001 / 1000"),
            estimate.replace("125 / 1000", "0125 / 1000"),
            format!("{estimate} extra"),
            format!("{base} · Central region cannot be confirmed extra"),
        ] {
            assert_eq!(moment_change(&invalid, 500, (128, 128)), None);
        }
    }
}
