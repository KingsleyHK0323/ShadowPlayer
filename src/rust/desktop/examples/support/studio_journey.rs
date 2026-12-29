//! Hosted Studio journey through the public desktop actions.
//! OpenAI-Codex_StudioJourneyR
//! OpenAI-Codex_StudioJourneyAI
//! This probe never selects media, opens a chooser, or removes sandbox files.

use super::{absent, action, checked_directory, plain_file, Desk, DeskWindow, Studio};
use slint::{ComponentHandle, Model, Timer, TimerMode};
use std::path::{Path, PathBuf};
use std::rc::Rc;
use std::cell::RefCell;
use std::time::{Duration, Instant};

const GAME: &str = "Journey synthetic game";
const ENTRY: &str = "Journey manual entry";

#[derive(Clone, Copy, PartialEq, Eq)]
enum Stage {
    Profile, Consent, Page, RootPrompt, RootReady, GameTab, NewGame, GameName,
    GameReview, GameCreated, Selected, NewEntry, EntryName, EntryReview,
    EntrySaved, BindingSection, BindingProfiles, BindingNew, BindingName, BindingReview,
    BindingCancelled, BindingDiscarded, BindingEntries, CatalogueSection, CatalogueNew,
    CatalogueName, CatalogueReview, CatalogueCancelled, CatalogueDiscarded, ManualRestored,
    Video, VideoReady, Return, Returned, Done,
}

impl Stage {
    fn code(self) -> &'static str {
        match self {
            Self::Profile | Self::Consent => "studio_profile",
            Self::Page | Self::RootPrompt | Self::RootReady => "studio_root",
            Self::GameTab | Self::NewGame | Self::GameName | Self::GameReview
            | Self::GameCreated | Self::Selected => "studio_game",
            Self::NewEntry | Self::EntryName | Self::EntryReview | Self::EntrySaved
            | Self::BindingSection | Self::BindingProfiles | Self::BindingNew | Self::BindingName
            | Self::BindingReview | Self::BindingCancelled | Self::BindingDiscarded | Self::BindingEntries
            | Self::CatalogueSection | Self::CatalogueNew | Self::CatalogueName | Self::CatalogueReview
            | Self::CatalogueCancelled | Self::CatalogueDiscarded | Self::ManualRestored => "studio_entry",
            Self::Video | Self::VideoReady => "studio_video",
            Self::Return | Self::Returned => "studio_return",
            Self::Done => "studio_exit",
        }
    }
}

struct Probe {
    stage: Stage,
    started: Instant,
    entered: Instant,
    root: PathBuf,
    game: String,
    entry: String,
    failure: Option<&'static str>,
    completed: bool,
}

fn game_id(value: &str) -> bool {
    value.len() == 32 && value.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn field(ui: &DeskWindow, id: &str, value: Option<&str>) -> bool {
    let fields = ui.global::<Studio>().get_k_fields();
    if fields.row_count() > 100 { return false; }
    (0..fields.row_count()).any(|i| fields.row_data(i).is_some_and(|f|
        f.id.as_str() == id && !f.readonly && value.is_none_or(|v| f.value.as_str() == v)))
}

fn game_matches(ui: &DeskWindow, id: &str) -> bool {
    let studio = ui.global::<Studio>();
    let games = studio.get_k_games();
    games.row_count() == 1 && games.row_data(0).is_some_and(|g|
        g.id.as_str() == id && g.title.as_str() == GAME)
}

fn entry_id(ui: &DeskWindow) -> Option<String> {
    let rows = ui.global::<Studio>().get_k_rows();
    if rows.row_count() != 1 { return None; }
    let row = rows.row_data(0)?;
    if row.title.as_str() != ENTRY || row.id.is_empty() { return None; }
    Some(row.id.to_string())
}

// Check the committed data and its two revisions without changing the selected game.
fn manual_intact(ui: &DeskWindow, game: &str, entry: &str) -> bool {
    let studio = ui.global::<Studio>();
    let steps = studio.get_k_steps();
    studio.get_k_game_id().as_str() == game && game_matches(ui, game)
        && studio.get_k_section() == 0 && studio.get_k_view() == 0
        && entry_id(ui).as_deref() == Some(entry)
        && steps.row_count() == 2
        && [(0, "2"), (1, "1")].iter().all(|(i, number)|
            steps.row_data(*i).is_some_and(|s| s.id.as_str() == *number && s.version.as_str() == *number))
}

fn review_cleared(ui: &DeskWindow) -> bool {
    let studio = ui.global::<Studio>();
    !studio.get_k_reviewing() && !studio.get_k_can_confirm()
        && studio.get_k_review_id().is_empty() && studio.get_k_review_lines().row_count() == 0
}

fn draft_review_ready(ui: &DeskWindow) -> bool {
    let studio = ui.global::<Studio>();
    studio.get_k_editing() && studio.get_k_dirty() && studio.get_k_reviewing()
        && studio.get_k_can_confirm() && !studio.get_k_review_id().is_empty()
        && studio.get_k_review_lines().row_count() > 0
}

impl Probe {
    fn go(&mut self, stage: Stage) {
        self.stage = stage;
        self.entered = Instant::now();
    }

    fn fail(&mut self, code: &'static str) {
        self.failure = Some(code);
        self.go(Stage::Done);
        // Shutdown retains any unfinished draft; never confirm a discard on failure.
        let _ = slint::quit_event_loop();
    }

    fn step(&mut self, ui: &DeskWindow) {
        if self.stage == Stage::Done { return; }
        if self.started.elapsed() > Duration::from_secs(120)
            || self.entered.elapsed() > Duration::from_secs(45)
        {
            self.fail(self.stage.code());
            return;
        }
        let desk = ui.global::<Desk>();
        let studio = ui.global::<Studio>();
        if desk.get_error() { self.fail(self.stage.code()); return; }
        if desk.get_authorized() || desk.get_running() || studio.get_v_region_authorized()
            || studio.get_v_has_preview()
        {
            self.fail("studio_unexpected_authority");
            return;
        }
        let ready = !desk.get_busy() && !desk.get_confirming()
            && !studio.get_k_busy() && !studio.get_v_busy();
        match self.stage {
            Stage::Profile => {
                if !desk.get_profile_ready() || !ready { return; }
                if desk.get_consented() || desk.get_reset_required() || desk.get_trained()
                    || desk.get_samples() != 0 || desk.get_remember_preferences()
                    || desk.get_check_updates() || desk.get_root_index() != -1
                    || desk.get_roots().row_count() != 0 || !absent(&self.root)
                { self.fail("studio_initial"); return; }
                self.go(Stage::Consent);
                action(ui, "accept", r#"{"remember":false,"lang":0}"#);
            }
            Stage::Consent => {
                if !ready || !desk.get_consented() { return; }
                if desk.get_remember_preferences() || desk.get_check_updates() {
                    self.fail("studio_consent"); return;
                }
                self.go(Stage::Page);
                action(ui, "page", "5");
            }
            Stage::Page => {
                if !ready || desk.get_page() != 5 { return; }
                if desk.get_dirty() || desk.get_record_dirty() || !absent(&self.root) {
                    self.fail("studio_root"); return;
                }
                let Some(path) = self.root.to_str().map(str::to_owned) else { self.fail("studio_path"); return };
                self.go(Stage::RootPrompt);
                action(ui, "root-create", &path);
            }
            Stage::RootPrompt => {
                if !desk.get_confirming() { return; }
                if !absent(&self.root) { self.fail("studio_root_early"); return; }
                self.go(Stage::RootReady);
                action(ui, "confirm", "yes");
            }
            Stage::RootReady => {
                if !ready || desk.get_root_index() < 0 { return; }
                if Path::new(desk.get_workspace_path().as_str()) != self.root.as_path()
                    || !checked_directory(&self.root) || desk.get_roots().row_count() != 1
                { self.fail("studio_root_identity"); return; }
                self.go(Stage::GameTab);
                action(ui, "studio-tab", "1");
            }
            Stage::GameTab => {
                if !ready || studio.get_tab() != 1 { return; }
                if !studio.get_k_game_id().is_empty() || studio.get_k_games().row_count() != 0 {
                    self.fail("studio_not_empty"); return;
                }
                self.go(Stage::NewGame);
                action(ui, "knowledge-new-game", "");
            }
            Stage::NewGame => {
                if !ready || !studio.get_k_editing() || !field(ui, "game-name", None) { return; }
                self.go(Stage::GameName);
                action(ui, "field-game-name", GAME);
            }
            Stage::GameName => {
                if !ready || !studio.get_k_can_save() || !field(ui, "game-name", Some(GAME)) { return; }
                self.go(Stage::GameReview);
                action(ui, "knowledge-save", "");
            }
            Stage::GameReview => {
                if !ready || !studio.get_k_reviewing() || !studio.get_k_can_confirm() { return; }
                let token = studio.get_k_review_id().to_string();
                if token.is_empty() { self.fail("studio_game_review"); return; }
                self.go(Stage::GameCreated);
                action(ui, "knowledge-confirm", &token);
            }
            Stage::GameCreated => {
                if !ready || studio.get_k_reviewing() || studio.get_k_editing()
                    || studio.get_k_game_id().is_empty() { return; }
                let id = studio.get_k_game_id().to_string();
                if !game_id(&id) || !game_matches(ui, &id) { self.fail("studio_game_identity"); return; }
                self.game = id;
                self.go(Stage::Selected);
                action(ui, "knowledge-game", &self.game);
            }
            Stage::Selected => {
                if !ready || studio.get_k_game_id().as_str() != self.game { return; }
                if !game_matches(ui, &self.game) || studio.get_k_rows().row_count() != 0 {
                    self.fail("studio_game_selection"); return;
                }
                self.go(Stage::NewEntry);
                action(ui, "knowledge-new", "");
            }
            Stage::NewEntry => {
                if !ready || !studio.get_k_editing() || !field(ui, "name", None) { return; }
                self.go(Stage::EntryName);
                action(ui, "field-name", ENTRY);
            }
            Stage::EntryName => {
                if !ready || !studio.get_k_can_save() || !field(ui, "name", Some(ENTRY)) { return; }
                self.go(Stage::EntryReview);
                action(ui, "knowledge-save", "");
            }
            Stage::EntryReview => {
                if !ready || !studio.get_k_reviewing() || !studio.get_k_can_confirm() { return; }
                let token = studio.get_k_review_id().to_string();
                if token.is_empty() { self.fail("studio_entry_review"); return; }
                self.go(Stage::EntrySaved);
                action(ui, "knowledge-confirm", &token);
            }
            Stage::EntrySaved => {
                if !ready || studio.get_k_reviewing() || studio.get_k_editing() { return; }
                if studio.get_k_game_id().as_str() != self.game || !game_matches(ui, &self.game) {
                    self.fail("studio_game_changed"); return;
                }
                let Some(id) = entry_id(ui) else { return };
                self.entry = id;
                if !manual_intact(ui, &self.game, &self.entry) { self.fail("studio_entry"); return; }
                self.go(Stage::BindingSection);
                action(ui, "knowledge-section", "1");
            }
            Stage::BindingSection => {
                if !ready || studio.get_k_section() != 1 || studio.get_k_view() != 0 { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_k_editing()
                    || studio.get_k_dirty() || !review_cleared(ui)
                    || studio.get_k_rows().row_count() != 0 || !studio.get_k_binding_profile_name().is_empty()
                { self.fail("studio_entry"); return; }
                self.go(Stage::BindingProfiles);
                action(ui, "knowledge-profiles", "");
            }
            Stage::BindingProfiles => {
                if !ready || studio.get_k_section() != 1 || studio.get_k_view() != 2 { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_k_rows().row_count() != 0
                    || studio.get_k_editing() || studio.get_k_dirty() || !review_cleared(ui)
                { self.fail("studio_entry"); return; }
                self.go(Stage::BindingNew);
                action(ui, "knowledge-new-profile", "");
            }
            Stage::BindingNew => {
                if !ready || !studio.get_k_editing() || !field(ui, "profile-name", Some("")) { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_k_section() != 1
                    || studio.get_k_view() != 2 || !review_cleared(ui)
                { self.fail("studio_entry"); return; }
                self.go(Stage::BindingName);
                action(ui, "field-profile-name", "Journey draft profile");
            }
            Stage::BindingName => {
                if !ready || !studio.get_k_can_save() || !studio.get_k_dirty()
                    || !field(ui, "profile-name", Some("Journey draft profile")) { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_k_section() != 1
                    || studio.get_k_view() != 2 || !review_cleared(ui)
                { self.fail("studio_entry"); return; }
                self.go(Stage::BindingReview);
                action(ui, "knowledge-save", "");
            }
            Stage::BindingReview => {
                if !ready || !draft_review_ready(ui) { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_k_section() != 1
                    || studio.get_k_view() != 2
                { self.fail("studio_entry"); return; }
                self.go(Stage::BindingCancelled);
                action(ui, "knowledge-cancel-review", "");
            }
            Stage::BindingCancelled => {
                if !ready || !review_cleared(ui) { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_k_section() != 1
                    || studio.get_k_view() != 2 || !studio.get_k_editing() || !studio.get_k_dirty()
                    || !field(ui, "profile-name", Some("Journey draft profile"))
                { self.fail("studio_entry"); return; }
                self.go(Stage::BindingDiscarded);
                action(ui, "knowledge-discard", "");
            }
            Stage::BindingDiscarded => {
                if !ready || studio.get_k_editing() || studio.get_k_dirty() || !review_cleared(ui) { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_k_section() != 1
                    || studio.get_k_view() != 2 || studio.get_k_rows().row_count() != 0
                { self.fail("studio_entry"); return; }
                self.go(Stage::BindingEntries);
                action(ui, "knowledge-profiles", "");
            }
            Stage::BindingEntries => {
                if !ready || studio.get_k_section() != 1 || studio.get_k_view() != 0 { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_k_rows().row_count() != 0
                    || !studio.get_k_binding_profile_name().is_empty() || studio.get_k_editing()
                    || studio.get_k_dirty() || !review_cleared(ui)
                { self.fail("studio_entry"); return; }
                self.go(Stage::CatalogueSection);
                action(ui, "knowledge-section", "2");
            }
            Stage::CatalogueSection => {
                if !ready || studio.get_k_section() != 2 || studio.get_k_view() != 0 { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_k_rows().row_count() != 0
                    || studio.get_k_editing() || studio.get_k_dirty() || !review_cleared(ui)
                { self.fail("studio_entry"); return; }
                self.go(Stage::CatalogueNew);
                action(ui, "knowledge-new", "");
            }
            Stage::CatalogueNew => {
                if !ready || !studio.get_k_editing() || !field(ui, "name", Some("")) { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_k_section() != 2
                    || studio.get_k_view() != 0 || !review_cleared(ui)
                { self.fail("studio_entry"); return; }
                self.go(Stage::CatalogueName);
                action(ui, "field-name", "Journey catalogue draft");
            }
            Stage::CatalogueName => {
                if !ready || !studio.get_k_can_save() || !studio.get_k_dirty()
                    || !field(ui, "name", Some("Journey catalogue draft")) { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_k_section() != 2
                    || studio.get_k_view() != 0 || !review_cleared(ui)
                { self.fail("studio_entry"); return; }
                self.go(Stage::CatalogueReview);
                action(ui, "knowledge-save", "");
            }
            Stage::CatalogueReview => {
                if !ready || !draft_review_ready(ui) { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_k_section() != 2
                    || studio.get_k_view() != 0
                { self.fail("studio_entry"); return; }
                self.go(Stage::CatalogueCancelled);
                action(ui, "knowledge-cancel-review", "");
            }
            Stage::CatalogueCancelled => {
                if !ready || !review_cleared(ui) { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_k_section() != 2
                    || studio.get_k_view() != 0 || !studio.get_k_editing() || !studio.get_k_dirty()
                    || !field(ui, "name", Some("Journey catalogue draft"))
                { self.fail("studio_entry"); return; }
                self.go(Stage::CatalogueDiscarded);
                action(ui, "knowledge-discard", "");
            }
            Stage::CatalogueDiscarded => {
                if !ready || studio.get_k_editing() || studio.get_k_dirty() || !review_cleared(ui) { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_k_section() != 2
                    || studio.get_k_view() != 0 || studio.get_k_rows().row_count() != 0
                { self.fail("studio_entry"); return; }
                self.go(Stage::ManualRestored);
                action(ui, "knowledge-section", "0");
            }
            Stage::ManualRestored => {
                if !ready || studio.get_k_section() != 0 || studio.get_k_view() != 0 { return; }
                if !manual_intact(ui, &self.game, &self.entry) || studio.get_k_editing()
                    || studio.get_k_dirty() || !review_cleared(ui)
                { self.fail("studio_entry"); return; }
                self.go(Stage::Video);
                action(ui, "studio-tab", "2");
            }
            Stage::Video => {
                if !ready || studio.get_tab() != 2 || !studio.get_v_game_selected() { return; }
                if studio.get_k_game_id().as_str() != self.game || studio.get_v_region_authorized()
                    || studio.get_v_has_preview() || desk.get_dirty()
                { self.fail("studio_video_identity"); return; }
                self.go(Stage::VideoReady);
            }
            Stage::VideoReady => {
                if !ready { return; }
                if studio.get_tab() != 2 || studio.get_k_game_id().as_str() != self.game
                    || !studio.get_v_game_selected() || studio.get_v_region_authorized()
                { self.fail("studio_video_authority"); return; }
                self.go(Stage::Return);
                action(ui, "studio-tab", "1");
            }
            Stage::Return => {
                if !ready || studio.get_tab() != 1 || studio.get_k_game_id().is_empty() { return; }
                if studio.get_k_game_id().as_str() != self.game || !game_matches(ui, &self.game)
                    || entry_id(ui).as_deref() != Some(self.entry.as_str())
                    || studio.get_k_dirty() || studio.get_k_editing() || studio.get_k_reviewing()
                    || studio.get_v_region_authorized() || desk.get_dirty() || desk.get_record_dirty()
                { self.fail("studio_return_identity"); return; }
                self.go(Stage::Returned);
            }
            Stage::Returned => {
                if !ready { return; }
                if desk.get_dirty() || desk.get_record_dirty() || studio.get_k_dirty()
                    || studio.get_v_region_authorized() || desk.get_confirming()
                { self.fail("studio_exit_state"); return; }
                self.completed = true;
                self.go(Stage::Done);
                action(ui, "exit", "");
            }
            Stage::Done => {}
        }
    }
}

pub(super) fn run(zip: PathBuf) {
    // The outer probe has already checked the fixed home and bundle trees.
    let hosted = std::env::var_os("GITHUB_ACTIONS").as_deref() == Some(std::ffi::OsStr::new("true"))
        && std::env::var_os("RUNNER_ENVIRONMENT").as_deref() == Some(std::ffi::OsStr::new("github-hosted"))
        && std::env::var_os("RUNNER_OS").as_deref() == Some(std::ffi::OsStr::new(if cfg!(windows) { "Windows" } else { "Linux" }));
    let root = zip.parent().map(|home| home.join("studio"));
    let Some(root) = root.filter(|p| hosted && plain_file(&zip) == Ok(true) && absent(p)) else {
        eprintln!("SHADOWPLAYER_JOURNEY_FAILED studio_environment");
        std::process::exit(1);
    };
    let probe = Rc::new(RefCell::new(Probe {
        stage: Stage::Profile, started: Instant::now(), entered: Instant::now(),
        root, game: String::new(), entry: String::new(), failure: None, completed: false,
    }));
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
        println!("SHADOWPLAYER_JOURNEY_STUDIO_OK");
    } else {
        eprintln!("SHADOWPLAYER_JOURNEY_FAILED {}", probe.failure.unwrap_or("studio_shutdown"));
        std::process::exit(1);
    }
}
