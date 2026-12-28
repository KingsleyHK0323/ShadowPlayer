//! Desktop coordination. All UI and permission transitions run on the UI thread.
//! OpenAI-Codex_native111_shell
//! OpenAI-Codex_native111_focus

use crate::cadence::Rates;
use crate::messages::tr;
use crate::{devices::Devices, monitor::Monitor, practice::Practice, profile::Profile};
use crate::{worker::Worker, workspace::Workspace, Desk, DeskWindow};
use serde_json::json;
use slint::winit_030::{winit, EventResult, WinitWindowAccessor};
use slint::{ComponentHandle, Timer, TimerMode};
use std::cell::{Cell, RefCell};
use std::collections::VecDeque;
use std::rc::Rc;
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

struct Shell {
    practice: Practice,
    workspace: Workspace,
    monitor: Monitor,
    profile: Profile,
    devices: Devices,
    training: Worker,
    training_id: Option<u64>,
    training_open: bool,
    retired: Vec<JoinHandle<()>>,
    pending: Option<(String, String)>,
    rates: Rates,
    last_tick: Instant,
    keyboard: i32,
    pointer: i32,
    last_input: Option<bool>,
    analog_at: Option<Instant>,
    unsupported: bool,
    smoke: bool,
    exiting: bool,
}

fn say(ui: &DeskWindow, us: &str, gb: &str, hk: &str, tw: &str, cn: &str) {
    let desk = ui.global::<Desk>();
    desk.set_status(tr(desk.get_lang(), us, gb, hk, tw, cn));
}

fn confirmation_is_current(confirming: bool, pending: bool, answer: &str) -> bool {
    confirming && pending && answer == "yes"
}

fn analog_expired(at: Option<Instant>, now: Instant) -> bool {
    at.is_some_and(|at| now.saturating_duration_since(at) > Duration::from_millis(100))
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
            practice: Practice::default(),
            workspace: Workspace::default(),
            monitor: Monitor::default(),
            profile: Profile::default(),
            devices: Devices::default(),
            training: Worker::default(),
            training_id: None,
            training_open: false,
            retired: Vec::new(),
            pending: None,
            rates: Rates::default(),
            last_tick: Instant::now(),
            keyboard: 0,
            pointer: 0,
            last_input: None,
            analog_at: None,
            unsupported: false,
            smoke,
            exiting: false,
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
        }
        self.sync_practice(ui);
        self.update_busy(ui);
    }

    fn sync_practice(&self, ui: &DeskWindow) {
        let view = self.practice.snapshot();
        let desk = ui.global::<Desk>();
        desk.set_player_x(view.player_x);
        desk.set_object_x(view.object_x);
        desk.set_object_y(view.object_y);
        desk.set_samples(view.samples);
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
                && (self.workspace.busy() || self.monitor.busy()
                    || self.profile.busy() || self.devices.busy()));
        ui.global::<Desk>().set_busy(busy);
    }

    fn clear_input(&mut self) {
        self.keyboard = 0;
        self.pointer = 0;
        self.last_input = None;
        self.analog_at = None;
        self.practice.set_input(0);
    }

    fn apply_input(&mut self) {
        self.analog_at = None;
        let value = match self.last_input {
            Some(true) if self.keyboard != 0 => self.keyboard,
            Some(false) if self.pointer != 0 => self.pointer,
            _ if self.keyboard != 0 => self.keyboard,
            _ => self.pointer,
        };
        self.practice.set_input(value);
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
        self.retire_training();
        self.unsupported = false;
        self.clear_input();
        if pause && self.practice.snapshot().running {
            self.practice.pause(true);
        } else {
            self.practice.stop();
        }
        if !self.smoke {
            self.monitor.stop(ui);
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

    fn stop_activity(&mut self, ui: &DeskWindow) {
        self.stop_interaction(ui, false);
        if !self.smoke {
            self.workspace.stop(ui);
            self.profile.stop(ui);
        }
        self.update_busy(ui);
    }

    fn shutdown(&mut self, ui: &DeskWindow) {
        self.exiting = true;
        self.pending = None;
        self.stop_activity(ui);
        ui.global::<Desk>().set_confirming(false);
    }

    fn confirm(&mut self, ui: &DeskWindow, op: &str, value: &str) {
        self.clear_input();
        let desk = ui.global::<Desk>();
        self.pending = Some((op.to_owned(), value.to_owned()));
        desk.set_prompt(tr(desk.get_lang(), "Discard unsaved changes?", "Discard unsaved changes?",
            "捨棄未儲存的變更？", "捨棄未儲存的變更？", "放弃未保存的更改？"));
        desk.set_prompt_detail(tr(desk.get_lang(),
            "The learning workspace has unsaved changes. Discard them to continue, or cancel to keep editing.",
            "The learning workspace has unsaved changes. Discard them to continue, or cancel to keep editing.",
            "學習工作區有未儲存的變更。捨棄後可繼續，或取消以繼續編輯。",
            "學習工作區有未儲存的變更。捨棄後可繼續，或取消以繼續編輯。",
            "学习工作区有未保存的更改。放弃后可继续，或取消以继续编辑。"));
        desk.set_confirm_label(tr(desk.get_lang(), "Discard and continue", "Discard and continue",
            "捨棄並繼續", "捨棄並繼續", "放弃并继续"));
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
        if self.exiting {
            return;
        }
        if op == "confirm" {
            self.clear_input();
            let desk = ui.global::<Desk>();
            let accepted = confirmation_is_current(desk.get_confirming(), self.pending.is_some(), value);
            let pending = self.pending.take();
            if !desk.get_confirming() {
                return;
            }
            desk.set_confirming(false);
            if accepted {
                if let Some((operation, argument)) = pending {
                    self.dispatch_inner(ui, &operation, &argument, true);
                }
            }
            return;
        }
        if op == "stop" {
            self.pending = None;
            ui.global::<Desk>().set_confirming(false);
            self.stop_activity(ui);
            say(ui, "Stopped.", "Stopped.", "已停止。", "已停止。", "已停止。");
            return;
        }
        if op == "blur" {
            let desk = ui.global::<Desk>();
            let active = self.practice.snapshot().running || self.training_id.is_some()
                || desk.get_authorized() || (!self.smoke && (self.monitor.busy() || self.devices.busy()));
            self.pending = None;
            if desk.get_confirming() {
                desk.set_confirming(false);
            }
            // Keep unrelated workspace and profile work running. Focus loss
            // revokes only interactive input/capture and the current training request.
            if active || (!self.smoke && desk.get_page() == 1) {
                self.stop_interaction(ui, true);
                say(ui, "Paused and access revoked after focus loss.", "Paused and access revoked after focus loss.",
                    "失去焦點，已暫停並撤銷存取。", "失去焦點，已暫停並撤銷存取。", "失去焦点，已暂停并撤销访问。");
            }
            return;
        }
        if ui.global::<Desk>().get_confirming() {
            return;
        }
        self.dispatch_inner(ui, op, value, false);
    }

    fn dispatch_inner(&mut self, ui: &DeskWindow, op: &str, value: &str, confirmed: bool) {
        let desk = ui.global::<Desk>();
        if op == "profile_check" && (desk.get_consented() || !value.is_empty() || confirmed) {
            return;
        }
        if op == "language" {
            if let Ok(lang) = value.parse::<i32>() {
                if (0..5).contains(&lang) {
                    desk.set_lang(lang);
                    if !self.smoke {
                        self.profile.handle(ui, "language", value, false);
                        self.profile.refresh(ui);
                    }
                }
            }
            return;
        }
        if op == "decline" || op == "exit" {
            if desk.get_dirty() && !confirmed {
                self.confirm(ui, "exit", "");
                return;
            }
            if desk.get_dirty() && !self.smoke {
                self.workspace.handle(ui, "discard", "", true);
            }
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
            if !(0..8).contains(&page) || page == desk.get_page() {
                return;
            }
            if desk.get_dirty() && !confirmed {
                self.confirm(ui, op, value);
                return;
            }
            if desk.get_dirty() && !self.smoke {
                self.workspace.handle(ui, "discard", "", true);
                if desk.get_dirty() {
                    return;
                }
            }
            self.stop_interaction(ui, false);
            if !self.smoke && desk.get_page() == 5 {
                self.workspace.stop(ui);
            }
            desk.set_page(page);
            self.sync_practice(ui);
            say(ui, "Ready.", "Ready.", "已就緒。", "已就緒。", "已就绪。");
            return;
        }
        if desk.get_confirming() {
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
                self.clear_input();
                self.unsupported = false;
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
                if view.running {
                    self.clear_input();
                    self.practice.pause(!view.paused);
                    if !view.paused && !self.smoke {
                        self.devices.stop(ui);
                    }
                    self.last_tick = Instant::now();
                    self.sync_practice(ui);
                }
            }
            "move" | "pointer" => {
                let Some(dir) = direction(value) else { return };
                let keyboard = op == "move";
                let allowed = if keyboard {
                    desk.get_selected_devices() & 1 != 0
                } else {
                    desk.get_selected_devices() & 0b1110 != 0
                };
                let view = self.practice.snapshot();
                if dir == 0 || (allowed && desk.get_page() == 2 && view.running && !view.paused) {
                    if keyboard { self.keyboard = dir; } else { self.pointer = dir; }
                    if dir != 0 { self.last_input = Some(keyboard); }
                    self.apply_input();
                }
            }
            "train" if desk.get_page() == 2 && !self.smoke => {
                if desk.get_busy() || self.training_id.is_some() || self.training.busy()
                    || !self.practice.rows().as_array().is_some_and(|rows| (12..=2048).contains(&rows.len())) {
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
                let handled = handled
                    || self.profile.handle(ui, op, value, confirmed)
                    || self.devices.handle(ui, op, value, confirmed);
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
        let now = Instant::now();
        let elapsed = now.duration_since(self.last_tick).as_millis().min(250) as u64;
        if elapsed == 250 {
            self.last_tick = now;
        } else {
            self.last_tick += Duration::from_millis(elapsed);
        }
        let desk = ui.global::<Desk>();
        if !self.smoke {
            self.monitor.tick(ui);
            self.workspace.tick(ui);
            self.profile.tick(ui);
            self.devices.tick(ui);
            if let Some(input) = self.devices.take_input() {
                let view = self.practice.snapshot();
                if desk.get_page() == 2 && view.running && !view.paused
                    && self.keyboard == 0 && self.pointer == 0 && input.is_finite()
                    && (-1.0..=1.0).contains(&input)
                {
                    self.practice.set_analog(input);
                    self.analog_at = Some(Instant::now());
                }
            }
            if analog_expired(self.analog_at, Instant::now()) {
                self.clear_input();
                self.practice.pause(true);
                self.devices.stop(ui);
                say(ui, "Controller input expired. Practice paused.",
                    "Controller input expired. Practice paused.",
                    "控制器輸入已逾期，練習已暫停。", "控制器輸入已逾期，練習已暫停。", "控制器输入已过期，练习已暂停。");
                self.sync_practice(ui);
            }
            self.receive_model(ui);
            if let Some(reply) = self.training.poll() {
                let expected = self.training_id;
                self.retire_training();
                if expected == Some(reply.id) {
                    let rows = reply.result.ok().and_then(|v| v.get("rows").cloned());
                    if let Some(rows) = rows {
                        if self.practice.install_model(&rows) {
                            self.workspace.sync_model(rows);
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
            self.practice.tick(elapsed);
            let unsupported = self.practice.snapshot().unsupported;
            if desk.get_page() == 3 && unsupported != self.unsupported {
                self.unsupported = unsupported;
                if unsupported {
                    say(ui, "No supported action; using neutral input.", "No supported action; using neutral input.",
                        "沒有足夠支持的操作，使用中立輸入。", "沒有足夠支持的操作，使用中立輸入。", "没有足够支持的操作，使用中立输入。");
                } else {
                    say(ui, "Imitation running.", "Imitation running.", "模仿進行中。", "模仿進行中。", "模仿进行中。");
                }
            }
            self.sync_practice(ui);
        }
        if matches!(desk.get_page(), 2 | 3) {
            self.sync_practice(ui);
        }
        self.update_busy(ui);
        self.needs_timer(ui)
    }

    fn needs_timer(&self, ui: &DeskWindow) -> bool {
        let view = self.practice.snapshot();
        self.training.busy() || (view.running && !view.paused)
            || (!self.smoke && (self.workspace.busy() || self.monitor.busy()
                || self.profile.busy() || self.devices.busy()
                || (ui.global::<Desk>().get_page() == 1 && ui.global::<Desk>().get_running())))
    }
}

type Actions = Rc<RefCell<VecDeque<(String, String)>>>;

// Queue actions emitted by property changes until the current transition ends.
fn drain_actions(shell: &mut Shell, ui: &DeskWindow, actions: &Actions) {
    loop {
        let next = actions.borrow_mut().pop_front();
        let Some((op, value)) = next else { break };
        if op == "stop" || op == "blur" {
            actions.borrow_mut().clear();
        }
        shell.dispatch(ui, &op, &value);
    }
}

fn poll_ms(shell: &Shell, ui: &DeskWindow) -> u64 {
    let desk = ui.global::<Desk>();
    if !shell.smoke && desk.get_page() == 1 && desk.get_authorized() && desk.get_running() {
        (500 / u64::from(shell.rates.key)).max(1)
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
    let idle = if !shell.smoke && active.is_none() { shell.profile.idle_delay_ms() } else { None };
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
    practice.set_input(1);
    practice.tick(34);
    practice.set_input(0);
    let view = practice.snapshot();
    let rows = practice.rows();
    practice.pause(true);
    practice.stop();
    view.running && rows.is_array() && !practice.snapshot().running
        && serde_json::to_value(rows).is_ok() && practice.install_model(&synthetic_model())
        && practice.start(true)
}

pub fn run(smoke: bool) -> Result<bool, slint::PlatformError> {
    let ui = DeskWindow::new()?;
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
        ui.global::<Desk>().on_action(move |op, value| {
            if let Some(ui) = weak_ui.upgrade() {
                let event = (op.to_string(), value.to_string());
                if event.0 == "stop" || event.0 == "blur" {
                    let mut queue = actions.borrow_mut();
                    let stop_pending = queue.front().is_some_and(|(op, _)| op == "stop");
                    if event.0 == "stop" || !stop_pending {
                        queue.clear();
                        queue.push_front(event);
                    }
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
        // Window focus is delivered by winit even when no Slint control has focus.
        ui.window().on_winit_window_event(move |_, event| {
            if matches!(event, winit::event::WindowEvent::Focused(false)) {
                if let Some(ui) = weak_ui.upgrade() {
                    ui.global::<Desk>().invoke_action("blur".into(), "".into());
                }
            }
            EventResult::Propagate
        });
    }
    {
        let weak_ui = ui.as_weak();
        let state = Rc::clone(&state);
        ui.window().on_close_requested(move || {
            if let Some(ui) = weak_ui.upgrade() {
                let Ok(mut shell) = state.try_borrow_mut() else {
                    return slint::CloseRequestResponse::KeepWindowShown;
                };
                if ui.global::<Desk>().get_dirty() {
                    shell.confirm(&ui, "exit", "");
                    return slint::CloseRequestResponse::KeepWindowShown;
                }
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
        smoke_timer.start(TimerMode::Repeated, Duration::from_millis(35), move || {
            let Some(ui) = weak_ui.upgrade() else { return };
            let mut shell = state.borrow_mut();
            // Use a deterministic synthetic delta even on a heavily loaded host.
            shell.last_tick = Instant::now() - Duration::from_millis(35);
            shell.tick(&ui);
            let desk = ui.global::<Desk>();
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
                23 => { shell.dispatch(&ui, "move", "1"); }
                24 => {
                    shell.dispatch(&ui, "move", "0");
                    passed &= shell.practice.rows().is_array();
                    shell.dispatch(&ui, "pause", "");
                    passed &= shell.practice.snapshot().paused;
                }
                25 => { shell.dispatch(&ui, "pause", ""); passed &= !shell.practice.snapshot().paused; }
                26 => {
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
                    ok.set(passed);
                    shell.shutdown(&ui);
                    let _ = ui.hide();
                    let _ = slint::quit_event_loop();
                }
                _ => {}
            }
            drain_actions(&mut shell, &ui, &actions);
            step += 1;
        });
    } else {
        schedule(&timer, &period, &state, &actions, &ui);
    }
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
    use super::{analog_expired, confirmation_is_current, direction, select_delay};
    use std::time::{Duration, Instant};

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
    fn controller_input_expires_without_new_evidence() {
        let now = Instant::now();
        assert!(!analog_expired(None, now));
        assert!(!analog_expired(Some(now), now + Duration::from_millis(100)));
        assert!(analog_expired(Some(now), now + Duration::from_millis(101)));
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
