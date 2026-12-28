//! Local device selection and bounded, consent-scoped controller reads.
//! OpenAI-Codex_Inputs
//! OpenAI-Codex_ControlMap

use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use serde_json::json;
use slint::{ComponentHandle, ModelRc, SharedString, VecModel};

use crate::messages::tr;
use crate::worker::Worker;
use crate::{Desk, DeskWindow};

const INPUT_AGE: Duration = Duration::from_millis(100);
const POLL_INTERVAL: Duration = Duration::from_millis(35);
const START_LIMIT: Duration = Duration::from_secs(5);
// OpenAI-Codex_SourceCode03: match the frozen bridge's bounded close wait.
const WORKER_CLOSE_LIMIT: Duration = Duration::from_millis(350);
const DEVICE_MASK: i32 = (1 << 14) - 1;
const LABELS: [[&str; 5]; 14] = [
    ["Keyboard", "Keyboard", "鍵盤", "鍵盤", "键盘"],
    ["Mouse / touchpad pointer", "Mouse / touchpad pointer", "滑鼠／觸控板指標", "滑鼠／觸控板指標", "鼠标／触控板指针"],
    ["Touchscreen", "Touchscreen", "觸控螢幕", "觸控螢幕", "触摸屏"],
    ["Stylus / pen", "Stylus / pen", "觸控筆", "觸控筆", "触控笔"],
    ["Game controller", "Game controller", "遊戲控制器", "遊戲控制器", "游戏控制器"],
    ["Steering wheel", "Steering wheel", "軚盤", "方向盤", "方向盘"],
    ["Accelerator pedal", "Accelerator pedal", "油門踏板", "油門踏板", "油门踏板"],
    ["Brake pedal", "Brake pedal", "制動踏板", "煞車踏板", "刹车踏板"],
    ["Clutch pedal", "Clutch pedal", "離合器踏板", "離合器踏板", "离合器踏板"],
    ["Gear shifter", "Gear shifter", "排檔桿", "排檔桿", "换挡杆"],
    ["Flight stick", "Flight stick", "飛行搖桿", "飛行搖桿", "飞行摇杆"],
    ["Throttle lever", "Throttle lever", "油門桿", "油門桿", "油门杆"],
    ["Rudder pedals", "Rudder pedals", "方向舵踏板", "方向舵踏板", "方向舵踏板"],
    ["Arcade stick", "Arcade stick", "街機搖桿", "街機搖桿", "街机摇杆"],
];

#[derive(Clone, Copy)]
enum Notice {
    Ready,
    Bind,
    Busy,
    Connected,
    Unavailable,
    StopFirst,
    Invalid,
    Canvas,
    Bound,
    Tested(f64),
    Restart,
}

// OpenAI-Codex_ControlMap: one explicitly selected control per source.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Control {
    Axis(u8),
    Pov,
    Buttons(u8, u8),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Binding {
    slot: u8,
    control: Control,
}

impl Binding {
    fn parse(value: &str) -> Option<(usize, Self)> {
        let parts: Vec<_> = value.split(',').collect();
        let (source, slot, control) = match parts.as_slice() {
            [source, slot, "pov"] => (*source, *slot, Control::Pov),
            [source, slot, "buttons", left, right] => {
                let left = index(left, 31)? as u8;
                let right = index(right, 31)? as u8;
                if left == right { return None; }
                (*source, *slot, Control::Buttons(left, right))
            }
            [source, slot, axis] => (*source, *slot, Control::Axis(index(axis, 5)? as u8)),
            _ => return None,
        };
        let source = index(source, 13).filter(|i| *i >= 4)?;
        let slot = index(slot, 15)? as u8;
        Some((source, Self { slot, control }))
    }

    fn poll_value(self, source: usize) -> serde_json::Value {
        match self.control {
            Control::Axis(axis) => json!([source, self.slot, axis]),
            Control::Pov => json!([source, self.slot, "pov"]),
            Control::Buttons(left, right) => json!([source, self.slot, "buttons", left, right]),
        }
    }

    fn test_value(self, source: usize) -> serde_json::Value {
        match self.control {
            Control::Axis(axis) => json!({"index": source, "slot": self.slot, "axis": axis, "focused": true}),
            Control::Pov => json!({"index": source, "slot": self.slot, "pov": true, "focused": true}),
            Control::Buttons(left, right) =>
                json!({"index": source, "slot": self.slot, "buttons": [left, right], "focused": true}),
        }
    }
}

#[derive(Clone, Copy)]
enum Request {
    Warm,
    Poll,
    Test,
}

struct Deferred {
    op: &'static str,
    params: serde_json::Value,
    kind: Request,
}

struct Pending {
    id: u64,
    started: Instant,
    kind: Request,
}

/// Owns selections and one lazy worker. Physical identities are never inferred.
pub struct Devices {
    worker: Worker,
    retiring: Option<JoinHandle<bool>>,
    cleanup_uncertain: bool,
    bindings: [Option<Binding>; 14],
    pending: Option<Pending>,
    deferred: Option<Deferred>,
    opened: bool,
    input: Option<(f64, Instant)>,
    last_poll: Option<Instant>,
    active: bool,
    blocked: bool,
    lang: i32,
    notice: Notice,
}

impl Default for Devices {
    fn default() -> Self {
        Self {
            worker: Worker::default(), retiring: None, cleanup_uncertain: false, bindings: [None; 14],
            pending: None, deferred: None, opened: false, input: None, last_poll: None, active: false,
            blocked: false, lang: -1, notice: Notice::Ready,
        }
    }
}

fn index(value: &str, maximum: usize) -> Option<usize> {
    // Reject signs, whitespace and noncanonical numbers at the action boundary.
    let parsed = value.parse::<usize>().ok()?;
    (parsed <= maximum && parsed.to_string() == value).then_some(parsed)
}

impl Devices {
    fn render(&mut self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        let lang = desk.get_lang();
        if self.lang != lang {
            let labels: Vec<SharedString> = LABELS.iter()
                .map(|v| tr(lang, v[0], v[1], v[2], v[3], v[4])).collect();
            desk.set_devices(ModelRc::new(VecModel::from(labels)));
            self.lang = lang;
        }
        let notice = if self.cleanup_uncertain { Notice::Restart } else { self.notice };
        let words = match notice {
            Notice::Ready => ["Select inputs and bind controllers.", "Select inputs and bind controllers.", "請選擇輸入並綁定控制器。", "請選擇輸入並綁定控制器。", "请选择输入并绑定控制器。"],
            Notice::Bind => ["Bind each selected controller before Teach.", "Bind each selected controller before Teach.", "請先綁定每個已選控制器。", "請先綁定每個已選控制器。", "请先绑定每个已选控制器。"],
            Notice::Busy => ["Reading the selected controller.", "Reading the selected controller.", "正在讀取所選控制器。", "正在讀取所選控制器。", "正在读取所选控制器。"],
            Notice::Connected => ["Selected controls are available.", "Selected controls are available.", "所選控制項可用。", "所選控制項可用。", "所选控制项可用。"],
            Notice::Unavailable => ["Controller input is unavailable. Stop and check the binding.", "Controller input is unavailable. Stop and check the binding.", "控制器輸入不可用。請停止並檢查綁定。", "控制器輸入無法使用。請停止並檢查綁定。", "控制器输入不可用。请停止并检查绑定。"],
            Notice::StopFirst => ["Stop Teach before changing or testing devices.", "Stop Teach before changing or testing devices.", "請先停止教學再變更或測試裝置。", "請先停止教學再變更或測試裝置。", "请先停止教学再更改或测试设备。"],
            Notice::Invalid => ["Invalid device binding.", "Invalid device binding.", "裝置綁定無效。", "裝置綁定無效。", "设备绑定无效。"],
            Notice::Canvas => ["Test keyboard and pointer input on the Teach canvas.", "Test keyboard and pointer input on the Teach canvas.", "請在教學畫布測試鍵盤及指標輸入。", "請在教學畫布測試鍵盤及指標輸入。", "请在教学画布测试键盘和指针输入。"],
            Notice::Bound => ["Controller binding saved for this session.", "Controller binding saved for this session.", "已在本次工作階段儲存控制器綁定。", "已在本次工作階段儲存控制器綁定。", "已在本次会话保存控制器绑定。"],
            Notice::Restart => ["Controller cleanup could not be confirmed. Restart ShadowPlayer.", "Controller cleanup could not be confirmed. Restart ShadowPlayer.", "無法確認控制器已關閉。請重新啟動 ShadowPlayer。", "無法確認控制器已關閉。請重新啟動 ShadowPlayer。", "无法确认控制器已关闭。请重新启动 ShadowPlayer。"],
            Notice::Tested(_) => ["Controller test", "Controller test", "控制器測試", "控制器測試", "控制器测试"],
        };
        let mut label = tr(lang, words[0], words[1], words[2], words[3], words[4]).to_string();
        if let Notice::Tested(value) = notice {
            label.push_str(&format!(": {value:.3}"));
        }
        desk.set_device_status(label.into());
    }

    // Cancel immediately. Only one bounded reaper may own the old worker.
    fn retire(&mut self) {
        self.input = None;
        self.pending = None;
        self.deferred = None;
        self.last_poll = None;
        if !self.opened { return; }
        self.opened = false;
        self.worker.cancel();
        if self.retiring.is_none() {
            let worker = std::mem::take(&mut self.worker);
            self.retiring = Some(thread::spawn(move || {
                let mut worker = worker;
                let started = Instant::now();
                worker.close();
                // A timeout can detach the bridge supervisor. Do not start another
                // worker unless close completed before its bounded wait expired.
                started.elapsed() < WORKER_CLOSE_LIMIT
            }));
        }
    }

    fn collect_retired(&mut self) -> bool {
        if self.retiring.as_ref().is_some_and(|handle| handle.is_finished()) {
            if let Some(handle) = self.retiring.take() {
                if !matches!(handle.join(), Ok(true)) {
                    self.cleanup_uncertain = true;
                    return true;
                }
            }
        }
        false
    }

    fn send(&mut self, op: &str, params: serde_json::Value, kind: Request) -> bool {
        let started = Instant::now();
        match self.worker.submit(op, params) {
            Ok(id) => {
                self.pending = Some(Pending { id, started, kind });
                true
            }
            Err(_) => {
                self.retire();
                false
            }
        }
    }

    fn submit(&mut self, op: &'static str, params: serde_json::Value, kind: Request) -> bool {
        self.collect_retired();
        if self.cleanup_uncertain || self.retiring.is_some() || self.pending.is_some() || self.worker.busy() {
            return false;
        }
        if !self.opened {
            // Warm the local process before timing a hardware observation.
            self.opened = true;
            self.deferred = Some(Deferred { op, params, kind });
            return self.send("ping", json!({}), Request::Warm);
        }
        self.send(op, params, kind)
    }

    /// Handle only explicit device actions. Movement is owned by the shell.
    pub fn handle(&mut self, ui: &DeskWindow, op: &str, value: &str, _confirmed: bool) -> bool {
        if !matches!(op, "device" | "device-bind" | "device-test") {
            return false;
        }
        let desk = ui.global::<Desk>();
        if !desk.get_consented() {
            return true;
        }
        if desk.get_running() || desk.get_paused() {
            self.notice = Notice::StopFirst;
            self.render(ui);
            return true;
        }
        self.collect_retired();
        if self.cleanup_uncertain { self.render(ui); return true; }
        if self.opened && self.pending.is_none() { self.retire(); }
        if self.pending.is_some() || self.retiring.is_some() {
            self.notice = Notice::Busy;
            self.render(ui);
            return true;
        }
        match op {
            "device" => {
                if let Some(i) = index(value, 13) {
                    desk.set_selected_devices((desk.get_selected_devices() & DEVICE_MASK) ^ (1 << i));
                    self.notice = Notice::Ready;
                    self.blocked = false;
                } else {
                    self.notice = Notice::Invalid;
                }
            }
            "device-bind" => {
                if let Some((i, binding)) = Binding::parse(value) {
                    self.bindings[i] = Some(binding);
                    self.notice = Notice::Bound;
                    self.blocked = false;
                } else {
                    self.notice = Notice::Invalid;
                }
            }
            "device-test" => {
                match index(value, 13) {
                    Some(i) if i < 4 => self.notice = Notice::Canvas,
                    Some(i) => {
                        if let Some(binding) = self.bindings[i] {
                            self.notice = if self.submit("devices_test", binding.test_value(i), Request::Test) {
                                Notice::Busy
                            } else { Notice::Unavailable };
                        } else {
                            self.notice = Notice::Bind;
                        }
                    }
                    None => self.notice = Notice::Invalid,
                }
            }
            _ => unreachable!(),
        }
        self.render(ui);
        true
    }

    /// Poll without waiting. The shell revokes this session on blur, pause and navigation.
    pub fn tick(&mut self, ui: &DeskWindow) {
        if self.collect_retired() { self.render(ui); }
        let desk = ui.global::<Desk>();
        let language_changed = self.lang != desk.get_lang();
        let active = desk.get_consented() && desk.get_page() == 2
            && desk.get_running() && !desk.get_paused();
        if self.active && !active {
            self.retire();
            self.blocked = false;
        }
        self.active = active;
        if active && self.deferred.as_ref().is_some_and(|d| matches!(d.kind, Request::Test))
            || active && self.pending.as_ref().is_some_and(|p| matches!(p.kind, Request::Test))
        {
            self.notice = Notice::Unavailable;
            self.retire();
            self.render(ui);
        }
        if let Some(reply) = self.worker.poll() {
            if let Some(pending) = self.pending.take().filter(|p| p.id == reply.id) {
                let timely = pending.started.elapsed() <= INPUT_AGE;
                let value = reply.result.as_ref().ok().and_then(|v| v.get("value").and_then(|v| v.as_f64()))
                    .filter(|v| v.is_finite() && (-1.0..=1.0).contains(v));
                match pending.kind {
                    Request::Warm => {
                        let ready = pending.started.elapsed() <= START_LIMIT
                            && reply.result.as_ref().ok().and_then(|v| v.get("version"))
                                .and_then(|v| v.as_str()) == Some("1.1.1");
                        let deferred = self.deferred.take();
                        let allowed = deferred.as_ref().is_some_and(|d| match d.kind {
                            Request::Poll => active,
                            Request::Test => desk.get_consented() && !desk.get_running() && !desk.get_paused(),
                            Request::Warm => false,
                        });
                        if ready && allowed {
                            if let Some(job) = deferred {
                                if !self.send(job.op, job.params, job.kind) {
                                    self.blocked = active;
                                    self.notice = Notice::Unavailable;
                                    self.render(ui);
                                }
                            }
                        } else {
                            self.blocked = active;
                            self.notice = Notice::Unavailable;
                            self.retire();
                            self.render(ui);
                        }
                    }
                    Request::Test => {
                        self.notice = if timely { value.map(Notice::Tested).unwrap_or(Notice::Unavailable) }
                            else { Notice::Unavailable };
                        self.retire();
                    }
                    Request::Poll if active && timely && value.is_some() => {
                        self.input = value.map(|v| (v, pending.started));
                        self.notice = Notice::Connected;
                    }
                    Request::Poll => {
                        self.input = None;
                        self.blocked = true;
                        self.notice = Notice::Unavailable;
                        self.retire();
                    }
                }
                self.render(ui);
            }
        }
        if self.pending.as_ref().is_some_and(|p| p.started.elapsed() >
            if matches!(p.kind, Request::Warm) { START_LIMIT } else { INPUT_AGE }) {
            self.blocked = true;
            self.notice = Notice::Unavailable;
            self.retire();
            self.render(ui);
        }
        if active && !self.cleanup_uncertain && !self.blocked && self.pending.is_none() && self.retiring.is_none() {
            let selected = desk.get_selected_devices() & DEVICE_MASK;
            let indices: Vec<usize> = (4..14).filter(|i| selected & (1_i32 << *i) != 0).collect();
            if !indices.is_empty() && self.last_poll.map_or(true, |at| at.elapsed() >= POLL_INTERVAL) {
                if indices.iter().any(|i| self.bindings[*i].is_none()) {
                    self.blocked = true;
                    self.notice = Notice::Bind;
                    self.render(ui);
                } else {
                    let bindings: Vec<_> = indices.iter().map(|i| {
                        self.bindings[*i].unwrap().poll_value(*i)
                    }).collect();
                    if self.submit("devices_poll", json!({
                        "selected": selected, "bindings": bindings, "focused": true
                    }), Request::Poll) {
                        self.last_poll = Some(Instant::now());
                    } else {
                        self.blocked = true;
                        self.notice = Notice::Unavailable;
                        self.render(ui);
                    }
                }
            }
        }
        if language_changed { self.render(ui); }
    }

    /// Check explicit mappings only. Device availability still requires a fresh read.
    pub fn bindings_ready(&self, selected: i32) -> bool {
        selected >= 0 && selected & !DEVICE_MASK == 0
            && (4..14).all(|i| selected & (1_i32 << i) == 0 || self.bindings[i].is_some())
    }

    /// Return each verified response at most once, while its request is still fresh.
    pub fn take_input(&mut self) -> Option<f64> {
        self.input.take().and_then(|(value, at)| (at.elapsed() <= INPUT_AGE).then_some(value))
    }

    pub fn stop(&mut self, ui: &DeskWindow) {
        self.retire();
        self.active = false;
        self.blocked = false;
        self.input = None;
        self.notice = Notice::Ready;
        self.render(ui);
    }

    pub fn busy(&self) -> bool {
        self.pending.is_some() || self.worker.busy() || self.retiring.is_some()
    }
}

impl Drop for Devices {
    fn drop(&mut self) {
        self.retire();
        // Final shutdown must not abandon the bounded reaper.
        if let Some(handle) = self.retiring.take() { let _ = handle.join(); }
    }
}

#[cfg(test)]
mod control_map_tests {
    use super::{Binding, Control, Devices};

    #[test]
    fn accepts_only_explicit_canonical_controls() {
        for (text, control) in [
            ("4,0,0", Control::Axis(0)),
            ("13,15,5", Control::Axis(5)),
            ("4,2,pov", Control::Pov),
            ("13,15,buttons,0,31", Control::Buttons(0, 31)),
        ] {
            assert_eq!(Binding::parse(text).unwrap().1.control, control);
        }
        for text in [
            "3,0,pov", "14,0,pov", "4,16,pov", "4,0,6", "4,0,POV",
            "4,0,buttons,1,1", "4,0,buttons,0,32", "4,0,buttons,-1,1",
            "04,0,pov", "4,0,buttons,01,2", "4,0,pov,1",
        ] {
            assert!(Binding::parse(text).is_none(), "{text}");
        }
    }

    #[test]
    fn ipc_preserves_control_kind_and_requires_every_selected_binding() {
        let mut devices = Devices::default();
        assert!(devices.bindings_ready(3));
        assert!(!devices.bindings_ready(1 << 4));
        let (source, binding) = Binding::parse("4,2,pov").unwrap();
        assert_eq!(binding.poll_value(source), serde_json::json!([4, 2, "pov"]));
        assert_eq!(binding.test_value(source),
            serde_json::json!({"index": 4, "slot": 2, "pov": true, "focused": true}));
        devices.bindings[source] = Some(binding);
        let (source, binding) = Binding::parse("13,15,buttons,0,31").unwrap();
        assert_eq!(binding.poll_value(source), serde_json::json!([13, 15, "buttons", 0, 31]));
        assert_eq!(binding.test_value(source),
            serde_json::json!({"index": 13, "slot": 15, "buttons": [0, 31], "focused": true}));
        assert!(!devices.bindings_ready((1 << 4) | (1 << 13)));
        devices.bindings[source] = Some(binding);
        assert!(devices.bindings_ready((1 << 4) | (1 << 13)));
        assert!(!devices.bindings_ready(-1));
        assert!(!devices.bindings_ready(1 << 14));
    }
}
