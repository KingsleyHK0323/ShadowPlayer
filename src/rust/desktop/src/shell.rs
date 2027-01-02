//! Desktop coordination. All UI and permission transitions run on the UI thread.
//! OpenAI-Codex_ZipGateAI
//! OpenAI-Codex_PracticeFeedbackAF
//! OpenAI-Codex_ManualGateAC
//! OpenAI-Codex_native111_shell
//! OpenAI-Codex_native111_focus
//! OpenAI-Codex_native111_shell_wiring
//! OpenAI-Codex_native111_shell_guard
//! OpenAI-Codex_native111_shell_ledger
//! OpenAI-Codex_native111_shell_update_intent
//! OpenAI-Codex_TeachSource
//! OpenAI-Codex_VisualShell
//! OpenAI-Codex_MonitorStatus
//! OpenAI-Codex_WorkspaceLifecycle
//! OpenAI-Codex_DirectionRevocation
//! OpenAI-Codex_CanvasSession
//! OpenAI-Codex_LiveStatus
//! OpenAI-Codex_InputFlow
//! OpenAI-Codex_TeachGate
//! OpenAI-Codex_SourceCode02
//! OpenAI-Codex_BatchShell52
//! OpenAI-Codex_NeutralPauseAQ
//! OpenAI-Codex_PenCanvasX
//! OpenAI-Codex_SourceCode01
//! OpenAI-Codex_SourceCode01_Runtime
//! OpenAI-Codex_main_rules

#[path = "v3_library.rs"]
mod v3_library;
#[path = "v3_evaluation.rs"]
mod v3_evaluation;
#[path = "v3_panels.rs"]
mod v3_panels;
#[path = "v3_data.rs"]
mod v3_data;
#[path = "v3_preferences.rs"]
mod v3_preferences;
#[path = "v3_runtime.rs"]
pub(crate) mod v3_runtime;
#[path = "v3_guidance.rs"]
mod v3_guidance;
#[path = "canvas_input.rs"]
mod canvas_input;
#[cfg(target_os = "linux")]
#[path = "canvas_x11.rs"]
mod canvas_x11;
use canvas_input::{CanvasInput, PointerEffect};
use crate::cadence::Rates;
use crate::messages::tr;
use crate::{devices::Devices, monitor::Monitor, practice::{Practice, PracticeView}, profile::Profile};
use crate::{worker::Worker, workspace::Workspace, Desk, DeskWindow};
use serde_json::json;
use slint::winit_030::{winit, EventResult, WinitWindowAccessor};
use slint::{ComponentHandle, Timer, TimerMode};
use std::cell::{Cell, RefCell};
use std::collections::VecDeque;
use std::rc::Rc;
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

#[derive(Clone, Copy, Default)]
struct WorkspaceChanges {
    workspace: bool,
    record: bool,
    visual: bool,
}

impl WorkspaceChanges {
    fn read(ui: &DeskWindow) -> Self {
        let desk = ui.global::<Desk>();
        Self { workspace: desk.get_dirty(), record: desk.get_record_dirty(), visual: desk.get_visual_dirty() }
    }
    fn merge(self, other: Self) -> Self {
        Self { workspace: self.workspace || other.workspace, record: self.record || other.record, visual: self.visual || other.visual }
    }
    fn publish(self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        desk.set_dirty(self.workspace);
        desk.set_record_dirty(self.record);
        desk.set_visual_dirty(self.visual);
    }
}

struct Shell {
    guidance: v3_guidance::GuidanceController,
    panels: v3_panels::PanelController,
    data_centre: v3_data::DataController,
    preferences: v3_preferences::PreferencesController,
    runtime: Option<v3_runtime::RuntimeBus>,
    runtime_generation: Option<u64>,
    runtime_failed: bool,
    runtime_busy: bool,
    stop_notice: StopNotice,
    revocation_pending_queue_clear: bool,
    was_consented: bool,
    library: v3_library::LibraryController,
    evaluation: v3_evaluation::EvaluationController,
    // The last reconciled, confirmed game identity. Never derive it from a name.
    game_key: String,
    // Preserve each stopped workspace in its own context during this session.
    contexts: std::collections::HashMap<String, (Practice, Workspace, WorkspaceChanges)>,
    retiring_changes: Option<WorkspaceChanges>,
    library_review: Option<&'static str>,
    practice: Practice,
    workspace: Workspace,
    monitor: Monitor,
    profile: Profile,
    devices: Devices,
    training: Worker,
    training_id: Option<u64>,
    training_open: bool,
    training_sync: Cell<Option<(i32, bool, bool, Instant)>>,
    retired: Vec<JoinHandle<()>>,
    pending: Option<(String, String)>,
    rates: Rates,
    last_tick: Instant,
    keyboard: i32,
    pointer: i32,
    canvas: Rc<RefCell<CanvasInput>>,
    #[cfg(target_os = "linux")]
    pen_probe: Rc<RefCell<canvas_x11::WindowPenProbe>>,
    #[cfg(target_os = "linux")]
    window_focused: Rc<Cell<bool>>,
    canvas_effect: Rc<Cell<PointerEffect>>,
    pointer_conflict_pending: Rc<Cell<bool>>,
    last_input: Option<bool>,
    analog_at: Option<Instant>,
    analog: Option<f64>,
    controller_needs_neutral: bool,
    controller_session: bool,
    neutral_wait: Option<NeutralWait>,
    input_observed: bool,
    unsupported: Option<bool>,
    smoke: bool,
    exiting: bool,
    exit_after_direction: bool,
    exit_stop_ack: bool,
    exit_after_notice: bool,
}

fn say(ui: &DeskWindow, us: &str, gb: &str, hk: &str, tw: &str, cn: &str) {
    crate::messages::publish_status(ui, |lang| tr(lang, us, gb, hk, tw, cn));
}

// OpenAI-Codex_SourceCode01: A failed notification never restores authority.
const STOP_RETRY_WINDOW: Duration = Duration::from_secs(2);
const STOP_RETRY_INTERVAL: Duration = Duration::from_millis(250);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum StopNotice {
    Clear,
    Pending { deadline: Instant, retry_at: Instant },
    Failed,
}

impl StopNotice {
    fn begin(self, now: Instant) -> Self {
        if matches!(self, Self::Pending { .. }) { return self; }
        Self::Pending { deadline: now + STOP_RETRY_WINDOW, retry_at: now }
    }

    fn due(self, now: Instant) -> bool {
        matches!(self, Self::Pending { retry_at, .. } if now >= retry_at)
    }

    fn finish(self, result: Result<u64, v3_runtime::RuntimeError>, now: Instant) -> Self {
        match (self, result) {
            (Self::Pending { deadline, .. }, Err(v3_runtime::RuntimeError::Busy)) if now < deadline =>
                Self::Pending { deadline, retry_at: (now + STOP_RETRY_INTERVAL).min(deadline) },
            (Self::Pending { .. }, Ok(_)) => Self::Clear,
            (Self::Pending { .. }, Err(_)) => Self::Failed,
            (state, _) => state,
        }
    }

    fn needs_warning(self) -> bool { self != Self::Clear }
}

#[cfg(test)]
mod stop_notice_tests {
    use super::{StopNotice, STOP_RETRY_INTERVAL, STOP_RETRY_WINDOW};
    use super::v3_runtime::RuntimeError;
    use std::time::Instant;

    #[test]
    fn busy_retries_are_bounded_and_do_not_extend_the_deadline() {
        let now = Instant::now();
        let notice = StopNotice::Clear.begin(now);
        let retry = notice.finish(Err(RuntimeError::Busy), now);
        assert!(!retry.due(now));
        assert!(retry.due(now + STOP_RETRY_INTERVAL));
        assert_eq!(retry.begin(now + STOP_RETRY_INTERVAL), retry);
        assert_eq!(retry.finish(Err(RuntimeError::Busy), now + STOP_RETRY_WINDOW), StopNotice::Failed);
    }

    #[test]
    fn failure_requires_explicit_retry_and_success_clears_the_warning() {
        let now = Instant::now();
        let failed = StopNotice::Clear.begin(now).finish(Err(RuntimeError::Unavailable), now);
        assert!(failed.needs_warning());
        assert!(!failed.due(now + STOP_RETRY_WINDOW));
        let retry = failed.begin(now);
        assert!(retry.due(now));
        assert_eq!(retry.finish(Ok(7), now), StopNotice::Clear);
    }
}

fn confirmation_is_current(confirming: bool, pending: bool, answer: &str) -> bool {
    confirming && pending && answer == "yes"
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum ExitChanges { None, Workspace, Visual, Both }

fn exit_changes(workspace: bool, visual: bool, evaluation: bool, library: bool) -> ExitChanges {
    match (workspace || evaluation || library, visual) {
        (false, false) => ExitChanges::None,
        (true, false) => ExitChanges::Workspace,
        (false, true) => ExitChanges::Visual,
        (true, true) => ExitChanges::Both,
    }
}

fn exit_confirmation_needed(changes: ExitChanges, confirmed: bool) -> bool {
    changes != ExitChanges::None && !confirmed
}

// A cancellation supersedes any queued positive answer to the current prompt.
// A submitted workspace write must finish before navigation or exit.
// Stop and focus loss still revoke interactive capabilities immediately.
fn workspace_write_blocks(writing: bool, op: &str) -> bool {
    writing && !matches!(op, "stop" | "blur" | "language")
}

fn workspace_transfer_action(op: &str) -> bool {
    matches!(op, "transfer-item" | "transfer-apply" | "transfer-cancel"
        | "import-plan" | "export-plan" | "reload-file")
}

fn workspace_write_wait(ui: &DeskWindow) {
    say(ui, "A workspace write is in progress. Wait for its result before changing pages or closing.",
        "A workspace write is in progress. Wait for its result before changing pages or closing.",
        "工作區正在寫入。請等候結果後再切頁或關閉。",
        "工作區正在寫入。請等候結果後再切頁或關閉。",
        "工作区正在写入。请等待结果后再切页或关闭。");
}

// OpenAI-Codex_main_rules: A submitted data operation must retain its receipt.
fn data_write_blocks(writing: bool, op: &str) -> bool {
    writing && matches!(op, "page" | "exit" | "decline" | "exit-after-stop-warning")
}

fn data_write_wait(ui: &DeskWindow) {
    say(ui, "A data operation is pending. Wait for its result before changing context or closing.",
        "A data operation is pending. Wait for its result before changing context or closing.",
        "資料操作尚未完成。請等候結果後再切換環境或關閉。",
        "資料操作尚未完成。請等候結果後再切換環境或結束。",
        "数据操作尚未完成。请等待结果后再切换环境或关闭。");
}

// OpenAI-Codex_ResetUiAS: Only a reset prompt can retire the onboarding reset plan.
fn reset_prompt(pending: Option<&(String, String)>) -> bool {
    pending.is_some_and(|(op, value)| op == "reset" && value.is_empty())
}

fn confirmation_cancel_preempts(confirming: bool, op: &str, value: &str) -> bool {
    confirming && op == "confirm" && value == "no"
}

// Opening a review or cancelling it does not change the current game.
fn changes_game(op: &str, review: Option<&str>) -> bool {
    op == "lib-revoke" || (op == "lib-confirm" && matches!(review, Some("lib-select" | "lib-load")))
}

fn preferences_route(op: &str, page: i32) -> bool {
    if op.starts_with("prefs-home-") { page == 0 }
    else { op.starts_with("prefs-") && page == 6 }
}

// The source identity remains part of every live authorization. Only the
// immutable game portion is used to retain data across entries for one game.
fn game_identity(key: &str) -> Option<&str> {
    let (game, source) = key.rsplit_once(".s")?;
    let hex = game.strip_prefix("g1.")?;
    if key.len() > 64 || hex.len() != 32
        || !hex.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        || source.is_empty() || source.starts_with('0')
        || !source.bytes().all(|b| b.is_ascii_digit())
        || source.parse::<u32>().ok().filter(|n| *n != 0).is_none()
    {
        return None;
    }
    Some(game)
}

fn emergency_allows(op: &str, value: &str, pending_exit: bool) -> bool {
    matches!(op, "exit" | "decline") || (op == "unlock-emergency" && value.is_empty())
        || (op == "confirm" && pending_exit)
}

#[cfg(test)]
mod runtime_context_tests {
    use super::{changes_game, emergency_allows, game_identity, preferences_route};

    #[test]
    fn preferences_are_routed_only_to_their_own_page() {
        for page in 0..=10 {
            assert_eq!(preferences_route("prefs-home-save", page), page == 0);
            assert_eq!(preferences_route("prefs-home-cancel", page), page == 0);
            assert_eq!(preferences_route("prefs-category", page), page == 6);
            assert!(!preferences_route("page", page));
        }
    }

    #[test]
    fn game_identity_requires_canonical_source() {
        let game = "g1.0123456789abcdef0123456789abcdef";
        assert_eq!(game_identity(&format!("{game}.s1")), Some(game));
        assert_eq!(game_identity(&format!("{game}.s4294967295")), Some(game));
        for suffix in ["", ".s0", ".s01", ".s4294967296", ".s-1", ".s1x"] {
            assert!(game_identity(&format!("{game}{suffix}")).is_none());
        }
        assert!(game_identity("g1.0123456789ABCDEF0123456789abcdef.s1").is_none());
    }

    #[test]
    fn reviews_do_not_stop_work_until_confirmed() {
        assert!(!changes_game("lib-select", None));
        assert!(!changes_game("lib-cancel", Some("lib-select")));
        assert!(!changes_game("lib-confirm", Some("lib-save")));
        assert!(changes_game("lib-confirm", Some("lib-select")));
        assert!(changes_game("lib-confirm", Some("lib-load")));
        assert!(changes_game("lib-revoke", None));
    }

    #[test]
    fn emergency_allows_only_unlock_and_exit_flow() {
        assert!(emergency_allows("exit", "", false));
        assert!(emergency_allows("confirm", "yes", true));
        assert!(emergency_allows("unlock-emergency", "", false));
        assert!(!emergency_allows("confirm", "yes", false));
        assert!(!emergency_allows("teach", "", false));
        assert!(!emergency_allows("eval-resume", "", false));
        assert!(!emergency_allows("unlock-emergency", "unexpected", false));
    }
}

// A pending local profile recheck never consumes or queues a positive answer.
fn settings_profile_prompt(page: i32, pending: Option<&(String, String)>) -> bool {
    page == 6 && pending.is_some_and(|(op, value)| matches!(
        (op.as_str(), value.as_str()),
        ("check" | "forget" | "download" | "install", "") | ("updates", "true")
    ))
}

fn confirmation_waits_for_profile(page: i32, confirming: bool, busy: bool,
                                  pending: Option<&(String, String)>, answer: &str) -> bool {
    confirming && busy && answer == "yes" && settings_profile_prompt(page, pending)
}

fn settings_revocation(page: i32, consented: bool, reset: bool, op: &str, value: &str) -> bool {
    page == 6 && consented && !reset && op == "updates" && value == "false"
}

fn is_settings_revocation(ui: &DeskWindow, op: &str, value: &str) -> bool {
    let desk = ui.global::<Desk>();
    settings_revocation(desk.get_page(), desk.get_consented(), desk.get_reset_required(), op, value)
}

fn analog_expired(at: Option<Instant>, now: Instant) -> bool {
    at.is_some_and(|at| now.saturating_duration_since(at) > Duration::from_millis(100))
}

// Only the active, unconfirmed Teach canvas can accept a pointer session.
fn canvas_active(page: i32, running: bool, paused: bool, confirming: bool, consented: bool) -> bool {
    page == 2 && running && !paused && !confirming && consented
}

// A Winit release without a matching XI receipt cannot continue the gesture.
#[cfg(target_os = "linux")]
fn checked_pen_hold(hold: canvas_x11::PenHold, window_release: bool) -> canvas_x11::PenHold {
    if window_release && hold == canvas_x11::PenHold::Active {
        canvas_x11::PenHold::Invalid
    } else { hold }
}

fn defer_canvas_effect(pending: &Cell<PointerEffect>, effect: PointerEffect) {
    match effect {
        PointerEffect::Interrupt | PointerEffect::Unsupported => pending.set(PointerEffect::Interrupt),
        PointerEffect::Release if pending.get() == PointerEffect::None => pending.set(PointerEffect::Release),
        _ => {}
    }
}

// Explicit intents are idempotent; the empty value retains the legacy toggle.
fn pause_intent(value: &str, running: bool, paused: bool) -> Option<bool> {
    if !running { return None; }
    let target = match value {
        "pause" => true,
        "resume" => false,
        "" => !paused,
        _ => return None,
    };
    (target != paused).then_some(target)
}

// Controller bindings occupy bits 4 through 13; the first four are manual sources.
fn controller_selected(selected: i32) -> bool {
    selected & 0x3ff0 != 0
}

fn input_overlap(keyboard: i32, pointer: i32, analog: Option<f64>) -> bool {
    (keyboard != 0 && pointer != 0)
        || ((keyboard != 0 || pointer != 0) && analog.is_some_and(|value| value != 0.0))
}

fn manual_allowed(keyboard: bool, selected: i32, active: bool) -> bool {
    active && selected & (if keyboard { 1 } else { 0b1110 }) != 0
}

fn conflict_input(value: &str, keyboard: bool, selected: i32, active: bool) -> bool {
    value == "conflict" && manual_allowed(keyboard, selected, active)
}

// A release is evidence only when this source was previously held.
fn accepts_direction_input(dir: i32, previous: i32, allowed: bool, active: bool) -> bool {
    allowed && active && (-1..=1).contains(&dir) && (dir != 0 || previous != 0)
}

// OpenAI-Codex_TeachSource: simultaneous sources cannot be attributed to one device.
fn manual_choice(keyboard: i32, pointer: i32, last: Option<bool>, changed_keyboard: bool)
    -> Option<(i32, bool)>
{
    if keyboard != 0 && pointer != 0 {
        return None;
    }
    Some(match last {
        Some(true) if keyboard != 0 => (keyboard, true),
        Some(false) if pointer != 0 => (pointer, false),
        _ if keyboard != 0 => (keyboard, true),
        _ if pointer != 0 => (pointer, false),
        _ => (0, changed_keyboard),
    })
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum NeutralAction { StartTeach, ResumeTeach }

#[derive(Clone, Copy)]
struct NeutralWait {
    action: NeutralAction,
    selected: i32,
    since: Instant,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum NeutralDecision { Wait, Ready, Reject }

// A new request must produce a fresh, complete poll; a forced release is not evidence.
fn neutral_decision(since: Instant, observation: Option<(f64, Instant)>,
                    failed: bool, now: Instant) -> NeutralDecision {
    if failed { return NeutralDecision::Reject; }
    let Some((value, started)) = observation else { return NeutralDecision::Wait };
    if started < since || analog_expired(Some(started), now) || started > now
        || !value.is_finite() || !(-1.0..=1.0).contains(&value) {
        return NeutralDecision::Reject;
    }
    if value == 0.0 { NeutralDecision::Ready } else { NeutralDecision::Wait }
}

fn neutral_context(action: NeutralAction, page: i32, consented: bool, confirming: bool,
                   selected: i32, expected: i32, bindings_ready: bool,
                   running: bool, paused: bool) -> bool {
    page == 2 && consented && !confirming && controller_selected(selected)
        && selected == expected && bindings_ready
        && match action {
            NeutralAction::StartTeach => !running && !paused,
            NeutralAction::ResumeTeach => running && paused,
        }
}

fn teaching_controls_ready(selected: i32, bindings_ready: bool) -> bool {
    selected > 0 && bindings_ready
}

fn advance_practice(imitate: bool, input_observed: bool) -> bool {
    imitate || input_observed
}

fn direction(value: &str) -> Option<i32> {
    match value {
        "-1" => Some(-1),
        "0" => Some(0),
        "1" => Some(1),
        _ => None,
    }
}

impl Shell {
    fn new(smoke: bool) -> Self {
        Self {
            guidance: Default::default(),
            panels: Default::default(),
            data_centre: Default::default(),
            preferences: Default::default(),
            runtime: None,
            runtime_generation: None,
            runtime_failed: false,
            runtime_busy: false,
            stop_notice: StopNotice::Clear,
            revocation_pending_queue_clear: false,
            was_consented: false,
            library: Default::default(),
            evaluation: Default::default(),
            game_key: String::new(),
            contexts: Default::default(),
            retiring_changes: None,
            library_review: None,
            practice: Practice::default(),
            workspace: Workspace::default(),
            monitor: Monitor::default(),
            profile: Profile::default(),
            devices: Devices::default(),
            training: Worker::default(),
            training_id: None,
            training_open: false,
            training_sync: Cell::new(None),
            retired: Vec::new(),
            pending: None,
            rates: Rates::default(),
            last_tick: Instant::now(),
            keyboard: 0,
            pointer: 0,
            canvas: Rc::new(RefCell::new(CanvasInput::default())),
            #[cfg(target_os = "linux")]
            pen_probe: Rc::new(RefCell::new(canvas_x11::WindowPenProbe::default())),
            #[cfg(target_os = "linux")]
            window_focused: Rc::new(Cell::new(false)),
            canvas_effect: Rc::new(Cell::new(PointerEffect::None)),
            pointer_conflict_pending: Rc::new(Cell::new(false)),
            last_input: None,
            analog_at: None,
            analog: None,
            controller_needs_neutral: false,
            controller_session: false,
            neutral_wait: None,
            input_observed: false,
            unsupported: None,
            smoke,
            exiting: false,
            exit_after_direction: false,
            exit_stop_ack: false,
            exit_after_notice: false,
        }
    }

    fn initialize(&mut self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        desk.set_key_rate(i32::from(self.rates.key));
        desk.set_full_rate(i32::from(self.rates.full));
        desk.set_mode(1);
        if self.smoke {
            desk.set_consented(true);
        } else {
            self.profile.init(ui);
            self.preferences.sync(ui);
            self.guidance.sync(ui);
        }
        self.was_consented = desk.get_consented();
        self.sync_practice(ui);
        self.update_busy(ui);
    }

    // Bound active-round validation to four checks per second. State transitions
    // (including pause, stop and a new round) are checked immediately.
    fn changed_training_flags(&self, view: PracticeView, now: Instant) -> Option<(bool, bool)> {
        if let Some((samples, running, paused, checked_at)) = self.training_sync.get() {
            if (samples, running, paused) == (view.samples, view.running, view.paused) { return None; }
            if running && !paused && view.running && !view.paused
                && now.saturating_duration_since(checked_at) < Duration::from_millis(250)
            { return None; }
        }
        let ready = self.practice.training_ready();
        let needs_variety = !ready && self.practice.samples_need_variety();
        self.training_sync.set(Some((view.samples, view.running, view.paused, now)));
        Some((ready, needs_variety))
    }

    fn sync_practice(&self, ui: &DeskWindow) {
        let view = self.practice.snapshot();
        let desk = ui.global::<Desk>();
        desk.set_player_x(view.player_x);
        desk.set_object_x(view.object_x);
        desk.set_object_y(view.object_y);
        desk.set_samples(view.samples);
        desk.set_imitation_supported(view.imitation_supported);
        desk.set_imitation_insufficient(view.imitation_insufficient);
        desk.set_imitation_conflicting(view.imitation_conflicting);
        desk.set_teach_pending(view.teach_pending);
        if let Some((ready, needs_variety)) = self.changed_training_flags(view, Instant::now()) {
            desk.set_training_ready(ready);
            desk.set_samples_need_variety(needs_variety);
        }
        desk.set_hits(view.hits);
        desk.set_rounds(view.rounds);
        desk.set_trained(view.trained);
        if matches!(desk.get_page(), 2 | 3) {
            desk.set_running(view.running);
            desk.set_paused(view.paused);
        }
    }

    fn update_busy(&self, ui: &DeskWindow) {
        let busy = self.training.busy()
            || (!self.smoke
                && (self.workspace.busy() || self.data_centre.busy() || self.monitor.busy()
                    || self.profile.busy() || self.devices.blocks_controls()));
        ui.global::<Desk>().set_busy(busy);
    }

    fn clear_input(&mut self) {
        #[cfg(target_os = "linux")]
        self.pen_probe.borrow_mut().revoke();
        self.canvas.borrow_mut().revoke();
        self.canvas_effect.set(PointerEffect::None);
        self.pointer_conflict_pending.set(false);
        self.keyboard = 0;
        self.pointer = 0;
        self.last_input = None;
        self.analog_at = None;
        self.analog = None;
        self.input_observed = false;
        self.practice.set_input(0);
    }

    fn observe_input(&mut self) {
        if !self.input_observed {
            // Do not count the interval before the first observed input.
            self.last_tick = Instant::now();
            self.input_observed = true;
        }
    }

    fn apply_input(&mut self, changed_keyboard: bool) {
        if input_overlap(self.keyboard, self.pointer, self.analog) {
            return;
        }
        // Keep the source of the effective input, including a verified release.
        match manual_choice(self.keyboard, self.pointer, self.last_input, changed_keyboard) {
            Some((value, keyboard)) => self.practice.set_manual_input(value, keyboard),
            None => {},
        }
    }

    fn observe_controller(&mut self, value: f64, started: Instant) -> bool {
        self.analog = Some(value);
        self.analog_at = Some(started);
        if self.controller_needs_neutral {
            if value != 0.0 { return false; }
            self.controller_needs_neutral = false;
        }
        if input_overlap(self.keyboard, self.pointer, self.analog) {
            return false;
        }
        self.observe_input();
        // A neutral controller must not replace a held manual input.
        if self.keyboard == 0 && self.pointer == 0 {
            self.practice.set_analog(value);
        }
        true
    }

    fn begin_neutral_wait(&mut self, ui: &DeskWindow, action: NeutralAction) {
        let selected = ui.global::<Desk>().get_selected_devices();
        self.clear_input();
        // Retire any earlier poll before accepting evidence for this explicit request.
        if !self.smoke { self.devices.stop(ui); }
        self.neutral_wait = Some(NeutralWait { action, selected, since: Instant::now() });
        say(ui, "Release all selected controllers to continue.", "Release all selected controllers to continue.",
            "請放開所有已選控制器以繼續。", "請放開所有已選控制器以繼續。", "请松开所有已选控制器以继续。");
    }

    fn cancel_neutral_wait(&mut self, ui: &DeskWindow) {
        if self.neutral_wait.take().is_some() && !self.smoke { self.devices.stop(ui); }
    }

    fn poll_neutral_wait(&mut self, ui: &DeskWindow) {
        let Some(wait) = self.neutral_wait else { return };
        let desk = ui.global::<Desk>();
        let view = self.practice.snapshot();
        let selected = desk.get_selected_devices();
        let current = neutral_context(wait.action, desk.get_page(), desk.get_consented(),
            desk.get_confirming(), selected, wait.selected, self.devices.bindings_ready(selected),
            view.running, view.paused);
        if !current || self.smoke {
            self.cancel_neutral_wait(ui);
            return;
        }
        // Devices polls only in the live Teach context. Publish no practice state while
        // temporarily supplying that polling context, and restore it before returning.
        let running = desk.get_running();
        let paused = desk.get_paused();
        desk.set_running(true);
        desk.set_paused(false);
        self.devices.tick(ui);
        desk.set_paused(paused);
        desk.set_running(running);
        let observation = self.devices.take_observation();
        let failed = self.devices.polling_failed(selected);
        match neutral_decision(wait.since, observation, failed, Instant::now()) {
            NeutralDecision::Wait => {},
            NeutralDecision::Reject => {
                self.cancel_neutral_wait(ui);
                say(ui, "Controller input could not be verified. Check the binding and try again.",
                    "Controller input could not be verified. Check the binding and try again.",
                    "無法核實控制器輸入。請檢查綁定後再試。", "無法確認控制器輸入。請檢查綁定後再試。",
                    "无法核实控制器输入。请检查绑定后重试。");
            }
            NeutralDecision::Ready => {
                self.neutral_wait = None;
                self.clear_input();
                self.controller_needs_neutral = false;
                self.controller_session = true;
                match wait.action {
                    NeutralAction::StartTeach => { self.practice.start(false); },
                    NeutralAction::ResumeTeach => self.practice.pause(false),
                }
                self.last_tick = Instant::now();
                say(ui, "Running.", "Running.", "進行中。", "進行中。", "进行中。");
                self.sync_practice(ui);
            }
        }
    }
    fn pause_input_state(&mut self) {
        // A held controller must return to neutral before it can supply new samples.
        self.controller_needs_neutral |= self.controller_session || self.analog.is_some();
        self.clear_input();
        self.practice.pause(true);
    }

    fn pause_input(&mut self, ui: &DeskWindow, overlap: bool) {
        let controller_conflict = !self.smoke && self.devices.input_conflict();
        self.controller_needs_neutral |= controller_conflict;
        self.pause_input_state();
        if !self.smoke { self.devices.stop(ui); }
        if overlap {
            say(ui, "Input directions or sources conflict. Practice paused. Release the controls, then resume.",
                "Input directions or sources conflict. Practice paused. Release the controls, then resume.",
                "方向或輸入來源有衝突。練習已暫停。請放開控制後繼續。",
                "方向或輸入來源有衝突。練習已暫停。請放開控制後繼續。",
                "方向或输入来源有冲突。练习已暂停。请松开控制后继续。");
        } else if controller_conflict {
            say(ui, "Controller directions conflict. Practice paused. Release the controls, then resume.",
                "Controller directions conflict. Practice paused. Release the controls, then resume.",
                "控制器方向輸入衝突。練習已暫停。請放開控制後繼續。",
                "控制器方向輸入衝突。練習已暫停。請放開控制後繼續。",
                "控制器方向输入冲突。练习已暂停。请松开控制后继续。");
        } else {
            say(ui, "Controller input failed or expired. Practice paused. Check the binding, then resume.",
                "Controller input failed or expired. Practice paused. Check the binding, then resume.",
                "控制器輸入失敗或已逾期。練習已暫停。請檢查綁定後繼續。",
                "控制器輸入失敗或已逾期。練習已暫停。請檢查綁定後繼續。",
                "控制器输入失败或已过期。练习已暂停。请检查绑定后继续。");
        }
        self.sync_practice(ui);
    }

    // A verified pointer release must leave an independently held keyboard alone.
    fn release_pointer(&mut self) {
        if self.pointer != 0 {
            self.pointer = 0;
            self.apply_input(false);
        }
    }

    // A pen hold must remain verifiable before it can move the practice state.
    #[cfg(target_os = "linux")]
    fn check_pen_hold(&mut self, ui: &DeskWindow) -> bool {
        if !self.canvas.borrow().has_pen_contact() { return true; }
        let desk = ui.global::<Desk>();
        let view = self.practice.snapshot();
        let selected = desk.get_selected_devices();
        let active = !self.smoke && self.window_focused.get() && selected & 8 != 0
            && canvas_active(desk.get_page(), view.running, view.paused,
                desk.get_confirming(), desk.get_consented());
        let hold = if active { checked_pen_hold(self.pen_probe.borrow_mut().pen_hold(), false) }
            else { canvas_x11::PenHold::Invalid };
        if hold == canvas_x11::PenHold::Active { return true; }
        let effect = self.canvas.borrow_mut().end_pen(hold == canvas_x11::PenHold::Released, selected);
        self.pen_probe.borrow_mut().revoke();
        defer_canvas_effect(&self.canvas_effect, effect);
        self.apply_canvas_effect(ui);
        false
    }

    fn take_pointer_conflict(&self, active: bool) -> bool {
        self.pointer_conflict_pending.replace(false) && active
    }

    fn apply_canvas_effect(&mut self, ui: &DeskWindow) {
        if (self.canvas_effect.get() != PointerEffect::None || self.pointer_conflict_pending.get())
            && self.check_runtime(ui)
        {
            self.canvas_effect.set(PointerEffect::None);
            self.pointer_conflict_pending.set(false);
            return;
        }
        let desk = ui.global::<Desk>();
        let view = self.practice.snapshot();
        let active = canvas_active(desk.get_page(), view.running, view.paused,
            desk.get_confirming(), desk.get_consented());
        // A conflict only stops Teach. It never consumes a press or supplies a direction.
        // A stop already admitted while active still pauses a running Teach round
        // if confirmation or consent changed before the shell could be borrowed.
        let teach_running = desk.get_page() == 2 && view.running && !view.paused;
        if self.take_pointer_conflict(teach_running) {
            self.pause_input(ui, true);
            return;
        }
        let effect = self.canvas_effect.replace(PointerEffect::None);
        if effect == PointerEffect::None || self.pointer == 0 { return; }
        if effect == PointerEffect::Release {
            if active { self.release_pointer(); } else { self.pointer = 0; }
        } else if active {
            self.pause_input_state();
            if !self.smoke { self.devices.stop(ui); }
            say(ui, "Pointer input was interrupted. Practice paused. Check the input, then resume and press again.",
                "Pointer input was interrupted. Practice paused. Check the input, then resume and press again.",
                "指標輸入已中斷。練習已暫停。檢查輸入後，請按繼續再重新按下。",
                "指標輸入已中斷。練習已暫停。檢查輸入後，請按繼續再重新按下。",
                "指针输入已中断。练习已暂停。检查输入后，请点击继续再重新按下。");
            self.sync_practice(ui);
        } else {
            self.pointer = 0;
        }
    }

    fn manual_direction(&mut self, dir: i32, keyboard: bool, selected: i32, active: bool) -> bool {
        let allowed = manual_allowed(keyboard, selected, active);
        let previous = if keyboard { self.keyboard } else { self.pointer };
        if !accepts_direction_input(dir, previous, allowed, active) {
            return false;
        }
        if keyboard { self.keyboard = dir; } else { self.pointer = dir; }
        if input_overlap(self.keyboard, self.pointer, self.analog) {
            // The caller pauses before any tick can record this combination.
            return true;
        }
        if dir != 0 { self.last_input = Some(keyboard); }
        self.observe_input();
        self.apply_input(keyboard);
        true
    }

    fn retire_training(&mut self) {
        self.training_id = None;
        if !self.training_open {
            return;
        }
        self.training_open = false;
        self.training.cancel();
        let mut worker = std::mem::take(&mut self.training);
        if let Ok(handle) = std::thread::Builder::new()
            .name("shadowplayer-training-close".into())
            .spawn(move || worker.close())
        {
            self.retired.push(handle);
        }
    }

    fn reap_training(&mut self) {
        let mut index = 0;
        while index < self.retired.len() {
            if self.retired[index].is_finished() {
                let _ = self.retired.swap_remove(index).join();
            } else {
                index += 1;
            }
        }
    }

    fn stop_interaction(&mut self, ui: &DeskWindow, pause: bool) {
        self.controller_needs_neutral |= self.controller_session || self.analog.is_some() || self.neutral_wait.is_some();
        self.cancel_neutral_wait(ui);
        if !pause { self.controller_session = false; }
        self.retire_training();
        self.unsupported = None;
        self.clear_input();
        if pause && self.practice.snapshot().running {
            self.practice.pause(true);
        } else {
            self.practice.stop();
        }
        if !self.smoke {
            if pause { self.monitor.focus_lost(ui); } else { self.monitor.stop(ui); }
            self.devices.stop(ui);
        }
        let desk = ui.global::<Desk>();
        desk.set_running(false);
        desk.set_paused(pause && self.practice.snapshot().paused);
        if matches!(desk.get_page(), 2 | 3) {
            self.sync_practice(ui);
        }
        self.update_busy(ui);
    }

    // Invalidate an unsubmitted transfer ticket before dropping its shell prompt.
    fn cancel_pending_prompt(&mut self, ui: &DeskWindow) {
        // OpenAI-Codex_ZipGateAI: Cancel only the matching workspace ZIP prompt.
        if !self.smoke {
            if let Some((op, path)) = self.pending.as_ref() {
                if op == "load" { self.workspace.cancel_zip_prompt(path); }
            }
        }
        if !self.smoke && matches!(self.pending.as_ref(), Some((op, _)) if op == "transfer-apply") {
            self.workspace.cancel_transfer_prompt(ui);
        }
        // OpenAI-Codex_ResetUiAS: Interrupting onboarding also retires its reset plan.
        let desk = ui.global::<Desk>();
        if !self.smoke && !desk.get_consented() && desk.get_reset_required() {
            self.profile.cancel_reset(ui);
        }
        self.pending = None;
        ui.global::<Desk>().set_confirming(false);
    }

    fn stop_activity(&mut self, ui: &DeskWindow) {
        self.cancel_pending_prompt(ui);
        self.stop_interaction(ui, false);
        if !self.smoke {
            self.workspace.stop(ui);
            self.profile.stop(ui);
            self.stop_extensions(ui);
        }
        self.update_busy(ui);
    }

    fn stop_extensions(&mut self, ui: &DeskWindow) {
        self.guidance.stop(ui);
        self.panels.stop(ui);
        self.data_centre.stop(ui);
        self.preferences.stop(ui);
    }

    fn sync_extensions(&mut self, ui: &DeskWindow) {
        self.guidance.sync(ui);
        self.panels.sync(ui);
        self.data_centre.sync(ui);
        self.preferences.sync(ui);
    }

    fn bind_runtime(&mut self) -> Result<(), v3_runtime::RuntimeError> {
        let bus = v3_runtime::RuntimeBus::open()?;
        let generation = bus.generation()?;
        self.runtime = Some(bus);
        self.runtime_generation = Some(generation);
        self.runtime_busy = false;
        self.runtime_failed = false;
        Ok(())
    }

    fn stop_for_runtime_failure(&mut self, ui: &DeskWindow) {
        if ui.global::<Desk>().get_emergency() { return; }
        self.emergency_stop_from(ui, false);
        say(ui, "The stop channel could not be verified. Emergency stop is active until you unlock and verify it again.",
            "The stop channel could not be verified. Emergency stop is active until you unlock and verify it again.",
            "無法核實停止通道。緊急停止持續生效，直至解除鎖定並重新核實。",
            "無法核實停止通道。緊急停止持續生效，直到解除鎖定並重新核實。",
            "无法核实停止通道。紧急停止持续生效，直至解锁并重新核实。");
    }

    fn check_runtime(&mut self, ui: &DeskWindow) -> bool {
        if self.smoke { return false; }
        let consented = ui.global::<Desk>().get_consented();
        if !self.was_consented && consented {
            self.preferences.sync(ui);
            self.guidance.sync(ui);
        }
        if self.was_consented && !consented {
            if !self.game_key.is_empty() {
                self.retiring_changes.get_or_insert_with(|| WorkspaceChanges::read(ui));
            }
            self.library_review = None;
            self.library.revoke(ui);
            self.stop_activity(ui);
            if !self.smoke { self.monitor.revoke_context(ui); }
            self.evaluation.stop(ui);
        }
        self.was_consented = consented;
        // Do not create runtime files before consent. An explicit stop may bind separately.
        if !consented && self.runtime.is_none() {
            self.runtime_busy = false;
            return false;
        }
        // An invalid channel stays latched until an explicit unlock rebinds it.
        if self.runtime_failed {
            if consented && !ui.global::<Desk>().get_emergency() {
                self.stop_for_runtime_failure(ui);
                return true;
            }
            return false;
        }
        if self.runtime.is_none() {
            if let Err(error) = self.bind_runtime() {
                self.runtime_busy = error == v3_runtime::RuntimeError::Busy;
                self.runtime_failed = !self.runtime_busy;
                if self.runtime_failed && consented && !ui.global::<Desk>().get_emergency() {
                    self.stop_for_runtime_failure(ui);
                }
                return true;
            }
        }
        let Some(bus) = self.runtime.as_ref() else { return true; };
        match bus.generation() {
            Ok(generation) => {
                self.runtime_busy = false;
                if self.runtime_generation.is_some_and(|old| generation < old) {
                    self.runtime_failed = true;
                    self.runtime = None;
                    self.stop_for_runtime_failure(ui);
                    return true;
                }
                let changed = self.runtime_generation.is_some_and(|old| old != generation);
                self.runtime_generation = Some(generation);
                if changed && !ui.global::<Desk>().get_emergency() {
                    self.emergency_stop_from(ui, false);
                }
                changed
            }
            Err(v3_runtime::RuntimeError::Busy) => {
                // A writer is active. Refuse new work for this turn and retry.
                self.runtime_busy = true;
                let view = self.practice.snapshot();
                if view.running && !view.paused {
                    self.pause_input_state();
                    if !self.smoke { self.devices.stop(ui); }
                    self.sync_practice(ui);
                }
                true
            }
            Err(_) => {
                // Losing the stop channel invalidates active interactive ownership.
                self.runtime = None;
                self.runtime_busy = false;
                self.runtime_failed = true;
                self.stop_for_runtime_failure(ui);
                true
            }
        }
    }

    // Revoke interactive capabilities before accepting any further action.
    // Submitted storage writes retain their owner and must drain normally.
    fn emergency_stop(&mut self, ui: &DeskWindow) {
        self.emergency_stop_from(ui, true);
    }

    fn emergency_stop_from(&mut self, ui: &DeskWindow, publish: bool) {
        let desk = ui.global::<Desk>();
        if !self.game_key.is_empty() {
            self.retiring_changes.get_or_insert_with(|| WorkspaceChanges::read(ui));
        }
        desk.set_emergency(true);
        self.revocation_pending_queue_clear = true;
        self.library_review = None;
        self.library.revoke(ui);
        self.cancel_pending_prompt(ui);
        self.stop_interaction(ui, true);
        if !self.smoke {
            self.monitor.revoke_context(ui);
            self.workspace.stop(ui);
            self.profile.stop(ui);
            self.stop_extensions(ui);
        }
        self.evaluation.stop(ui);
        self.update_busy(ui);
        say(ui, "Emergency stop is active. Unlock before starting any task again.",
            "Emergency stop is active. Unlock before starting any task again.",
            "緊急停止已啟用。解除鎖定後須逐項重新啟動。",
            "緊急停止已啟用。解除鎖定後須逐項重新啟動。",
            "紧急停止已启用。解锁后须逐项重新启动。");
        if publish && !self.smoke {
            self.exit_stop_ack = false;
            self.stop_notice = self.stop_notice.begin(Instant::now());
            self.publish_stop(ui);
        }
    }

    fn publish_stop(&mut self, ui: &DeskWindow) {
        let now = Instant::now();
        if !self.stop_notice.due(now) { return; }
        let result = if self.runtime.is_none() { self.bind_runtime() } else { Ok(()) }
            .and_then(|_| self.runtime.as_ref().ok_or(v3_runtime::RuntimeError::Unavailable))
            .and_then(|bus| bus.request_stop());
        let first_attempt = matches!(self.stop_notice, StopNotice::Pending { deadline, retry_at }
            if retry_at.checked_add(STOP_RETRY_WINDOW) == Some(deadline));
        self.stop_notice = self.stop_notice.finish(result, Instant::now());
        match result {
            Ok(generation) => {
                self.runtime_generation = Some(generation);
            }
            Err(_) if self.stop_notice == StopNotice::Failed => {
                // Keep the local stop latched and require a new explicit retry.
                self.runtime = None;
                self.runtime_failed = true;
                say(ui, "Local stop remains active. Notification to other instances could not be confirmed. Select Unlock stop to retry.",
                    "Local stop remains active. Notification to other instances could not be confirmed. Select Unlock stop to retry.",
                    "本機仍已急停。無法確認其他實例已收到通知。選擇解除急停可重試。",
                    "本機仍已急停。無法確認其他實例已收到通知。選擇解除急停可重試。",
                    "本机仍已急停。无法确认其他实例已收到通知。选择解锁可重试。");
            }
            Err(_) if !first_attempt => (),
            Err(_) => {
                say(ui, "Local stop is active. The channel is busy; notification will be retried.",
                    "Local stop is active. The channel is busy; notification will be retried.",
                    "本機已停止。通道暫忙，將重試通知其他實例。", "本機已停止。通道暫忙，將重試通知其他實例。",
                    "本机已停止。通道暂忙，将重试通知其他实例。");
            }
        }
    }

    // A game change is committed on the UI thread. Retire old work before
    // dispatching or polling again, and keep stopped data in its own context.
    fn workspace_changes(&self, ui: &DeskWindow) -> WorkspaceChanges {
        self.contexts.values().fold(
            WorkspaceChanges::read(ui).merge(self.retiring_changes.unwrap_or_default()),
            |changes, (_, _, retained)| changes.merge(*retained),
        )
    }

    fn reconcile_game(&mut self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        let mut key = desk.get_game_key().to_string();
        if !key.is_empty() && game_identity(&key).is_none() {
            self.library.revoke(ui);
            key.clear();
            self.emergency_stop(ui);
        }
        if key == self.game_key { return; }
        if !self.smoke && (self.workspace.write_pending() || self.data_centre.write_pending()) {
            // An unexpected identity change cannot transfer an in-flight write.
            if !desk.get_emergency() { self.emergency_stop(ui); }
            desk.set_game_key("".into());
            desk.set_game_name("".into());
            return;
        }
        let old_changes = WorkspaceChanges::read(ui).merge(self.retiring_changes.take().unwrap_or_default());
        self.stop_interaction(ui, false);
        if !self.smoke {
            self.monitor.revoke_context(ui);
            self.workspace.stop(ui);
            self.stop_extensions(ui);
        }
        self.evaluation.stop(ui);
        let old_changes = old_changes.merge(WorkspaceChanges::read(ui));
        let old_game = game_identity(&self.game_key).unwrap_or("").to_owned();
        let new_game = game_identity(&key).unwrap_or("").to_owned();
        if old_game == new_game {
            old_changes.publish(ui);
            self.game_key = key;
            self.evaluation.sync(ui);
            if !self.smoke { self.sync_extensions(ui); }
            return;
        }
        let old_practice = std::mem::take(&mut self.practice);
        let old_workspace = std::mem::take(&mut self.workspace);
        self.contexts.insert(old_game, (old_practice, old_workspace, old_changes));
        if let Some((practice, workspace, changes)) = self.contexts.remove(&new_game) {
            self.practice = practice;
            self.workspace = workspace;
            changes.publish(ui);
        } else {
            WorkspaceChanges::default().publish(ui);
        }
        self.game_key = key;
        self.evaluation.sync(ui);
        if !self.smoke { self.sync_extensions(ui); }
        self.training_sync.set(None);
        self.sync_practice(ui);
        self.update_busy(ui);
    }

    // An exit waits only for the bounded notification retry window. If it fails,
    // the user must acknowledge the remaining cross-instance risk before closing.
    fn wait_for_stop_notice_on_exit(&mut self, ui: &DeskWindow) -> bool {
        if !matches!(self.stop_notice, StopNotice::Pending { .. }) { return false; }
        self.exit_after_notice = true;
        say(ui, "Waiting briefly for the stop notification before closing.",
            "Waiting briefly for the stop notification before closing.",
            "正在短暫等候急停通知後關閉。", "正在短暫等候急停通知後關閉。", "正在短暂等待急停通知后关闭。");
        true
    }

    // Stop all new work while an already submitted direction finishes its paired release.
    fn defer_direction_exit(&mut self, ui: &DeskWindow, stop_ack: bool) -> bool {
        if self.smoke || !self.monitor.direction_pending() { return false; }
        self.stop_activity(ui);
        self.exit_after_direction = true;
        self.exit_stop_ack = stop_ack;
        say(ui, "Waiting for the direction receipt before closing.", "Waiting for the direction receipt before closing.",
            "正在等候方向回條後關閉。", "正在等候方向回條後關閉。", "正在等待方向回执后关闭。");
        true
    }

    fn shutdown(&mut self, ui: &DeskWindow) {
        self.exiting = true;
        self.exit_after_direction = false;
        self.exit_after_notice = false;
        self.library_review = None;
        self.library.revoke(ui);
        self.stop_activity(ui);
        if !self.smoke { self.monitor.revoke_context(ui); }
        self.evaluation.stop(ui);
        ui.global::<Desk>().set_confirming(false);
    }

    fn confirm(&mut self, ui: &DeskWindow, op: &str, value: &str) {
        if !self.smoke {
            if let Some((pending_op, path)) = self.pending.as_ref() {
                if pending_op == "load" { self.workspace.cancel_zip_prompt(path); }
            }
        }
        if matches!(self.pending.as_ref(), Some((op, _)) if op == "transfer-apply") {
            self.cancel_pending_prompt(ui);
        }
        if !self.smoke && matches!(self.pending.as_ref(), Some((op, _)) if op == "monitor-direction") {
            self.monitor.cancel_direction_prompt(ui);
        }
        self.clear_input();
        let desk = ui.global::<Desk>();
        self.pending = Some((op.to_owned(), value.to_owned()));
        if op == "exit-stop-warning" {
            let lang = desk.get_lang();
            desk.set_prompt(tr(lang, "Exit without confirmed stop notification?",
                "Exit without confirmed stop notification?", "未確認急停通知便退出？",
                "未確認急停通知便結束？", "未确认急停通知便退出？"));
            desk.set_prompt_detail(tr(lang,
                "This instance is stopped, but other instances may still be active. Cancel to retry notification, or exit anyway.",
                "This instance is stopped, but other instances may still be active. Cancel to retry notification, or exit anyway.",
                "本機已停止，但其他實例可能仍在運作。取消可重試通知，或選擇仍然退出。",
                "本機已停止，但其他實例可能仍在運作。取消可重試通知，或選擇仍然結束。",
                "本机已停止，但其他实例可能仍在运行。取消可重试通知，或选择仍然退出。"));
            desk.set_confirm_label(tr(lang, "Exit anyway", "Exit anyway", "仍然退出", "仍然結束", "仍然退出"));
            desk.set_confirming(true);
            return;
        }
        desk.set_prompt(tr(desk.get_lang(), "Discard unsaved changes?", "Discard unsaved changes?",
            "捨棄未儲存的變更？", "捨棄未儲存的變更？", "放弃未保存的更改？"));
        let lang = desk.get_lang();
        let exit_library_dirty = matches!(op, "exit" | "exit-after-stop-warning") && self.library.has_unsaved();
        let exit_evaluation_dirty = matches!(op, "exit" | "exit-after-stop-warning")
            && self.evaluation.has_unsaved();
        let changes = if matches!(op, "exit" | "exit-after-stop-warning") {
            let retained = self.workspace_changes(ui);
            exit_changes(retained.workspace || retained.record, retained.visual, exit_evaluation_dirty, exit_library_dirty)
        } else { ExitChanges::Workspace };
        desk.set_prompt_detail(if matches!(op, "exit" | "exit-after-stop-warning") {
            // OpenAI-Codex_main_rules: Name each unsaved source in the existing exit prompt.
            let mut sources = Vec::new();
            if exit_library_dirty { sources.push(tr(lang, "game library", "game library", "遊戲庫", "遊戲庫", "游戏库").to_string()); }
            if self.workspace_changes(ui).workspace || self.workspace_changes(ui).record { sources.push(tr(lang, "learning workspace", "learning workspace", "學習工作區", "學習工作區", "学习工作区").to_string()); }
            if exit_evaluation_dirty { sources.push(tr(lang, "evaluation", "evaluation", "評估", "評估", "评估").to_string()); }
            if self.workspace_changes(ui).visual { sources.push(tr(lang, "visual labels", "visual labels", "視覺標籤", "視覺標籤", "视觉标签").to_string()); }
            let separator = if (0..2).contains(&lang) { ", " } else { "、" };
            format!("{}{}{}", tr(lang, "Unsaved changes in ", "Unsaved changes in ", "尚未儲存：", "尚未儲存：", "尚未保存："),
                sources.join(separator), tr(lang, ". Cancel to return to editing, or discard all changes and exit.",
                    ". Cancel to return to editing, or discard all changes and exit.",
                    "。取消以返回編輯，或捨棄所有變更並退出。", "。取消以返回編輯，或捨棄所有變更並結束。",
                    "。取消以返回编辑，或放弃所有更改并退出。")).into()
        } else { match changes {
            ExitChanges::Both if exit_evaluation_dirty => tr(lang,
                "Evaluation changes and visual labels are unsaved. Cancel to return to editing, or discard all changes and exit.",
                "Evaluation changes and visual labels are unsaved. Cancel to return to editing, or discard all changes and exit.",
                "評估變更及視覺標籤尚未儲存。取消以返回編輯，或捨棄所有變更並退出。",
                "評估變更及視覺標籤尚未儲存。取消以返回編輯，或捨棄所有變更並退出。",
                "评估更改和视觉标签尚未保存。取消以返回编辑，或放弃所有更改并退出。"),
            ExitChanges::Workspace if exit_evaluation_dirty => tr(lang,
                "Evaluation changes are unsaved. Cancel to return to editing, or discard all changes and exit.",
                "Evaluation changes are unsaved. Cancel to return to editing, or discard all changes and exit.",
                "評估變更尚未儲存。取消以返回編輯，或捨棄所有變更並退出。",
                "評估變更尚未儲存。取消以返回編輯，或捨棄所有變更並退出。",
                "评估更改尚未保存。取消以返回编辑，或放弃所有更改并退出。"),
            ExitChanges::Visual => tr(lang,
                "Visual labels have unsaved changes. Cancel to return to editing, or discard all changes and exit.",
                "Visual labels have unsaved changes. Cancel to return to editing, or discard all changes and exit.",
                "視覺標籤有未儲存的變更。取消以返回編輯，或捨棄所有變更並退出。",
                "視覺標籤有未儲存的變更。取消以返回編輯，或捨棄所有變更並退出。",
                "视觉标签有未保存的更改。取消以返回编辑，或放弃所有更改并退出。"),
            ExitChanges::Both => tr(lang,
                "The learning workspace and visual labels have unsaved changes. Cancel to return to editing, or discard all changes and exit.",
                "The learning workspace and visual labels have unsaved changes. Cancel to return to editing, or discard all changes and exit.",
                "學習工作區及視覺標籤有未儲存的變更。取消以返回編輯，或捨棄所有變更並退出。",
                "學習工作區及視覺標籤有未儲存的變更。取消以返回編輯，或捨棄所有變更並退出。",
                "学习工作区和视觉标签有未保存的更改。取消以返回编辑，或放弃所有更改并退出。"),
            ExitChanges::Workspace if matches!(op, "exit" | "exit-after-stop-warning") => tr(lang,
                "The learning workspace has unsaved changes. Cancel to return to editing, or discard all changes and exit.",
                "The learning workspace has unsaved changes. Cancel to return to editing, or discard all changes and exit.",
                "學習工作區有未儲存的變更。取消以返回編輯，或捨棄所有變更並退出。",
                "學習工作區有未儲存的變更。取消以返回編輯，或捨棄所有變更並退出。",
                "学习工作区有未保存的更改。取消以返回编辑，或放弃所有更改并退出。"),
            _ => tr(lang,
                "The learning workspace has an unsaved editor draft or database record. Discard changes to continue, or cancel to keep editing.",
                "The learning workspace has an unsaved editor draft or database record. Discard changes to continue, or cancel to keep editing.",
                "學習工作區有未儲存的編輯草稿或資料庫記錄。捨棄變更後可繼續，或取消以繼續編輯。",
                "學習工作區有未儲存的編輯草稿或資料庫記錄。捨棄變更後可繼續，或取消以繼續編輯。",
                "学习工作区有未保存的编辑草稿或数据库记录。放弃更改后可继续，或取消以继续编辑。"),
        }});
        desk.set_confirm_label(if matches!(op, "exit" | "exit-after-stop-warning") {
            tr(lang, "Discard and exit", "Discard and exit", "捨棄並結束", "捨棄並結束", "放弃并退出")
        } else {
            tr(lang, "Discard and continue", "Discard and continue", "捨棄並繼續", "捨棄並繼續", "放弃并继续")
        });
        desk.set_confirming(true);
    }

    fn set_rates(&mut self, ui: &DeskWindow, rates: Rates, mode: i32) {
        if !self.monitor.configure(rates.key, rates.full) {
            return;
        }
        self.rates = rates;
        let desk = ui.global::<Desk>();
        desk.set_mode(mode);
        desk.set_key_rate(i32::from(rates.key));
        desk.set_full_rate(i32::from(rates.full));
    }

    fn dispatch(&mut self, ui: &DeskWindow, op: &str, value: &str) {
        // Emergency stop bypasses confirmations and in-flight write guards.
        if op == "emergency" && value.is_empty() {
            self.emergency_stop(ui);
            return;
        }
        // Cancelling a data review is safe even while another channel is busy.
        if !self.smoke && op == "data-cancel" && value.is_empty()
            && ui.global::<Desk>().get_page() == 10 && ui.global::<Desk>().get_consented()
        {
            self.data_centre.handle(ui, op, value);
            self.update_busy(ui);
            return;
        }
        // Internal exit confirmations cannot be invoked directly by UI actions.
        if matches!(op, "exit-stop-warning" | "exit-after-stop-warning") { return; }
        if !self.smoke && op == "unlock-emergency" && value.is_empty()
            && self.stop_notice.needs_warning()
        {
            if self.stop_notice == StopNotice::Failed {
                self.stop_notice = self.stop_notice.begin(Instant::now());
                self.publish_stop(ui);
            }
            // A successful retry still requires a separate explicit unlock.
            return;
        }
        if !self.smoke && op == "unlock-emergency" && value.is_empty() && self.runtime_failed {
            if self.bind_runtime().is_err() {
                say(ui, "The local stop channel could not be verified. Emergency lock remains active.",
                    "The local stop channel could not be verified. Emergency lock remains active.",
                    "無法核實本機停止通道。緊急鎖定仍然生效。", "無法核實本機停止通道。緊急鎖定仍然生效。",
                    "无法核实本地停止通道。紧急锁定仍然生效。");
                return;
            }
        }
        let blocked = self.check_runtime(ui);
        let exit_confirmation = op == "confirm"
            && self.pending.as_ref().is_some_and(|(operation, _)|
                matches!(operation.as_str(), "exit" | "exit-stop-warning" | "exit-after-stop-warning"));
        // Revocation and exit must remain available while the channel is busy.
        if blocked && !(matches!(op, "exit" | "decline" | "stop" | "blur")
            || exit_confirmation || (op == "panel-close" && matches!(value, "compact" | "compact-2" | "overlay")))
        {
            if self.runtime_busy && op != "eval-poll" {
                say(ui, "The stop channel is busy. No new action was started.",
                    "The stop channel is busy. No new action was started.",
                    "停止通道暫忙，未啟動新操作。", "停止通道暫忙，未啟動新操作。", "停止通道暂忙，未启动新操作。");
            }
            return;
        }
        // Closing a detached panel never grants access or starts work.
        if !self.smoke && op == "panel-close" && matches!(value, "compact" | "compact-2" | "overlay") {
            self.panels.handle(ui, op, value);
            return;
        }
        let desk = ui.global::<Desk>();
        if desk.get_emergency() {
            if op == "unlock-emergency" && value.is_empty() {
                desk.set_emergency(false);
                if !self.smoke && desk.get_page() == 10 { self.data_centre.sync(ui); }
                say(ui, "Unlocked. Start each task manually.", "Unlocked. Start each task manually.",
                    "已解除鎖定。請逐項手動啟動任務。", "已解除鎖定。請逐項手動啟動任務。", "已解锁。请逐项手动启动任务。");
                return;
            }
            // Exit and its own confirmation remain available while locked.
            let exit_confirmation = op == "confirm"
                && self.pending.as_ref().is_some_and(|(operation, _)|
                    matches!(operation.as_str(), "exit" | "exit-stop-warning" | "exit-after-stop-warning"));
            if !emergency_allows(op, value, exit_confirmation) { return; }
        }
        // Timer polling must not cancel neutral waits or consume confirmations.
        if op == "eval-poll" {
            if !self.smoke && value.is_empty() && desk.get_consented()
                && !desk.get_emergency() && !desk.get_confirming() && desk.get_page() == 9
                && desk.get_game_key().as_str() == self.game_key
            {
                self.evaluation.handle(ui, op, "");
            }
            return;
        }
        self.reconcile_game(ui);
        if self.exiting || self.exit_after_direction {
            return;
        }
        if self.neutral_wait.is_some() {
            // A new action cancels the old request; it cannot inherit a poll.
            self.cancel_neutral_wait(ui);
        }
        if op == "confirm" {
            let desk = ui.global::<Desk>();
            if confirmation_waits_for_profile(desk.get_page(), desk.get_confirming(),
                !self.smoke && self.profile.busy(), self.pending.as_ref(), value) {
                return;
            }
            self.clear_input();
            // Cancel the local recheck before releasing the confirmation.
            if value != "yes" && !self.smoke
                && settings_profile_prompt(desk.get_page(), self.pending.as_ref()) {
                self.profile.page_changed(ui);
            }
            let accepted = confirmation_is_current(desk.get_confirming(), self.pending.is_some(), value);
            let pending = self.pending.take();
            if !accepted && !self.smoke && reset_prompt(pending.as_ref()) {
                self.profile.cancel_reset(ui);
            }
            if !accepted && !self.smoke {
                if let Some((op, path)) = pending.as_ref() {
                    if op == "load" { self.workspace.cancel_zip_prompt(path); }
                }
            }
            if !accepted && !self.smoke
                && matches!(pending.as_ref(), Some((op, _)) if op == "transfer-apply")
            {
                self.workspace.cancel_transfer_prompt(ui);
            }
            if !desk.get_confirming() {
                return;
            }
            if !accepted && !self.smoke && matches!(pending.as_ref(), Some((op, _)) if op == "monitor-direction") {
                self.monitor.cancel_direction_prompt(ui);
            }
            desk.set_confirming(false);
            if accepted {
                if let Some((operation, argument)) = pending {
                    if operation == "exit-stop-warning" {
                        // Unsaved data still requires its own confirmation.
                        let retained = self.workspace_changes(ui);
                        if exit_confirmation_needed(exit_changes(retained.workspace || retained.record,
                            retained.visual, self.evaluation.has_unsaved(), self.library.has_unsaved()), false)
                        {
                            self.confirm(ui, "exit-after-stop-warning", "");
                        } else {
                            self.dispatch_inner(ui, "exit-after-stop-warning", "", true);
                        }
                    } else {
                        self.dispatch_inner(ui, &operation, &argument, true);
                    }
                }
            }
            return;
        }
        if op == "updates" && value == "false" {
            // Only an authorized Settings revocation can preempt a prompt.
            if !self.smoke && is_settings_revocation(ui, op, value) {
                self.pending = None;
                self.profile.page_changed(ui);
                ui.global::<Desk>().set_confirming(false);
                self.profile.handle(ui, op, value, false);
                self.update_busy(ui);
            }
            return;
        }
        if op == "stop" {
            self.stop_activity(ui);
            if !self.smoke && self.workspace.write_pending() {
                workspace_write_wait(ui);
            } else {
                say(ui, "Stopped.", "Stopped.", "已停止。", "已停止。", "已停止。");
            }
            return;
        }
        if op == "blur" {
            // OpenAI-Codex_SourceCode03
            if !self.smoke { self.workspace.focus_lost(ui); }
            if !self.smoke && ui.global::<Desk>().get_page() == 10 { self.data_centre.page_changed(ui); }
            let desk = ui.global::<Desk>();
            if !self.smoke && desk.get_page() == 6 {
                self.profile.page_changed(ui);
            }
            let active = self.practice.snapshot().running || self.training_id.is_some()
                || desk.get_authorized() || (!self.smoke && (self.monitor.busy() || self.devices.busy()));
            self.cancel_pending_prompt(ui);
            // Keep unrelated workspace and profile work running. Focus loss
            // revokes only interactive input/capture and the current training request.
            if active || (!self.smoke && desk.get_page() == 1) {
                self.stop_interaction(ui, true);
                say(ui, "Paused and access revoked after focus loss.", "Paused and access revoked after focus loss.",
                    "失去焦點，已暫停並撤銷存取。", "失去焦點，已暫停並撤銷存取。", "失去焦点，已暂停并撤销访问。");
            }
            return;
        }
        if op == "transfer-cancel" && value.is_empty() && !self.smoke
            && ui.global::<Desk>().get_page() == 5 && !self.workspace.write_pending()
            && matches!(self.pending.as_ref(), Some((op, _)) if op == "transfer-apply")
        {
            self.cancel_pending_prompt(ui);
            return;
        }
        if ui.global::<Desk>().get_confirming() {
            return;
        }
        self.dispatch_inner(ui, op, value, false);
    }

    fn dispatch_inner(&mut self, ui: &DeskWindow, op: &str, value: &str, confirmed: bool) {
        let desk = ui.global::<Desk>();
        if !self.smoke && data_write_blocks(self.data_centre.write_pending(), op) {
            if matches!(op, "exit" | "decline" | "exit-after-stop-warning") {
                self.stop_activity(ui);
            }
            data_write_wait(ui);
            return;
        }
        if !self.smoke && workspace_write_blocks(self.workspace.write_pending(), op) {
            if matches!(op, "exit" | "decline") {
                self.stop_activity(ui);
            }
            workspace_write_wait(ui);
            return;
        }
        // Workspace action values and confirmation are forwarded unchanged on page 5.
        if workspace_transfer_action(op) && desk.get_page() != 5 { return; }
        if op == "profile_check" && (desk.get_consented() || !value.is_empty() || confirmed) {
            return;
        }
        if op == "language" {
            if let Ok(lang) = value.parse::<i32>() {
                if (0..5).contains(&lang) && lang != desk.get_lang() {
                    desk.set_lang(lang);
                    if !self.smoke {
                        self.monitor.refresh_language(ui);
                        self.profile.handle(ui, "language", value, false);
                        self.profile.refresh(ui);
                    }
                    self.workspace.refresh_language(ui);
                    if !self.smoke {
                        self.library.sync(ui);
                        self.evaluation.sync(ui);
                        self.sync_extensions(ui);
                    }
                }
            }
            return;
        }
        if matches!(op, "decline" | "exit" | "exit-after-stop-warning") {
            if op != "exit-after-stop-warning" && self.wait_for_stop_notice_on_exit(ui) { return; }
            if op != "exit-after-stop-warning" && !self.smoke && self.stop_notice.needs_warning() {
                self.confirm(ui, "exit-stop-warning", "");
                return;
            }
            if !self.smoke { self.monitor.cancel_direction(ui); }
            let workspace_dirty = desk.get_dirty() || desk.get_record_dirty();
            let retained = self.workspace_changes(ui);
            let changes = exit_changes(retained.workspace || retained.record, retained.visual, self.evaluation.has_unsaved(), self.library.has_unsaved());
            if exit_confirmation_needed(changes, confirmed) {
                self.confirm(ui, if op == "exit-after-stop-warning" { op } else { "exit" }, "");
                return;
            }
            if workspace_dirty && !self.smoke {
                self.workspace.handle(ui, "discard", "", true);
            }
            // A busy workspace or failed discard must keep the window open.
            if desk.get_dirty() || desk.get_record_dirty() { return; }
            if self.defer_direction_exit(ui, op == "exit-after-stop-warning") { return; }
            self.shutdown(ui);
            let _ = ui.hide();
            let _ = slint::quit_event_loop();
            return;
        }
        // Consent, reset and related profile decisions are handled before any activity.
        if !desk.get_consented() {
            let profile_action = matches!(op, "accept" | "reset")
                || (op == "profile_check" && value.is_empty() && !confirmed);
            if !self.smoke && profile_action {
                self.profile.handle(ui, op, value, confirmed);
                if !confirmed && desk.get_confirming() {
                    self.pending = Some((op.to_owned(), value.to_owned()));
                }
            }
            self.update_busy(ui);
            return;
        }
        if op == "page" {
            let Ok(page) = value.parse::<i32>() else { return };
            let page_limit = 11;
            if !(0..page_limit).contains(&page) || page == desk.get_page() {
                return;
            }
            if !self.smoke { self.monitor.cancel_direction(ui); }
            if (desk.get_dirty() || desk.get_record_dirty()) && !confirmed {
                self.confirm(ui, op, value);
                return;
            }
            if (desk.get_dirty() || desk.get_record_dirty()) && !self.smoke {
                self.workspace.handle(ui, "discard", "", true);
            }
            if desk.get_dirty() || desk.get_record_dirty() { return; }
            if !self.smoke && desk.get_page() == 8 && self.library_review.take().is_some() {
                self.library.handle(ui, "lib-cancel", "");
            }
            if !self.smoke && desk.get_page() == 0 {
                // Leaving the home page discards the uncommitted layout draft.
                self.preferences.stop(ui);
            }
            self.stop_interaction(ui, false);
            if !self.smoke && desk.get_page() == 5 {
                // Revoke unsubmitted plans before leaving the workspace.
                self.workspace.page_changed(ui);
                self.workspace.stop(ui);
            }
            if !self.smoke && desk.get_page() == 10 {
                // Revoke unsubmitted data plans before leaving the data centre.
                self.data_centre.page_changed(ui);
            }
            if !self.smoke {
                if page == 0 { self.guidance.sync(ui); }
                // Revoke update confirmation synchronously before leaving the page.
                self.profile.page_changed(ui);
            }
            desk.set_page(page);
            if !self.smoke {
                if page == 8 { self.library.sync(ui); }
                if page == 9 { self.evaluation.sync(ui); }
                if page == 1 || page == 6 { self.panels.sync(ui); }
                if page == 6 { self.preferences.sync(ui); }
                if page == 10 { self.data_centre.sync(ui); }
                self.reconcile_game(ui);
            }
            self.sync_practice(ui);
            say(ui, "Ready.", "Ready.", "已就緒。", "已就緒。", "已就绪。");
            return;
        }
        if desk.get_confirming() {
            return;
        }
        if !self.smoke && desk.get_consented() && !desk.get_emergency() {
            if op.starts_with("guidance-") && desk.get_page() == 0 {
                if op == "guidance-go" {
                    if let Some(page) = self.guidance.destination(value) {
                        self.dispatch(ui, "page", &page.to_string());
                    }
                } else {
                    self.guidance.handle(ui, op, value);
                }
                return;
            }
            if matches!(op, "panel-command" | "panel-compact" | "panel-overlay")
                && matches!(desk.get_page(), 1 | 6) {
                self.panels.handle(ui, op, value);
                return;
            }
            if op.starts_with("data-") && desk.get_page() == 10 {
                self.data_centre.handle(ui, op, value);
                self.update_busy(ui);
                return;
            }
            if preferences_route(op, desk.get_page()) {
                self.preferences.handle(ui, op, value);
                return;
            }
        }
        if !self.smoke && op.starts_with("lib-") {
            if desk.get_page() != 8 { return; }
            let changing = changes_game(op, self.library_review);
            // Opening or cancelling a review must not interrupt current work.
            if changing && op != "lib-revoke" && (self.workspace.write_pending() || self.data_centre.write_pending() || desk.get_dirty()
                    || desk.get_record_dirty() || desk.get_visual_dirty())
            {
                say(ui, "Resolve unsaved work before changing the game context.",
                    "Resolve unsaved work before changing the game context.",
                    "切換遊戲前請先處理未儲存的工作。", "切換遊戲前請先處理未儲存的工作。",
                    "切换游戏前请先处理未保存的工作。");
                return;
            }
            if changing {
                if op == "lib-revoke" && !self.game_key.is_empty() {
                    self.retiring_changes.get_or_insert_with(|| WorkspaceChanges::read(ui));
                }
                self.stop_interaction(ui, false);
                self.monitor.revoke_context(ui);
                self.workspace.stop(ui);
                self.evaluation.stop(ui);
                self.stop_extensions(ui);
            }
            self.library.handle(ui, op, value);
            let reviewing = ui.global::<crate::LibraryState>().get_review();
            if !reviewing {
                self.library_review = None;
            } else if self.library_review.is_none() {
                self.library_review = match op {
                    "lib-select" => Some("lib-select"),
                    "lib-load" => Some("lib-load"),
                    "lib-save" => Some("lib-save"),
                    _ => None,
                };
            }
            self.reconcile_game(ui);
            return;
        }
        if !self.smoke && op.starts_with("eval-") {
            // Legacy Practice rows have no verified Signal Catch game identity.
            // An empty value lets the controller explain the manual import path.
            let value = if op == "eval-import-practice" { "" } else { value };
            if desk.get_page() == 9 { self.evaluation.handle(ui, op, value); }
            return;
        }
        match op {
            "mode" => {
                if let Ok(mode) = value.parse::<usize>() {
                    if mode == 7 {
                        desk.set_mode(7);
                    } else if let Some(rates) = Rates::preset(mode) {
                        self.stop_interaction(ui, false);
                        self.set_rates(ui, rates, mode as i32);
                    }
                }
            }
            "rates" => {
                let parsed = value.split_once(',').and_then(|(key, full)| {
                    Rates::new(key.parse().ok()?, full.parse().ok()?).ok()
                });
                if let Some(rates) = parsed {
                    self.stop_interaction(ui, false);
                    self.set_rates(ui, rates, 7);
                }
            }
            "teach" | "imitate" if matches!(desk.get_page(), 2 | 3) => {
                let imitate = op == "imitate";
                if self.training_id.is_some() || self.training.busy() || self.practice.snapshot().running
                    || (imitate && desk.get_page() != 3) || (!imitate && desk.get_page() != 2) {
                    return;
                }
                if !imitate && !teaching_controls_ready(
                    desk.get_selected_devices(), self.devices.bindings_ready(desk.get_selected_devices())
                ) {
                    say(ui, "Select at least one input and bind each selected controller before starting Teach.",
                        "Select at least one input and bind each selected controller before starting Teach.",
                        "請先選擇至少一種輸入，並綁定所有已選控制器，再開始教學。",
                        "請先選擇至少一種輸入，並綁定所有已選控制器，再開始教學。",
                        "请先选择至少一种输入，并绑定所有已选控制器，再开始教学。");
                    return;
                }
                if !imitate && self.controller_needs_neutral && controller_selected(desk.get_selected_devices()) {
                    self.begin_neutral_wait(ui, NeutralAction::StartTeach);
                    return;
                }
                self.clear_input();
                self.controller_session = !imitate && controller_selected(desk.get_selected_devices());
                self.unsupported = None;
                if self.practice.start(imitate) {
                    self.last_tick = Instant::now();
                    say(ui, "Running.", "Running.", "進行中。", "進行中。", "进行中。");
                } else {
                    say(ui, "Practice could not start.", "Practice could not start.",
                        "無法開始練習。", "無法開始練習。", "无法开始练习。");
                }
                self.sync_practice(ui);
            }
            "pause" if matches!(desk.get_page(), 2 | 3) => {
                let view = self.practice.snapshot();
                if let Some(paused) = pause_intent(value, view.running, view.paused) {
                    // Only a real transition retires input and device authority.
                    if !paused && desk.get_page() == 2 && self.controller_needs_neutral
                        && controller_selected(desk.get_selected_devices()) {
                        self.begin_neutral_wait(ui, NeutralAction::ResumeTeach);
                        return;
                    }
                    if paused { self.controller_needs_neutral |= self.controller_session || self.analog.is_some(); }
                    self.clear_input();
                    self.practice.pause(paused);
                    self.unsupported = None;
                    say(ui, if paused { "Practice paused." } else { "Practice resumed." },
                        if paused { "Practice paused." } else { "Practice resumed." },
                        if paused { "練習已暫停。" } else { "練習已繼續。" },
                        if paused { "練習已暫停。" } else { "練習已繼續。" },
                        if paused { "练习已暂停。" } else { "练习已继续。" });
                    if paused && !self.smoke {
                        self.devices.stop(ui);
                    }
                    self.last_tick = Instant::now();
                    self.sync_practice(ui);
                }
            }
            "move" | "pointer" => {
                let keyboard = op == "move";
                let view = self.practice.snapshot();
                let active = canvas_active(desk.get_page(), view.running, view.paused,
                    desk.get_confirming(), desk.get_consented());
                if conflict_input(value, keyboard, desk.get_selected_devices(), active) {
                    // Conflict is a stop-only signal, even if the pointer hold has expired.
                    self.pause_input(ui, true);
                    return;
                }
                let Some(dir) = direction(value) else { return };
                if !keyboard {
                    #[cfg(target_os = "linux")]
                    if dir != 0 && !self.check_pen_hold(ui) { return; }
                    let permitted = canvas_active(desk.get_page(), view.running, view.paused,
                        desk.get_confirming(), desk.get_consented())
                        && self.canvas.borrow_mut().permit(dir, desk.get_selected_devices(), active);
                    if !permitted { return; }
                }
                if active && analog_expired(self.analog_at, Instant::now()) {
                    self.pause_input(ui, false);
                    return;
                }
                if self.manual_direction(dir, keyboard, desk.get_selected_devices(), active)
                    && input_overlap(self.keyboard, self.pointer, self.analog)
                {
                    self.pause_input(ui, true);
                }
            }
            "train" if desk.get_page() == 2 && !self.smoke => {
                if desk.get_busy() || self.training_id.is_some() || self.training.busy() {
                    say(ui, "Another operation is busy. Wait before training.",
                        "Another operation is busy. Wait before training.",
                        "其他操作仍在進行。請稍候再訓練。", "其他操作仍在進行。請稍候再訓練。",
                        "其他操作仍在进行。请稍候再训练。");
                    return;
                }
                if !self.practice.training_ready() {
                    if self.practice.samples_need_variety() {
                        say(ui, "Record at least two different directions or values before training.",
                            "Record at least two different directions or values before training.",
                            "請先記錄至少兩種不同方向或數值，再訓練。",
                            "請先記錄至少兩種不同方向或數值，再訓練。",
                            "请先记录至少两种不同方向或数值，再训练。");
                    } else if self.practice.snapshot().samples < 12 {
                        say(ui, "Record at least 12 samples before training.",
                            "Record at least 12 samples before training.",
                            "請先記錄至少 12 筆樣本，再訓練。", "請先記錄至少 12 筆樣本，再訓練。",
                            "请先记录至少 12 条样本，再训练。");
                    } else {
                        say(ui, "The samples could not be verified for this round. Record a new Teach round.",
                            "The samples could not be verified for this round. Record a new Teach round.",
                            "無法核實本回合樣本。請重新進行一輪示範教學。",
                            "無法核實本回合樣本。請重新進行一輪示範教學。",
                            "无法核实本轮样本。请重新进行一轮示范教学。");
                    }
                    return;
                }
                self.clear_input();
                self.practice.stop();
                self.sync_practice(ui);
                self.training_open = true;
                match self.training.submit("train", json!({"rows": self.practice.rows()})) {
                    Ok(id) => {
                        self.training_id = Some(id);
                        say(ui, "Training locally.", "Training locally.", "正在本機訓練。", "正在本機訓練。", "正在本地训练。");
                    }
                    Err(_) => {
                        self.retire_training();
                        say(ui, "Training could not start.", "Training could not start.",
                            "無法開始訓練。", "無法開始訓練。", "无法开始训练。");
                    }
                }
            }
            _ if self.smoke => {}
            _ => {
                let page = desk.get_page();
                let handled = if page == 1 {
                    self.monitor.handle(ui, op, value, confirmed)
                } else if page == 5 {
                    self.workspace.handle(ui, op, value, confirmed)
                } else {
                    false
                };
                let selected_before = desk.get_selected_devices();
                let handled = handled
                    || self.profile.handle(ui, op, value, confirmed)
                    || self.devices.handle(ui, op, value, confirmed);
                if desk.get_selected_devices() != selected_before { self.clear_input(); }
                if handled && !confirmed && desk.get_confirming() {
                    self.clear_input();
                    self.pending = Some((op.to_owned(), value.to_owned()));
                }
                self.receive_model(ui);
            }
        }
        self.update_busy(ui);
    }

    fn receive_model(&mut self, ui: &DeskWindow) {
        if self.smoke {
            return;
        }
        if let Some(rows) = self.workspace.take_model() {
            if ui.global::<Desk>().get_emergency() {
                self.workspace.reject_model();
                return;
            }
            if self.practice.install_model(&rows) {
                self.workspace.sync_model(rows);
                self.sync_practice(ui);
            } else {
                self.workspace.reject_model();
                say(ui, "The model could not be loaded.", "The model could not be loaded.",
                    "無法載入模型。", "無法載入模型。", "无法加载模型。");
            }
        }
    }

    fn tick(&mut self, ui: &DeskWindow) -> bool {
        // Revoke unsubmitted work before accepting any result after consent is lost.
        if !self.smoke && self.was_consented && !ui.global::<Desk>().get_consented() {
            self.data_centre.stop(ui);
        }
        // Drain receipts even when stopped, exiting, or the runtime channel is busy.
        if !self.smoke {
            self.data_centre.tick(ui);
            self.update_busy(ui);
        }
        if self.stop_notice.due(Instant::now()) { self.publish_stop(ui); }
        if self.exit_after_notice && !matches!(self.stop_notice, StopNotice::Pending { .. }) {
            self.exit_after_notice = false;
            self.dispatch(ui, "exit", "");
            if self.exiting { return false; }
        }
        self.check_runtime(ui);
        self.reconcile_game(ui);
        if self.exit_after_direction {
            self.monitor.tick(ui);
            if !self.monitor.direction_pending() {
                if !self.smoke && self.data_centre.write_pending() {
                    self.exit_after_direction = false;
                    data_write_wait(ui);
                } else if !self.smoke && self.workspace.write_pending() {
                    self.exit_after_direction = false;
                    workspace_write_wait(ui);
                } else if !self.smoke && self.stop_notice.needs_warning() && !self.exit_stop_ack {
                    self.exit_after_direction = false;
                    if !self.wait_for_stop_notice_on_exit(ui) {
                        self.confirm(ui, "exit-stop-warning", "");
                    }
                } else {
                    self.shutdown(ui);
                    let _ = ui.hide();
                    let _ = slint::quit_event_loop();
                    return false;
                }
            } else {
                return true;
            }
        }
        if self.runtime_busy {
            // Drain submitted writes and paired releases without advancing other work.
            if !self.smoke && self.workspace.write_pending() { self.workspace.tick(ui); }
            if !self.smoke && self.monitor.direction_pending() { self.monitor.tick(ui); }
            return true;
        }
        let now = Instant::now();
        let elapsed = now.duration_since(self.last_tick).as_millis().min(250) as u64;
        if elapsed == 250 {
            self.last_tick = now;
        } else {
            self.last_tick += Duration::from_millis(elapsed);
        }
        let desk = ui.global::<Desk>();
        #[cfg(target_os = "linux")]
        {
            let view = self.practice.snapshot();
            let active = !self.smoke && self.window_focused.get() && desk.get_selected_devices() & 8 != 0
                && canvas_active(desk.get_page(), view.running, view.paused,
                    desk.get_confirming(), desk.get_consented());
            self.pen_probe.borrow_mut().sync(ui.window(), active);
            // Resolve a released or invalid pen before advancing the next frame.
            self.check_pen_hold(ui);
        }
        if !self.smoke {
            self.monitor.tick(ui);
            self.workspace.tick(ui);
            // A second ZIP confirmation is created asynchronously by the workspace.
            // Never replace a different shell confirmation.
            if let Some(path) = self.workspace.zip_prompt().map(str::to_owned) {
                if desk.get_page() == 5 && desk.get_confirming() && self.pending.is_none() {
                    self.pending = Some(("load".to_owned(), path));
                } else if !matches!(self.pending.as_ref(), Some((op, value)) if op == "load" && value == &path) {
                    self.workspace.cancel_zip_prompt(&path);
                }
            }
            if !desk.get_emergency() { self.profile.tick(ui); }
            // OpenAI-Codex_ResetUiAS: An expired reset prompt cannot consume another answer.
            if reset_prompt(self.pending.as_ref()) && !self.profile.ready {
                self.pending = None;
            }
            if self.neutral_wait.is_some() {
                self.poll_neutral_wait(ui);
            } else {
                self.devices.tick(ui);
            }
            let observation = self.devices.take_observation();
            let polling_failed = self.devices.polling_failed(desk.get_selected_devices());
            let view = self.practice.snapshot();
            if desk.get_page() == 2 && view.running && !view.paused {
                let now = Instant::now();
                let invalid = observation.is_some_and(|(value, started)|
                    !value.is_finite() || !(-1.0..=1.0).contains(&value)
                        || analog_expired(Some(started), now));
                if polling_failed || invalid || analog_expired(self.analog_at, now) {
                    self.pause_input(ui, false);
                } else if let Some((value, started)) = observation {
                    if !self.observe_controller(value, started) {
                        self.pause_input(ui, true);
                    }
                }
            }
            self.receive_model(ui);
            if let Some(reply) = self.training.poll() {
                let expected = self.training_id;
                self.retire_training();
                if expected == Some(reply.id) {
                    let rows = reply.result.ok().and_then(|v| v.get("rows").cloned());
                    if let Some(rows) = rows {
                        // Validate on an isolated model and bind the returned rows to the
                        // current demonstration ledger before publishing either model.
                        let mut validation = Practice::default();
                        let valid = !self.practice.snapshot().running && validation.install_model(&rows);
                        let sources = self.practice.training_sources(&rows);
                        let committed = valid && sources.is_some_and(|sources|
                            self.workspace.sync_demonstration(rows.clone(), sources));
                        if committed && self.practice.install_model(&rows) {
                            say(ui, "Training complete.", "Training complete.", "訓練完成。", "訓練完成。", "训练完成。");
                        } else {
                            say(ui, "Training result rejected.", "Training result rejected.",
                                "已拒絕訓練結果。", "已拒絕訓練結果。", "已拒绝训练结果。");
                        }
                    } else {
                        say(ui, "Training failed.", "Training failed.", "訓練失敗。", "訓練失敗。", "训练失败。");
                    }
                }
            }
        }
        self.reap_training();
        let view = self.practice.snapshot();
        if matches!(desk.get_page(), 2 | 3) && view.running && !view.paused {
            // Do not attribute manual input while a selected controller has no observation.
            let controller_ready = desk.get_page() != 2
                || !controller_selected(desk.get_selected_devices()) || self.analog_at.is_some();
            if self.pointer_conflict_pending.get() {
                // The callback may have arrived while the shell was borrowed.
                // Drain the stop signal before advancing any further samples.
            } else if desk.get_page() == 2 && input_overlap(self.keyboard, self.pointer, self.analog) {
                // Never advance the ledger with input that cannot be attributed.
                self.pause_input(ui, true);
            } else if controller_ready && advance_practice(desk.get_page() == 3, self.input_observed) {
                self.practice.tick(elapsed);
            }
            let next = self.practice.snapshot();
            if !next.running || next.paused {
                // Never carry held input across a delayed frame or completed round.
                self.controller_needs_neutral |= self.controller_session || self.analog.is_some();
                self.controller_session = false;
                self.clear_input();
                if !self.smoke { self.devices.stop(ui); }
            }
            if desk.get_page() == 3 {
                let feedback = next.unsupported.then_some(next.imitation_conflict);
                if !next.running {
                    self.unsupported = None;
                    say(ui, "Imitation complete.", "Imitation complete.", "模仿已完成。", "模仿已完成。", "模仿已完成。");
                } else if next.paused {
                    self.unsupported = None;
                    say(ui, "Practice paused.", "Practice paused.", "練習已暫停。", "練習已暫停。", "练习已暂停。");
                } else if feedback != self.unsupported {
                    self.unsupported = feedback;
                    match feedback {
                        Some(false) => say(ui, "Too few nearby examples. Using neutral input.",
                            "Too few nearby examples. Using neutral input.", "附近示範不足，使用中立輸入。",
                            "鄰近示範不足，使用中立輸入。", "附近示范不足，使用中立输入。"),
                        Some(true) => say(ui, "Nearby demonstrations conflict. Using neutral input.",
                            "Nearby demonstrations conflict. Using neutral input.", "附近示範互相矛盾，使用中立輸入。",
                            "鄰近示範互相矛盾，使用中立輸入。", "附近示范相互矛盾，使用中立输入。"),
                        None => say(ui, "Imitation running.", "Imitation running.", "模仿進行中。", "模仿進行中。", "模仿进行中。"),
                    }
                }
            }
            self.sync_practice(ui);
        }
        if matches!(desk.get_page(), 2 | 3) {
            self.sync_practice(ui);
        }
        self.update_busy(ui);
        if !self.smoke { self.panels.sync(ui); }
        self.needs_timer(ui)
    }

    fn needs_timer(&self, ui: &DeskWindow) -> bool {
        let view = self.practice.snapshot();
        matches!(self.stop_notice, StopNotice::Pending { .. })
            || self.neutral_wait.is_some() || self.training.busy() || (view.running && !view.paused)
            || (!self.smoke && (self.workspace.busy() || self.workspace.write_pending()
                || self.data_centre.busy() || self.data_centre.write_pending() || self.monitor.needs_tick()
                || self.profile.busy() || self.devices.busy()
                || (ui.global::<Desk>().get_page() == 1 && ui.global::<Desk>().get_running())))
    }
}

type Actions = Rc<RefCell<VecDeque<(String, String)>>>;

fn discard_queued_directions(actions: &Actions) {
    actions.borrow_mut().retain(|(op, _)| op != "move" && op != "pointer");
}

fn teach_control(op: &str) -> bool {
    matches!(op, "move" | "pointer" | "pause" | "teach" | "imitate")
}

fn discard_queued_teach_controls(actions: &Actions) {
    actions.borrow_mut().retain(|(op, _)| !teach_control(op));
}

// Queue actions emitted by property changes until the current transition ends.
fn drain_actions(shell: &mut Shell, ui: &DeskWindow, actions: &Actions) {
    loop {
        if shell.revocation_pending_queue_clear {
            shell.revocation_pending_queue_clear = false;
            actions.borrow_mut().retain(|(op, _)| matches!(op.as_str(),
                "emergency" | "exit" | "decline" | "stop" | "blur" | "panel-close"));
        }
        let next = actions.borrow_mut().pop_front();
        let Some((op, value)) = next else {
            let before = shell.practice.snapshot();
            shell.apply_canvas_effect(ui);
            let after = shell.practice.snapshot();
            if before.running && !before.paused && after.paused {
                discard_queued_teach_controls(actions);
            }
            if actions.borrow().is_empty() { break; }
            continue;
        };
        if op == "emergency" || op == "stop" || op == "blur" {
            // Preserve a valid revocation while dropping stale confirmations.
            actions.borrow_mut().retain(|(op, value)| is_settings_revocation(ui, op, value));
        } else {
            let before = shell.practice.snapshot();
            shell.apply_canvas_effect(ui);
            let after = shell.practice.snapshot();
            if before.running && !before.paused && after.paused {
                discard_queued_teach_controls(actions);
                // A stale pause toggle must not immediately resume the interrupted round.
                if teach_control(&op) { continue; }
            }
        }
        // Pointer events are admitted synchronously and are never replayed from this queue.
        if op != "pointer" {
            let before = shell.practice.snapshot();
            shell.dispatch(ui, &op, &value);
            if !shell.smoke { shell.panels.sync(ui); }
            let after = shell.practice.snapshot();
            if (before.running, before.paused) != (after.running, after.paused) {
                // Input queued before a pause or resume cannot authorize a new hold.
                if after.paused {
                    discard_queued_teach_controls(actions);
                } else {
                    discard_queued_directions(actions);
                }
            }
        }
    }
}

fn poll_ms(shell: &Shell, ui: &DeskWindow) -> u64 {
    let desk = ui.global::<Desk>();
    if !shell.smoke && desk.get_page() == 1 && desk.get_authorized() && desk.get_running() {
        (500 / u64::from(shell.rates.key)).max(1)
    } else if shell.neutral_wait.is_some() {
        16
    } else if matches!(desk.get_page(), 2 | 3) && shell.practice.snapshot().running
        && !shell.practice.snapshot().paused
    {
        16
    } else {
        50
    }
}

// Active work takes priority over the one-shot profile cleanup deadline.
fn select_delay(active: Option<u64>, idle: Option<u64>) -> Option<u64> {
    active.or(idle).map(|delay| delay.max(1))
}

fn next_delay_ms(shell: &Shell, ui: &DeskWindow) -> Option<u64> {
    let active = shell.needs_timer(ui).then(|| poll_ms(shell, ui));
    let idle = if !shell.smoke && active.is_none() {
        let profile = shell.profile.idle_delay_ms();
        if shell.runtime.is_some() || matches!(shell.stop_notice, StopNotice::Pending { .. })
            || (ui.global::<Desk>().get_consented() && !ui.global::<Desk>().get_emergency()) {
            Some(profile.map_or(250, |n| n.min(250)))
        } else { profile }
    } else { None };
    select_delay(active, idle)
}

// The renderer uses its own refresh rate. Stop the timer when no deadline remains.
fn schedule(timer: &Rc<Timer>, period: &Rc<Cell<u64>>, state: &Rc<RefCell<Shell>>,
            actions: &Actions, ui: &DeskWindow) {
    let shell = state.borrow();
    let Some(interval) = next_delay_ms(&shell, ui) else {
        timer.stop();
        period.set(0);
        return;
    };
    drop(shell);
    if period.get() != 0 {
        if period.get() != interval {
            period.set(interval);
            timer.set_interval(Duration::from_millis(interval));
        }
        return;
    }
    period.set(interval);
    let weak_timer = Rc::downgrade(timer);
    let period = Rc::clone(period);
    let state = Rc::clone(state);
    let actions = Rc::clone(actions);
    let weak_ui = ui.as_weak();
    timer.start(TimerMode::Repeated, Duration::from_millis(interval), move || {
        let Some(timer) = weak_timer.upgrade() else { return };
        let Some(ui) = weak_ui.upgrade() else {
            timer.stop();
            period.set(0);
            return;
        };
        let Ok(mut shell) = state.try_borrow_mut() else { return };
        drain_actions(&mut shell, &ui, &actions);
        shell.tick(&ui);
        drain_actions(&mut shell, &ui, &actions);
        if let Some(interval) = next_delay_ms(&shell, &ui) {
            if period.get() != interval {
                period.set(interval);
                timer.set_interval(Duration::from_millis(interval));
            }
        } else {
            timer.stop();
            period.set(0);
        }
    });
}


// Synthetic fixture for offline checks only; never installed during normal startup.
fn synthetic_model() -> serde_json::Value {
    serde_json::Value::Array((0..12).map(|index| {
        json!([f64::from(index) * 0.035, 10.0, 20.0, if index < 6 { -1 } else { 1 }])
    }).collect())
}

pub fn self_check() -> bool {
    let mut practice = Practice::default();
    let translations_ok = (0..5).all(|lang| {
        !tr(lang, "Ready", "Ready", "就緒", "就緒", "就绪").is_empty()
            && !crate::messages::notice_text(lang).is_empty()
    });
    if !translations_ok || !crate::workspace::self_check() || Rates::new(30, 31).is_ok() || Rates::preset(6).is_none()
        || !practice.start(false)
    {
        return false;
    }
    practice.set_manual_input(1, true);
    practice.tick(34);
    practice.set_manual_input(0, true);
    let view = practice.snapshot();
    let rows = practice.rows();
    practice.pause(true);
    practice.stop();
    view.running && rows.is_array() && !practice.snapshot().running
        && serde_json::to_value(rows).is_ok() && practice.install_model(&synthetic_model())
        && practice.start(true)
}

pub fn run(smoke: bool) -> Result<bool, slint::PlatformError> {
    run_with_hook(smoke, |_| {})
}

// OpenAI-Codex_native111_shell_hook
pub(crate) fn run_with_hook(smoke: bool, on_ready: impl FnOnce(&DeskWindow)) -> Result<bool, slint::PlatformError> {
    let ui = DeskWindow::new()?;
    // OpenAI-Codex_FontAppAJ
    ui.set_windows_typography(cfg!(target_os = "windows"));
    let state = Rc::new(RefCell::new(Shell::new(smoke)));
    let timer = Rc::new(Timer::default());
    let period = Rc::new(Cell::new(0));
    let actions: Actions = Rc::new(RefCell::new(VecDeque::new()));
    state.borrow_mut().initialize(&ui);
    {
        let weak_ui = ui.as_weak();
        let state = Rc::clone(&state);
        let timer = Rc::clone(&timer);
        let period = Rc::clone(&period);
        let actions = Rc::clone(&actions);
        let canvas = Rc::clone(&state.borrow().canvas);
        let canvas_effect = Rc::clone(&state.borrow().canvas_effect);
        let pointer_conflict = Rc::clone(&state.borrow().pointer_conflict_pending);
        #[cfg(target_os = "linux")]
        let pen_probe = Rc::clone(&state.borrow().pen_probe);
        ui.global::<Desk>().on_action(move |op, value| {
            if let Some(ui) = weak_ui.upgrade() {
                let event = (op.to_string(), value.to_string());
                // A reentrant stop must never displace an already queued emergency.
                if event.0 != "emergency" && actions.borrow().iter().any(|(op, _)| op == "emergency") {
                    return;
                }
                if event.0 == "pointer" {
                    // Stop signals can revoke immediately, including during a reentrant callback.
                    let desk = ui.global::<Desk>();
                    let stop_only = conflict_input(&event.1, false, desk.get_selected_devices(),
                        canvas_active(desk.get_page(), desk.get_running(), desk.get_paused(),
                            desk.get_confirming(), desk.get_consented()));
                    if stop_only {
                        pointer_conflict.set(true);
                        #[cfg(target_os = "linux")]
                        pen_probe.borrow_mut().revoke();
                        canvas.borrow_mut().revoke();
                    }
                    // Never queue a pointer value: a later press must not authorize it.
                    if let Ok(mut shell) = state.try_borrow_mut() {
                        if stop_only {
                            shell.apply_canvas_effect(&ui);
                            discard_queued_teach_controls(&actions);
                        } else if actions.borrow().is_empty() && canvas_effect.get() == PointerEffect::None {
                            shell.dispatch(&ui, "pointer", &event.1);
                            if shell.practice.snapshot().paused {
                                discard_queued_teach_controls(&actions);
                            }
                        } else {
                            #[cfg(target_os = "linux")]
                            pen_probe.borrow_mut().revoke();
                            canvas.borrow_mut().revoke();
                            defer_canvas_effect(&canvas_effect, PointerEffect::Interrupt);
                        }
                        drain_actions(&mut shell, &ui, &actions);
                        drop(shell);
                        if !smoke { schedule(&timer, &period, &state, &actions, &ui); }
                    } else {
                        #[cfg(target_os = "linux")]
                        pen_probe.borrow_mut().revoke();
                        canvas.borrow_mut().revoke();
                        defer_canvas_effect(&canvas_effect, PointerEffect::Interrupt);
                    }
                    return;
                }
                if event.0 == "emergency" {
                    #[cfg(target_os = "linux")]
                    pen_probe.borrow_mut().revoke();
                    let mut queue = actions.borrow_mut();
                    queue.clear();
                    queue.push_front(event);
                } else if event.0 == "stop" || event.0 == "blur" {
                    #[cfg(target_os = "linux")]
                    pen_probe.borrow_mut().revoke();
                    let mut queue = actions.borrow_mut();
                    let stop_pending = queue.front().is_some_and(|(op, _)| op == "stop");
                    if event.0 == "stop" || !stop_pending {
                        queue.retain(|(op, value)| is_settings_revocation(&ui, op, value));
                        queue.push_front(event);
                    }
                } else if !smoke && confirmation_cancel_preempts(
                    ui.global::<Desk>().get_confirming(), &event.0, &event.1) {
                    // Cancellation takes priority for every confirmation, including visual prompts.
                    let mut queue = actions.borrow_mut();
                    queue.retain(|(op, _)| op != "confirm");
                    let index = queue.iter().take_while(|(op, value)|
                        op == "stop" || op == "blur" || is_settings_revocation(&ui, op, value)).count();
                    queue.insert(index, event);
                } else if !smoke && is_settings_revocation(&ui, &event.0, &event.1) {
                    let mut queue = actions.borrow_mut();
                    queue.retain(|(op, _)| op != "confirm");
                    let index = queue.iter().take_while(|(op, _)| op == "stop" || op == "blur").count();
                    queue.insert(index, event);
                } else {
                    actions.borrow_mut().push_back(event);
                }
                if let Ok(mut shell) = state.try_borrow_mut() {
                    drain_actions(&mut shell, &ui, &actions);
                    drop(shell);
                    if !smoke { schedule(&timer, &period, &state, &actions, &ui); }
                }
            }
        });
    }
    {
        let weak_ui = ui.as_weak();
        let state = Rc::clone(&state);
        let actions = Rc::clone(&actions);
        let timer = Rc::clone(&timer);
        let period = Rc::clone(&period);
        let canvas = Rc::clone(&state.borrow().canvas);
        let canvas_effect = Rc::clone(&state.borrow().canvas_effect);
        // A drop is accepted only while this window is focused. No file is
        // opened here, and a later focus event cannot authorize an earlier drop.
        #[cfg(target_os = "linux")]
        let window_focused = Rc::clone(&state.borrow().window_focused);
        #[cfg(not(target_os = "linux"))]
        let window_focused = Cell::new(false);
        #[cfg(target_os = "linux")]
        let pen_probe = Rc::clone(&state.borrow().pen_probe);
        // Window events establish the source; Slint still receives every event.
        ui.window().on_winit_window_event(move |_, event| {
            if let winit::event::WindowEvent::Focused(focused) = event {
                window_focused.set(*focused);
            }
            if matches!(event, winit::event::WindowEvent::Focused(false)) {
                #[cfg(target_os = "linux")]
                pen_probe.borrow_mut().revoke();
                canvas.borrow_mut().revoke();
                canvas_effect.set(PointerEffect::None);
                if let Some(ui) = weak_ui.upgrade() {
                    ui.global::<Desk>().invoke_action("blur".into(), "".into());
                }
            } else if let winit::event::WindowEvent::DroppedFile(path) = event {
                if let Some(ui) = weak_ui.upgrade() {
                    let desk = ui.global::<Desk>();
                    if window_focused.get() && desk.get_consented() && !desk.get_emergency()
                        && desk.get_page() == 5 && !desk.get_confirming()
                        && actions.try_borrow().is_ok_and(|q| q.is_empty()) {
                        if let Ok(mut shell) = state.try_borrow_mut() {
                            if !shell.smoke && !shell.check_runtime(&ui)
                                && !shell.exiting && !shell.exit_after_direction
                                && shell.pending.is_none() {
                                if shell.workspace.append_video_drop(&ui, path) {
                                    // Use the existing draft notification; do not enqueue a file operation.
                                    shell.dispatch(&ui, "video-draft-changed", "");
                                } else {
                                    say(&ui, "Drop ignored. Select an idle video workspace and a supported local file.",
                                        "Drop ignored. Select an idle video workspace and a supported local file.",
                                        "已忽略拖放。請選擇閒置的影片工作區及支援的本機檔案。",
                                        "已忽略拖放。請選擇閒置的影片工作區及支援的本機檔案。",
                                        "已忽略拖放。请选择空闲的视频工作区和支持的本地文件。");
                                }
                            }
                        }
                    }
                }
            } else if let Some(ui) = weak_ui.upgrade() {
                let desk = ui.global::<Desk>();
                let active = canvas_active(desk.get_page(), desk.get_running(), desk.get_paused(),
                    desk.get_confirming(), desk.get_consented());
                let effect = if canvas_effect.get() == PointerEffect::None {
                    #[cfg(target_os = "linux")]
                    {
                        let selected = desk.get_selected_devices();
                        let pen_active = !smoke && active && window_focused.get() && selected & 8 != 0;
                        let pen_release = pen_active && canvas.borrow().has_pen_contact()
                            && matches!(event, winit::event::WindowEvent::MouseInput {
                                button: winit::event::MouseButton::Left,
                                state: winit::event::ElementState::Released, .. });
                        let source = if pen_active {
                            pen_probe.borrow_mut().observe(event)
                        } else {
                            pen_probe.borrow_mut().revoke();
                            canvas_x11::ContactSource::Unavailable
                        };
                        if pen_active && source != canvas_x11::ContactSource::Pen
                            && matches!(event, winit::event::WindowEvent::MouseInput {
                                button: winit::event::MouseButton::Left,
                                state: winit::event::ElementState::Pressed, .. })
                        {
                            say(&ui, "Pen source could not be verified. Only an explicitly selected mouse can be used.",
                                "Pen source could not be verified. Only an explicitly selected mouse can be used.",
                                "無法核實手寫筆來源。只能使用已明確選取的滑鼠。",
                                "無法確認手寫筆來源。只能使用已明確選取的滑鼠。",
                                "无法确认手写笔来源。只能使用已明确选中的鼠标。");
                        }
                        if pen_release {
                            // Observe Winit first, then consume the matching XI receipt once.
                            let hold = checked_pen_hold(pen_probe.borrow_mut().pen_hold(), true);
                            let effect = canvas.borrow_mut().end_pen_window(hold == canvas_x11::PenHold::Released, selected);
                            pen_probe.borrow_mut().revoke();
                            effect
                        } else if selected & 8 != 0 {
                            canvas.borrow_mut().window_event_with_pen(event, selected, pen_active, source)
                        } else {
                            canvas.borrow_mut().window_event(event, selected, active)
                        }
                    }
                    #[cfg(not(target_os = "linux"))]
                    { canvas.borrow_mut().window_event(event, desk.get_selected_devices(), active) }
                } else {
                    // A deferred effect cannot be joined to a new press.
                    #[cfg(target_os = "linux")]
                    pen_probe.borrow_mut().revoke();
                    canvas.borrow_mut().revoke();
                    PointerEffect::None
                };
                defer_canvas_effect(&canvas_effect, effect);
                if effect != PointerEffect::None {
                    if let Ok(mut shell) = state.try_borrow_mut() {
                        drain_actions(&mut shell, &ui, &actions);
                        drop(shell);
                        if !smoke { schedule(&timer, &period, &state, &actions, &ui); }
                    }
                }
            }
            EventResult::Propagate
        });
    }
    {
        let weak_ui = ui.as_weak();
        let state = Rc::clone(&state);
        let actions = Rc::clone(&actions);
        ui.window().on_close_requested(move || {
            if let Some(ui) = weak_ui.upgrade() {
                let Ok(mut shell) = state.try_borrow_mut() else {
                    return slint::CloseRequestResponse::KeepWindowShown;
                };
                let desk = ui.global::<Desk>();
                if shell.exit_after_direction { return slint::CloseRequestResponse::KeepWindowShown; }
                if !shell.smoke && shell.data_centre.write_pending() {
                    shell.stop_activity(&ui);
                    data_write_wait(&ui);
                    return slint::CloseRequestResponse::KeepWindowShown;
                }
                if !shell.smoke && shell.workspace.write_pending() {
                    // Revoke other activity immediately; keep the window and write receipt.
                    shell.stop_activity(&ui);
                    workspace_write_wait(&ui);
                    return slint::CloseRequestResponse::KeepWindowShown;
                }
                if !shell.smoke { shell.monitor.cancel_direction(&ui); }
                if matches!(shell.pending.as_ref(), Some((op, _)) if op == "transfer-apply") {
                    shell.cancel_pending_prompt(&ui);
                }
                // An answer to a previous prompt must never confirm a new exit prompt.
                actions.borrow_mut().retain(|(op, _)| op != "confirm");
                let retained = shell.workspace_changes(&ui);
                let changes = exit_changes(retained.workspace || retained.record, retained.visual, shell.evaluation.has_unsaved(), shell.library.has_unsaved());
                if exit_confirmation_needed(changes, false) {
                    shell.confirm(&ui, "exit", "");
                    return slint::CloseRequestResponse::KeepWindowShown;
                }
                if shell.wait_for_stop_notice_on_exit(&ui) {
                    return slint::CloseRequestResponse::KeepWindowShown;
                }
                if !shell.smoke && shell.stop_notice.needs_warning() {
                    shell.confirm(&ui, "exit-stop-warning", "");
                    return slint::CloseRequestResponse::KeepWindowShown;
                }
                if shell.defer_direction_exit(&ui, false) { return slint::CloseRequestResponse::KeepWindowShown; }
                shell.shutdown(&ui);
            }
            slint::CloseRequestResponse::HideWindow
        });
    }
    let smoke_ok = Rc::new(Cell::new(false));
    let smoke_timer = Timer::default();
    if smoke {
        let weak_ui = ui.as_weak();
        let state = Rc::clone(&state);
        let ok = Rc::clone(&smoke_ok);
        let actions = Rc::clone(&actions);
        let mut step = 0;
        let mut passed = true;
        let mut paused_samples = 0;
        smoke_timer.start(TimerMode::Repeated, Duration::from_millis(35), move || {
            let Some(ui) = weak_ui.upgrade() else { return };
            let mut shell = state.borrow_mut();
            // Use a deterministic synthetic delta even on a heavily loaded host.
            shell.last_tick = Instant::now() - Duration::from_millis(35);
            drain_actions(&mut shell, &ui, &actions);
            shell.tick(&ui);
            let desk = ui.global::<Desk>();
            let was_passed = passed;
            match step {
                0..=7 => {
                    let page = step.to_string();
                    shell.dispatch(&ui, "page", &page);
                    passed &= desk.get_page() == step;
                }
                8..=12 => {
                    let lang = step - 8;
                    shell.dispatch(&ui, "language", &lang.to_string());
                    passed &= desk.get_lang() == lang;
                }
                13..=19 => {
                    let mode = step - 13;
                    shell.dispatch(&ui, "mode", &mode.to_string());
                    passed &= desk.get_mode() == mode;
                }
                20 => {
                    shell.dispatch(&ui, "mode", "7");
                    shell.dispatch(&ui, "rates", "120,60");
                    passed &= desk.get_key_rate() == 120 && desk.get_full_rate() == 60;
                }
                21 => { shell.dispatch(&ui, "page", "2"); passed &= desk.get_page() == 2; }
                22 => { shell.dispatch(&ui, "teach", ""); passed &= shell.practice.snapshot().running; }
                23 => {
                    passed &= shell.practice.snapshot().samples == 0;
                    shell.dispatch(&ui, "move", "1");
                }
                24 => {
                    shell.dispatch(&ui, "move", "0");
                    passed &= shell.practice.rows().is_array() && shell.practice.snapshot().samples > 0;
                    shell.dispatch(&ui, "pause", "");
                    paused_samples = shell.practice.snapshot().samples;
                    passed &= shell.practice.snapshot().paused;
                }
                25 => {
                    passed &= shell.practice.snapshot().samples == paused_samples;
                    shell.dispatch(&ui, "pause", "");
                    passed &= !shell.practice.snapshot().paused;
                }
                26 => {
                    passed &= shell.practice.snapshot().samples == paused_samples;
                    shell.dispatch(&ui, "stop", "");
                    passed &= !shell.practice.snapshot().running;
                    passed &= shell.practice.install_model(&synthetic_model());
                    shell.dispatch(&ui, "page", "3");
                    shell.dispatch(&ui, "imitate", "");
                    passed &= desk.get_page() == 3 && shell.practice.snapshot().running;
                }
                27 => {
                    shell.dispatch(&ui, "stop", "");
                    passed &= !shell.practice.snapshot().running;
                }
                28..=30 => {
                    let page = step - 20;
                    shell.dispatch(&ui, "page", &page.to_string());
                    passed &= desk.get_page() == page;
                }
                31 => {
                    shell.dispatch(&ui, "page", "3");
                    shell.dispatch(&ui, "imitate", "");
                    let view = shell.practice.snapshot();
                    passed &= view.running && !view.paused;
                }
                32 => {
                    // Smoke mode revokes only the synthetic practice state.
                    shell.dispatch(&ui, "emergency", "");
                    let view = shell.practice.snapshot();
                    passed &= desk.get_emergency() && view.paused;
                }
                33 => {
                    // A resume attempt must be rejected while the stop is latched.
                    shell.dispatch(&ui, "pause", "");
                    shell.dispatch(&ui, "imitate", "");
                    let view = shell.practice.snapshot();
                    passed &= desk.get_emergency() && view.paused;
                }
                34 => {
                    shell.dispatch(&ui, "unlock-emergency", "");
                    let view = shell.practice.snapshot();
                    passed &= !desk.get_emergency() && view.paused;
                }
                35 => {
                    // The intervening tick must not resume the previous task.
                    let view = shell.practice.snapshot();
                    passed &= view.paused;
                    shell.dispatch(&ui, "stop", "");
                    passed &= !shell.practice.snapshot().running;
                    #[cfg(debug_assertions)]
                    if let Err(step) = v3_library::smoke_sources(&ui) {
                        eprintln!("Smoke library check failed: {step}.");
                        passed = false;
                    }
                    ok.set(passed);
                    shell.shutdown(&ui);
                    let _ = ui.hide();
                    let _ = slint::quit_event_loop();
                }
                _ => {}
            }
            if was_passed && !passed {
                eprintln!("Smoke check failed at step {step}.");
            }
            drain_actions(&mut shell, &ui, &actions);
            step += 1;
        });
    } else {
        schedule(&timer, &period, &state, &actions, &ui);
    }
    on_ready(&ui);
    let result = ui.run();
    timer.stop();
    smoke_timer.stop();
    if !state.borrow().exiting {
        state.borrow_mut().shutdown(&ui);
    }
    let retired = std::mem::take(&mut state.borrow_mut().retired);
    // Release the window's callbacks and timer callbacks before dropping the
    // controllers. Retiring workers may still be closing on background threads.
    drop(ui);
    drop(timer);
    drop(smoke_timer);
    drop(state);
    let clean = crate::worker::wait_for_engine_shutdown(Duration::from_secs(3));
    for handle in retired {
        if handle.is_finished() { let _ = handle.join(); }
    }
    result.map(|()| clean && (!smoke || smoke_ok.get()))
}

#[cfg(test)]
mod tests {
    use super::{accepts_direction_input, advance_practice, analog_expired, confirmation_is_current,
        confirmation_cancel_preempts, exit_changes, exit_confirmation_needed, ExitChanges,
        confirmation_waits_for_profile, direction, select_delay, settings_profile_prompt,
        settings_revocation, teaching_controls_ready, workspace_write_blocks, workspace_transfer_action};
    use std::time::{Duration, Instant};

    #[test]
    fn interrupted_controller_requires_fresh_neutral_evidence() {
        use super::{neutral_decision, NeutralDecision};
        let since = Instant::now();
        let now = since + Duration::from_millis(20);
        assert_eq!(neutral_decision(since, None, false, now), NeutralDecision::Wait);
        assert_eq!(neutral_decision(since, Some((0.75, since)), false, now), NeutralDecision::Wait);
        assert_eq!(neutral_decision(since, Some((0.0, since)), false, now), NeutralDecision::Ready);
        assert_eq!(neutral_decision(since, Some((0.0, since)), true, now), NeutralDecision::Reject);
        for value in [f64::NAN, f64::INFINITY, -1.1, 1.1] {
            assert_eq!(neutral_decision(since, Some((value, since)), false, now), NeutralDecision::Reject);
        }
        assert_eq!(neutral_decision(since, Some((0.0, since)), false,
            since + Duration::from_millis(101)), NeutralDecision::Reject);
        assert_eq!(neutral_decision(now, Some((0.0, since)), false, now), NeutralDecision::Reject);
        assert_eq!(neutral_decision(since, Some((0.0, now)), false, since), NeutralDecision::Reject);
    }

    #[test]
    fn data_write_protects_context_without_blocking_revocation() {
        use super::data_write_blocks;
        for op in ["page", "exit", "decline", "exit-after-stop-warning"] {
            assert!(data_write_blocks(true, op));
            assert!(!data_write_blocks(false, op));
        }
        for op in ["emergency", "stop", "blur", "data-cancel", "language"] {
            assert!(!data_write_blocks(true, op));
        }
    }

    #[test]
    fn neutral_wait_cannot_cross_context_or_count_a_forced_release() {
        use super::{neutral_context, NeutralAction, Shell};
        for action in [NeutralAction::StartTeach, NeutralAction::ResumeTeach] {
            let running = action == NeutralAction::ResumeTeach;
            let selected = 1 << 4;
            assert!(neutral_context(action, 2, true, false, selected, selected, true, running, running));
            assert!(!neutral_context(action, 1, true, false, selected, selected, true, running, running));
            assert!(!neutral_context(action, 2, false, false, selected, selected, true, running, running));
            assert!(!neutral_context(action, 2, true, true, selected, selected, true, running, running));
            assert!(!neutral_context(action, 2, true, false, selected, selected | 32, true, running, running));
            assert!(!neutral_context(action, 2, true, false, selected, selected, false, running, running));
            assert!(!neutral_context(action, 2, true, false, 1, 1, true, running, running));
        }
        let mut shell = Shell::new(true);
        assert!(!shell.controller_needs_neutral);
        assert!(shell.practice.start(false));
        shell.controller_session = true;
        shell.pause_input_state();
        assert!(shell.controller_needs_neutral);
        assert!(shell.practice.snapshot().paused);
        assert!(!shell.input_observed);
        let rows = shell.practice.rows();
        shell.practice.tick(16);
        assert_eq!(shell.practice.rows(), rows);
    }

    #[test]
    fn workspace_write_and_transfer_routes_are_explicit() {
        for op in ["page", "exit", "decline", "save", "transfer-apply", "transfer-cancel",
                   "root-create", "new-json", "new-db", "record-create", "record-save",
                   "record-delete", "trash", "restore", "export"] {
            assert!(workspace_write_blocks(true, op));
            assert!(!workspace_write_blocks(false, op));
        }
        for op in ["stop", "blur", "language"] {
            assert!(!workspace_write_blocks(true, op));
        }
        for op in ["transfer-item", "transfer-apply", "transfer-cancel", "import-plan",
                   "export-plan", "reload-file"] {
            assert!(workspace_transfer_action(op));
        }
        assert!(!workspace_transfer_action("save"));
    }

    #[test]
    fn active_polling_precedes_idle_cleanup_and_stops_without_a_deadline() {
        assert_eq!(select_delay(Some(8), Some(60_000)), Some(8));
        assert_eq!(select_delay(None, Some(60_000)), Some(60_000));
        assert_eq!(select_delay(None, Some(0)), Some(1));
        assert_eq!(select_delay(None, None), None);
    }

    #[test]
    fn confirmation_requires_a_current_prompt_and_explicit_yes() {
        assert!(confirmation_is_current(true, true, "yes"));
        assert!(!confirmation_is_current(false, true, "yes"));
        assert!(!confirmation_is_current(true, false, "yes"));
        assert!(!confirmation_is_current(true, true, "no"));
    }

    #[test]
    fn exit_requires_confirmation_for_each_unsaved_source_only_until_confirmed() {
        for (workspace, visual, changes) in [
            (false, false, ExitChanges::None),
            (true, false, ExitChanges::Workspace),
            (false, true, ExitChanges::Visual),
            (true, true, ExitChanges::Both),
        ] {
            assert_eq!(exit_changes(workspace, visual, false, false), changes);
            assert_eq!(exit_confirmation_needed(changes, false), workspace || visual);
            assert!(!exit_confirmation_needed(changes, true));
        }
    }

    #[test]
    fn retained_workspace_flags_require_exit_confirmation() {
        use super::WorkspaceChanges;
        let retained = WorkspaceChanges { workspace: false, record: true, visual: true };
        let combined = WorkspaceChanges::default().merge(retained);
        assert!(!combined.workspace);
        assert!(combined.record && combined.visual);
        let changes = exit_changes(combined.workspace || combined.record, combined.visual, false, false);
        assert!(exit_confirmation_needed(changes, false));
        assert!(!exit_confirmation_needed(changes, true));
    }

    #[test]
    fn exit_confirmation_includes_library_without_blocking_other_contexts() {
        for workspace in [false, true] {
            for visual in [false, true] {
                for evaluation in [false, true] {
                    let changes = exit_changes(workspace, visual, evaluation, true);
                    assert!(exit_confirmation_needed(changes, false));
                    assert!(!exit_confirmation_needed(changes, true));
                }
            }
        }
        assert_eq!(exit_changes(false, false, false, true), ExitChanges::Workspace);
    }

    #[test]
    fn exit_confirmation_includes_evaluation_drafts_without_a_dirty_workspace() {
        let evaluation = exit_changes(false, false, true, false);
        assert_eq!(evaluation, ExitChanges::Workspace);
        assert!(exit_confirmation_needed(evaluation, false));
        assert!(!exit_confirmation_needed(evaluation, true));
        let both = exit_changes(false, true, true, false);
        assert_eq!(both, ExitChanges::Both);
        assert!(exit_confirmation_needed(both, false));
    }

    #[test]
    fn reset_prompt_is_distinct_from_other_confirmations() {
        use super::reset_prompt;
        let reset = ("reset".to_owned(), String::new());
        let other = ("forget".to_owned(), String::new());
        let malformed = ("reset".to_owned(), "unexpected".to_owned());
        assert!(reset_prompt(Some(&reset)));
        assert!(!reset_prompt(Some(&other)));
        assert!(!reset_prompt(Some(&malformed)));
        assert!(!reset_prompt(None));
    }

    #[test]
    fn cancellation_preempts_only_a_current_negative_answer() {
        assert!(confirmation_cancel_preempts(true, "confirm", "no"));
        assert!(!confirmation_cancel_preempts(false, "confirm", "no"));
        assert!(!confirmation_cancel_preempts(true, "confirm", "yes"));
        assert!(!confirmation_cancel_preempts(true, "page", "no"));
    }

    #[test]
    fn settings_recheck_does_not_consume_or_queue_positive_confirmation() {
        let prompt = Some(("updates".to_owned(), "true".to_owned()));
        assert!(settings_profile_prompt(6, prompt.as_ref()));
        assert!(confirmation_waits_for_profile(6, true, true, prompt.as_ref(), "yes"));
        assert!(!confirmation_waits_for_profile(6, true, true, prompt.as_ref(), "no"));
        assert!(!confirmation_waits_for_profile(6, true, false, prompt.as_ref(), "yes"));
        assert!(!confirmation_waits_for_profile(5, true, true, prompt.as_ref(), "yes"));
        let notice = Some(("accept".to_owned(), String::new()));
        assert!(!confirmation_waits_for_profile(6, true, true, notice.as_ref(), "yes"));
        let revoke = Some(("updates".to_owned(), "false".to_owned()));
        assert!(!settings_profile_prompt(6, revoke.as_ref()));
    }

    #[test]
    fn settings_revocation_requires_current_consent_and_exact_value() {
        assert!(settings_revocation(6, true, false, "updates", "false"));
        assert!(!settings_revocation(5, true, false, "updates", "false"));
        assert!(!settings_revocation(6, false, false, "updates", "false"));
        assert!(!settings_revocation(6, true, true, "updates", "false"));
        assert!(!settings_revocation(6, true, false, "updates", "true"));
        assert!(!settings_revocation(6, true, false, "updates", "False"));
    }

    #[test]
    fn controller_input_expires_without_new_evidence() {
        let now = Instant::now();
        assert!(!analog_expired(None, now));
        assert!(!analog_expired(Some(now), now + Duration::from_millis(100)));
        assert!(analog_expired(Some(now), now + Duration::from_millis(101)));
    }

    #[test]
    fn teaching_requires_mapped_controls_and_fresh_input() {
        assert!(!teaching_controls_ready(0, true));
        assert!(!teaching_controls_ready(16, false));
        assert!(teaching_controls_ready(1, true));
        assert!(!advance_practice(false, false));
        assert!(advance_practice(false, true));
        assert!(advance_practice(true, false));
        assert!(!accepts_direction_input(0, 0, true, true));
        assert!(accepts_direction_input(0, -1, true, true));
        assert!(accepts_direction_input(1, 0, true, true));
        assert!(!accepts_direction_input(1, 0, false, true));
        assert!(!accepts_direction_input(1, 0, true, false));
        assert!(!accepts_direction_input(2, 0, true, true));
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn pen_hold_requires_a_receipt_for_window_release() {
        use super::canvas_x11::PenHold;
        assert_eq!(super::checked_pen_hold(PenHold::Active, false), PenHold::Active);
        assert_eq!(super::checked_pen_hold(PenHold::Released, false), PenHold::Released);
        assert_eq!(super::checked_pen_hold(PenHold::Invalid, false), PenHold::Invalid);
        assert_eq!(super::checked_pen_hold(PenHold::Released, true), PenHold::Released);
        assert_eq!(super::checked_pen_hold(PenHold::Active, true), PenHold::Invalid);
        assert_eq!(super::checked_pen_hold(PenHold::Invalid, true), PenHold::Invalid);
    }

    #[test]
    fn canvas_requires_an_active_consented_teach_session() {
        assert!(super::canvas_active(2, true, false, false, true));
        for (page, running, paused, confirming, consented) in [
            (1, true, false, false, true), (2, false, false, false, true),
            (2, true, true, false, true), (2, true, false, true, true),
            (2, true, false, false, false),
        ] {
            assert!(!super::canvas_active(page, running, paused, confirming, consented));
        }
        let mut canvas = super::CanvasInput::default();
        for direction in [-1, 0, 1] {
            assert!(!canvas.permit(direction, 0b1110, true));
        }
        canvas.revoke();
        assert!(!canvas.permit(1, 0b1110, true));
    }

    #[test]
    fn canvas_release_preserves_keyboard_and_interrupt_has_priority() {
        use std::cell::Cell;
        use super::PointerEffect;
        let pending = Cell::new(PointerEffect::None);
        super::defer_canvas_effect(&pending, PointerEffect::Release);
        assert_eq!(pending.get(), PointerEffect::Release);
        super::defer_canvas_effect(&pending, PointerEffect::Interrupt);
        super::defer_canvas_effect(&pending, PointerEffect::Release);
        assert_eq!(pending.get(), PointerEffect::Interrupt);

        let mut shell = super::Shell::new(true);
        assert!(shell.practice.start(false));
        assert!(shell.manual_direction(1, true, 3, true));
        shell.release_pointer();
        assert_eq!(shell.keyboard, 1);
        assert_eq!(shell.pointer, 0);
        shell.release_pointer();
        assert_eq!(shell.keyboard, 1);
        assert_eq!(shell.pointer, 0);
        shell.clear_input();
        assert!(shell.manual_direction(-1, false, 3, true));
        shell.release_pointer();
        assert_eq!(shell.keyboard, 0);
        assert_eq!(shell.pointer, 0);
        shell.clear_input();
        assert_eq!(shell.canvas_effect.get(), PointerEffect::None);
        assert!(!shell.canvas.borrow_mut().permit(1, 3, true));
    }

    #[test]
    fn explicit_pause_and_resume_are_idempotent() {
        assert_eq!(super::pause_intent("pause", true, false), Some(true));
        assert_eq!(super::pause_intent("pause", true, true), None);
        assert_eq!(super::pause_intent("resume", true, true), Some(false));
        assert_eq!(super::pause_intent("resume", true, false), None);
        // A blur may pause first; the subsequent button intent cannot resume.
        let paused = super::pause_intent("pause", true, false).unwrap();
        assert_eq!(super::pause_intent("pause", true, paused), None);
        for paused in [false, true] {
            assert_eq!(super::pause_intent("invalid", true, paused), None);
            assert_eq!(super::pause_intent("pause", false, paused), None);
            assert_eq!(super::pause_intent("resume", false, paused), None);
            assert_eq!(super::pause_intent("", false, paused), None);
            assert_eq!(super::pause_intent("", true, paused), Some(!paused));
        }
    }

    #[test]
    fn manual_sources_preserve_other_holds_and_record_only_allowed_input() {
        let mut shell = super::Shell::new(true);
        assert!(shell.practice.start(false));
        assert!(!shell.manual_direction(1, true, 2, true));
        assert!(!shell.manual_direction(1, false, 1, true));
        assert!(!shell.manual_direction(1, true, 1, false));
        assert!(!shell.manual_direction(2, true, 1, true));
        assert!(!shell.manual_direction(0, true, 1, true));
        assert!(!shell.input_observed);
        assert!(shell.practice.rows().as_array().unwrap().is_empty());
        let events = [(-1, false), (0, false), (1, true), (0, true),
            (1, false), (0, false), (-1, true), (0, true),
            (-1, false), (0, false), (1, true), (0, true)];
        for (direction, keyboard) in events {
            assert!(shell.manual_direction(direction, keyboard, 3, true));
            assert!(!super::input_overlap(shell.keyboard, shell.pointer, shell.analog));
            shell.practice.tick(16);
        }
        let rows = shell.practice.rows();
        assert!(shell.practice.training_ready());
        assert_eq!(rows[0][0].as_f64(), Some(0.0));
        let sources = shell.practice.training_sources(&rows).unwrap();
        assert_eq!(sources, serde_json::json!([
            "manual_pointer", "manual_pointer", "manual_keyboard", "manual_keyboard",
            "manual_pointer", "manual_pointer", "manual_keyboard", "manual_keyboard",
            "manual_pointer", "manual_pointer", "manual_keyboard", "manual_keyboard",
        ]));
        let actions: Vec<_> = rows.as_array().unwrap().iter().map(|row| row[3].as_i64().unwrap()).collect();
        assert_eq!(actions, [-1, 0, 1, 0, 1, 0, -1, 0, -1, 0, 1, 0]);
        shell.clear_input();
        assert!(!shell.input_observed);
        assert!(!shell.manual_direction(1, true, 3, false));
    }

    #[test]
    fn conflicting_directions_and_sources_pause_without_recording() {
        for keyboard in [true, false] {
            let selected = if keyboard { 1 } else { 2 };
            assert!(super::conflict_input("conflict", keyboard, selected, true));
            assert!(!super::conflict_input("conflict", keyboard, selected, false));
            assert!(!super::conflict_input("conflict", keyboard, 0, true));
            assert!(!super::conflict_input("0", keyboard, selected, true));
            assert!(super::direction("conflict").is_none());
        }
        assert!(!super::conflict_input("conflict", false, 1, true));
        assert!(!super::conflict_input("conflict", true, 2, true));
        // Both equal and opposite directions are ambiguous across manual sources.
        for pointer in [-1, 1] {
            let mut shell = super::Shell::new(true);
            assert!(shell.practice.start(false));
            assert!(shell.manual_direction(1, true, 3, true));
            shell.practice.tick(16);
            let rows = shell.practice.rows();
            assert!(shell.manual_direction(pointer, false, 3, true));
            assert!(super::input_overlap(shell.keyboard, shell.pointer, shell.analog));
            shell.pause_input_state();
            assert!(shell.practice.snapshot().paused);
            shell.practice.tick(16);
            assert_eq!(shell.practice.rows(), rows);
            shell.practice.pause(false);
            assert!(!super::advance_practice(false, shell.input_observed));
            assert!(!shell.manual_direction(0, true, 3, true));
            assert!(!shell.manual_direction(0, false, 3, true));
            assert!(shell.manual_direction(-1, false, 3, true));
            shell.practice.tick(16);
            assert_eq!(shell.practice.rows().as_array().unwrap().len(), rows.as_array().unwrap().len() + 1);
        }
    }

    #[test]
    fn pointer_conflict_is_stop_only_even_without_a_hold() {
        let mut shell = super::Shell::new(true);
        assert!(shell.practice.start(false));
        assert!(shell.manual_direction(1, true, 3, true));
        shell.practice.tick(16);
        let rows = shell.practice.rows();
        assert_eq!(shell.pointer, 0);
        assert!(super::conflict_input("conflict", false, 2, true));
        shell.pointer_conflict_pending.set(true);
        assert!(shell.take_pointer_conflict(true));
        assert!(!shell.take_pointer_conflict(true));
        shell.pause_input_state();
        assert!(shell.practice.snapshot().paused);
        assert!(!shell.input_observed);
        shell.practice.tick(16);
        assert_eq!(shell.practice.rows(), rows);
        shell.pointer_conflict_pending.set(true);
        assert!(!shell.take_pointer_conflict(false));
        assert!(!shell.take_pointer_conflict(true));
        shell.practice.pause(false);
        assert!(!super::advance_practice(false, shell.input_observed));
        assert!(!shell.manual_direction(0, true, 3, true));
    }

    #[test]
    fn deferred_pointer_conflict_stops_and_discards_stale_controls() {
        let mut shell = super::Shell::new(true);
        assert!(shell.practice.start(false));
        assert!(shell.manual_direction(1, true, 3, true));
        shell.practice.tick(16);
        let rows = shell.practice.rows();
        assert_eq!(shell.pointer, 0);
        assert!(super::conflict_input("conflict", false, 2, true));
        shell.pointer_conflict_pending.set(true);
        assert!(shell.take_pointer_conflict(true));
        assert!(!shell.take_pointer_conflict(true));
        shell.pause_input_state();
        shell.practice.tick(16);
        assert_eq!(shell.practice.rows(), rows);
        assert!(shell.practice.snapshot().paused);
        let actions: super::Actions = Default::default();
        actions.borrow_mut().extend(["move", "pause", "teach", "pointer", "stop", "blur", "language"]
            .map(|op| (op.to_owned(), String::new())));
        super::discard_queued_teach_controls(&actions);
        let remaining: Vec<_> = actions.borrow().iter().map(|(op, _)| op.clone()).collect();
        assert_eq!(remaining, ["stop", "blur", "language"]);
        shell.practice.pause(false);
        assert!(!super::advance_practice(false, shell.input_observed));
        assert!(!shell.manual_direction(0, true, 3, true));
    }

    #[test]
    fn controller_overlap_pauses_without_mixed_or_forced_release_samples() {
        for keyboard in [true, false] {
            for value in [-0.5, 0.5] {
                let mut shell = super::Shell::new(true);
                assert!(shell.practice.start(false));
                let started = Instant::now();
                assert!(shell.observe_controller(-0.0, started));
                assert!(shell.manual_direction(1, keyboard, 3 | (1 << 4), true));
                assert!(shell.observe_controller(0.0, started));
                shell.practice.tick(16);
                let rows = shell.practice.rows();
                assert!(!shell.observe_controller(value, started));
                shell.pause_input_state();
                shell.practice.tick(16);
                assert_eq!(shell.practice.rows(), rows);
                assert!(shell.practice.snapshot().paused);
                shell.practice.pause(false);
                assert!(!super::advance_practice(false, shell.input_observed));
                assert!(!shell.manual_direction(0, keyboard, 3, true));
                assert!(!shell.observe_controller(value, Instant::now()));
                assert!(!shell.input_observed);
                assert!(shell.observe_controller(0.0, Instant::now()));
                assert!(shell.observe_controller(0.25, Instant::now()));
                shell.practice.tick(16);
                // Collect a complete, varied demonstration after the conflict.
                // Only fresh controller observations contribute these samples.
                for value in [0.0, 0.25, 0.0, 0.25, 0.0, 0.25, 0.0, 0.25, 0.0, 0.25] {
                    assert!(shell.observe_controller(value, Instant::now()));
                    shell.practice.tick(16);
                }
                let after = shell.practice.rows();
                assert!(shell.practice.training_ready());
                let after_rows = after.as_array().unwrap();
                let before_rows = rows.as_array().unwrap();
                assert_eq!(before_rows.len(), 1);
                assert_eq!(&after_rows[..before_rows.len()], before_rows.as_slice());
                assert_eq!(after_rows.len(), 12);
                assert_eq!(after_rows[0][0].as_f64(), Some(0.0));
                assert_eq!(after_rows[0][3].as_i64(), Some(1));
                let sources = shell.practice.training_sources(&after).unwrap();
                let source_rows = sources.as_array().unwrap();
                assert_eq!(source_rows.len(), 12);
                assert_eq!(source_rows[0], if keyboard { "manual_keyboard" } else { "manual_pointer" });
                for (index, row) in after_rows.iter().enumerate().skip(1) {
                    assert_eq!(source_rows[index], "manual_game_controller");
                    assert!(row[3].is_f64());
                    assert_eq!(row[3].as_f64(), Some(if index % 2 == 1 { 0.25 } else { 0.0 }));
                }
                assert_eq!(source_rows.last().unwrap(), "manual_game_controller");
            }
        }
    }

    #[test]
    fn training_flags_change_only_with_the_current_round_state() {
        let mut shell = super::Shell::new(true);
        let now = Instant::now();
        assert_eq!(shell.changed_training_flags(shell.practice.snapshot(), now), Some((false, false)));
        assert_eq!(shell.changed_training_flags(shell.practice.snapshot(), now), None);
        assert!(shell.practice.start(false));
        assert_eq!(shell.changed_training_flags(shell.practice.snapshot(), now), Some((false, false)));
        shell.practice.set_manual_input(-1, true);
        for _ in 0..12 { shell.practice.tick(1); }
        assert_eq!(shell.changed_training_flags(shell.practice.snapshot(), now), None);
        let later = now + std::time::Duration::from_millis(250);
        assert_eq!(shell.changed_training_flags(shell.practice.snapshot(), later), Some((false, true)));
        assert_eq!(shell.changed_training_flags(shell.practice.snapshot(), later), None);
        shell.practice.pause(true);
        assert_eq!(shell.changed_training_flags(shell.practice.snapshot(), later), Some((false, true)));
        shell.practice.pause(false);
        shell.practice.set_manual_input(1, true);
        shell.practice.tick(1);
        assert_eq!(shell.changed_training_flags(shell.practice.snapshot(), later), Some((true, false)));
        shell.practice.stop();
        assert_eq!(shell.changed_training_flags(shell.practice.snapshot(), later), Some((true, false)));
        assert!(shell.practice.start(false));
        assert_eq!(shell.changed_training_flags(shell.practice.snapshot(), later), Some((false, false)));
        shell.practice.set_manual_input(0, true);
        shell.practice.tick(1);
        shell.practice.pause(true);
        assert_eq!(shell.changed_training_flags(shell.practice.snapshot(), later), Some((false, false)));
    }

    #[test]
    fn controller_overlap_excludes_neutral_and_keeps_manual_sources() {
        for value in [None, Some(0.0), Some(-0.0)] {
            assert!(!super::input_overlap(1, 0, value));
            assert!(!super::input_overlap(0, -1, value));
        }
        for value in [Some(-0.5), Some(0.5)] {
            assert!(super::input_overlap(1, 0, value));
            assert!(super::input_overlap(0, -1, value));
            assert!(!super::input_overlap(0, 0, value));
        }
        assert!(!super::controller_selected(0b1111));
        assert!(super::controller_selected(1 << 4));
        assert!(super::controller_selected(1 << 13));

        let mut shell = super::Shell::new(true);
        assert!(shell.practice.start(false));
        let started = Instant::now();
        assert!(shell.observe_controller(0.0, started));
        assert!(shell.manual_direction(1, true, 1 | (1 << 4), true));
        assert!(!super::input_overlap(shell.keyboard, shell.pointer, shell.analog));
        assert!(shell.observe_controller(0.0, started));
        shell.practice.tick(16);
        assert!(!shell.observe_controller(-0.5, started));
        assert_eq!(shell.analog_at, Some(started));
        shell.clear_input();
        assert_eq!(shell.analog, None);
        assert_eq!(shell.analog_at, None);
        assert!(!shell.input_observed);
    }

    #[test]
    fn neutral_controller_and_manual_samples_keep_distinct_types_and_sources() {
        let mut shell = super::Shell::new(true);
        assert!(shell.practice.start(false));
        let started = Instant::now();
        for index in 0..12 {
            if index % 2 == 0 {
                assert!(shell.observe_controller(0.0, started));
            } else {
                assert!(shell.manual_direction(1, true, 1 | (1 << 4), true));
                assert!(shell.observe_controller(0.0, started));
            }
            shell.practice.tick(16);
            if index % 2 == 1 {
                assert!(shell.manual_direction(0, true, 1 | (1 << 4), true));
            }
        }
        let rows = shell.practice.rows();
        let sources = shell.practice.training_sources(&rows).unwrap();
        for index in 0..12 {
            let action = &rows[index][3];
            if index % 2 == 0 {
                assert!(action.is_f64());
                assert_eq!(action.as_f64(), Some(0.0));
                assert_eq!(sources[index], "manual_game_controller");
            } else {
                assert_eq!(action.as_i64(), Some(1));
                assert_eq!(sources[index], "manual_keyboard");
            }
        }
    }

    #[test]
    fn only_fixed_directions_are_accepted() {
        assert_eq!(direction("-1"), Some(-1));
        assert_eq!(direction("0"), Some(0));
        assert_eq!(direction("1"), Some(1));
        assert_eq!(direction(" 1"), None);
        assert_eq!(direction("2"), None);
    }
}
