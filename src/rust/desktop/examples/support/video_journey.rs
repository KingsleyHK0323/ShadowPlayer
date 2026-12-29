//! Hosted, isolated video journey. No product test hooks or external input.
//! OpenAI-Codex_SourceCode03
//! OpenAI-Codex_JourneyVideoFixV
//! The fixture uses the production decoder's source fingerprint.

use super::{action, checked_directory, plain_file, Desk, DeskWindow, Studio};
use slint::{ComponentHandle, Model, Timer, TimerMode};
use std::cell::RefCell;
use std::fs;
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

fn id(value: &str) -> bool {
    value.len() == 32 && value.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Stage {
    Profile, Consent, Page, Root, GameTab, SelectGame, VideoTab, ClipDraft, Clip,
    MaskDraft, Mask, AreaDraft, AreaReview, AreaReady, Analyze, LabelZeroDraft,
    LabelZero, LabelHalfDraft, LabelHalf, Return, Reload, ReloadSelect, Exit, Done,
}
impl Stage {
    fn code(self) -> &'static str {
        match self {
            Self::Profile | Self::Consent => "video_profile",
            Self::Page | Self::Root => "video_root",
            Self::GameTab => "video_game",
            Self::SelectGame => "video_entry",
            Self::VideoTab => "video_select",
            Self::ClipDraft | Self::Clip => "video_clip",
            Self::MaskDraft | Self::Mask => "video_mask",
            Self::AreaDraft | Self::AreaReview | Self::AreaReady => "video_scope",
            Self::Analyze | Self::LabelZeroDraft | Self::LabelZero
                | Self::LabelHalfDraft | Self::LabelHalf => "video_analyze",
            Self::Return | Self::Reload | Self::ReloadSelect => "video_reload",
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
    knowledge: Vec<Vec<String>>,
    observations: Vec<(String, String, String)>,
    failure: Option<&'static str>,
    completed: bool,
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
    fn annotation_matches(&self, ui: &DeskWindow) -> bool {
        let s = ui.global::<Studio>();
        let catalog = s.get_v_catalog();
        self.clip_matches(ui) && self.mask_matches(ui) && s.get_v_region_authorized()
            && s.get_v_region_summary().as_str() == "0, 0, 64, 48"
            && s.get_v_can_compose() && s.get_v_binding_index() == -1 && s.get_v_card_index() == -1
            && s.get_v_object_label().as_str() == ENTRY && s.get_v_catalog_query().is_empty()
            && s.get_v_annotation_label().is_empty() && s.get_v_annotation_value().is_empty()
            && usize::try_from(s.get_v_object_index()).ok().and_then(|i| catalog.row_data(i))
                .is_some_and(|r| r.status.as_str() == "object_id"
                    && r.detail.as_str() == self.entry && r.title.as_str() == ENTRY)
    }
    fn step(&mut self, ui: &DeskWindow) {
        if self.stage == Stage::Done { return; }
        if self.started.elapsed() > Duration::from_secs(360) || self.entered.elapsed() > Duration::from_secs(90) {
            self.fail(self.stage.code()); return;
        }
        let desk = ui.global::<Desk>();
        let studio = ui.global::<Studio>();
        if desk.get_error() || desk.get_authorized() || desk.get_running() || studio.get_v_has_preview() {
            self.fail(self.stage.code()); return;
        }
        if !matches!(self.stage, Stage::Profile | Stage::Consent | Stage::Page) && desk.get_page() != 5 {
            self.fail(self.stage.code()); return;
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
                action(ui, "video-select-object", &index.to_string());
                studio.set_v_annotation_time("0".into());
                self.go(Stage::LabelZeroDraft); action(ui, "video-draft-changed", "");
            }
            Stage::LabelZeroDraft | Stage::LabelHalfDraft => {
                if !ready || !studio.get_v_can_compose() { return; }
                let zero = self.stage == Stage::LabelZeroDraft;
                if !self.annotation_matches(ui)
                    || studio.get_v_observations().row_count() != if zero { 0 } else { 1 }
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
                studio.set_v_annotation_time("500".into());
                self.go(Stage::LabelHalfDraft); action(ui, "video-draft-changed", "");
            }
            Stage::LabelHalf => {
                if !ready || studio.get_v_observations().row_count() != 2 { return; }
                let Some(rows) = observations(ui, &self.entry) else { self.fail("video_analyze"); return; };
                if rows.first() != self.observations.first() { self.fail("video_analyze"); return; }
                self.observations = rows;
                self.go(Stage::Return); action(ui, "studio-tab", "1");
            }
            Stage::Return => {
                if !ready || studio.get_tab() != 1 || studio.get_k_game_id().is_empty() { return; }
                if studio.get_k_game_id().as_str() != self.game || knowledge_rows(ui).as_ref() != Some(&self.knowledge)
                    || studio.get_k_dirty() || studio.get_k_editing() || studio.get_k_reviewing()
                    || studio.get_v_region_authorized()
                { self.fail("video_reload"); return; }
                self.go(Stage::Reload); action(ui, "studio-tab", "2");
            }
            Stage::Reload => {
                if !ready || studio.get_tab() != 2 || !studio.get_v_verified() || !studio.get_v_game_selected() { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_v_region_authorized()
                    || fixture_digest(&self.clip) != Ok(self.digest) { self.fail("video_reload"); return; }
                // A fresh tab grants no media access. Select the persisted row explicitly.
                if studio.get_v_clips().row_count() != 1 { self.fail("video_reload"); return; }
                if studio.get_v_clip_index() != 0 {
                    self.go(Stage::ReloadSelect); action(ui, "video-select-clip", "0"); return;
                }
                if !self.clip_matches(ui) || !self.mask_matches(ui)
                    || observations(ui, &self.entry).as_ref() != Some(&self.observations)
                { self.fail("video_reload"); return; }
                self.go(Stage::Exit);
            }
            Stage::ReloadSelect => {
                if !ready || studio.get_v_clip_index() != 0 { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_v_region_authorized()
                    || !self.clip_matches(ui) || !self.mask_matches(ui)
                    || observations(ui, &self.entry).as_ref() != Some(&self.observations)
                { self.fail("video_reload"); return; }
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
        entered: Instant::now(), root, clip, digest, clip_id: String::new(), game: String::new(), entry: String::new(),
        knowledge: Vec::new(), observations: Vec::new(), failure: None, completed: false }));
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
