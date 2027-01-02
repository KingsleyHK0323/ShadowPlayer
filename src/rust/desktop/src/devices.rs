//! Local device selection and bounded, consent-scoped controller reads.
//! OpenAI-Codex_Inputs
//! OpenAI-Codex_ControlMap
//! OpenAI-Codex_CalibBridge
//! OpenAI-Codex_InputState
//! OpenAI-Codex_SourceCode02
//! OpenAI-Codex_DeviceOverlapV
//! OpenAI-Codex_SharedButtonW
//! OpenAI-Codex_WinInputAQ
//! OpenAI-Codex_ControllerIdentityBA
//! OpenAI-Codex_main_regression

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
const CONTROLLER_MASK: i32 = DEVICE_MASK & !0x0f;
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
    Conflict,
    Expired,
    StopFirst,
    Invalid,
    Overlap,
    Canvas,
    Bound,
    Draft,
    Tested(f64),
    Restart,
    Rebind,
}

// OpenAI-Codex_CalibBridge: canonical, bounded axis calibration.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Calibration {
    min: u16,
    center: u16,
    max: u16,
    deadzone: u8,
    unipolar: u8,
    inverted: u8,
    zero_at_max: u8,
}

impl Calibration {
    fn parse(values: [&str; 7]) -> Option<Self> {
        let min = index(values[0], 65535)? as u16;
        let supplied_center = index(values[1], 65535)? as u16;
        let max = index(values[2], 65535)? as u16;
        let deadzone = index(values[3], 99)? as u8;
        let unipolar = index(values[4], 1)? as u8;
        let inverted = index(values[5], 1)? as u8;
        let zero_at_max = index(values[6], 1)? as u8;
        if zero_at_max == 1 && unipolar == 0 { return None; }
        let center = if unipolar == 1 {
            if u32::from(min) + 2 > u32::from(max) { return None; }
            // Unipolar axes use an endpoint. Keep the wire midpoint canonical.
            ((u32::from(min) + u32::from(max)) / 2) as u16
        } else {
            if !(min < supplied_center && supplied_center < max) { return None; }
            supplied_center
        };
        Some(Self { min, center, max, deadzone, unipolar, inverted, zero_at_max })
    }

    fn defaults(source: usize) -> Self {
        Self { min: 0, center: 32767, max: 65535, deadzone: 8,
            unipolar: u8::from(matches!(source, 6 | 7 | 8 | 11)), inverted: 0, zero_at_max: 0 }
    }

    fn values(self) -> [u32; 7] {
        [u32::from(self.min), u32::from(self.center), u32::from(self.max),
            u32::from(self.deadzone), u32::from(self.unipolar), u32::from(self.inverted),
            u32::from(self.zero_at_max)]
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Control {
    Axis(u8, Option<Calibration>),
    Pov,
    Buttons(u8, u8),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Binding {
    slot: u8,
    control: Control,
}

impl Binding {
    fn overlaps(self, other: Self) -> bool {
        if self.slot != other.slot { return false; }
        match (self.control, other.control) {
            (Control::Axis(a, _), Control::Axis(b, _)) => a == b,
            (Control::Pov, Control::Pov) => true,
            // Either shared physical button makes the selected controls ambiguous.
            (Control::Buttons(a, b), Control::Buttons(c, d)) =>
                a == c || a == d || b == c || b == d,
            _ => false,
        }
    }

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
            [source, slot, axis] => (*source, *slot, Control::Axis(index(axis, 5)? as u8, None)),
            [source, slot, axis, min, center, max, deadzone, unipolar, inverted, zero] => {
                let calibration = Calibration::parse([min, center, max, deadzone, unipolar, inverted, zero])?;
                (*source, *slot, Control::Axis(index(axis, 5)? as u8, Some(calibration)))
            }
            _ => return None,
        };
        let source = index(source, 13).filter(|i| *i >= 4)?;
        let slot = index(slot, 15)? as u8;
        Some((source, Self { slot, control }))
    }

    fn poll_value(self, source: usize) -> serde_json::Value {
        match self.control {
            Control::Axis(axis, Some(c)) => json!([source, self.slot, axis, c.min, c.center, c.max,
                c.deadzone, c.unipolar, c.inverted, c.zero_at_max]),
            Control::Axis(axis, None) => json!([source, self.slot, axis]),
            Control::Pov => json!([source, self.slot, "pov"]),
            Control::Buttons(left, right) => json!([source, self.slot, "buttons", left, right]),
        }
    }

    fn test_value(self, source: usize) -> serde_json::Value {
        match self.control {
            Control::Axis(axis, Some(c)) => json!({"index": source, "slot": self.slot, "axis": axis,
                "focused": true, "calibration": c.values()}),
            Control::Axis(axis, None) => json!({"index": source, "slot": self.slot, "axis": axis, "focused": true}),
            Control::Pov => json!({"index": source, "slot": self.slot, "pov": true, "focused": true}),
            Control::Buttons(left, right) =>
                json!({"index": source, "slot": self.slot, "buttons": [left, right], "focused": true}),
        }
    }

    // Fixed-width UI state mirrors the applied binding, even while a draft exists.
    fn applied_values(self, source: usize) -> [i32; 12] {
        let (kind, axis, left, right, calibration) = match self.control {
            Control::Axis(axis, c) => (0, i32::from(axis), -1, -1, c.unwrap_or_else(|| Calibration::defaults(source))),
            Control::Pov => (1, -1, -1, -1, Calibration::defaults(source)),
            Control::Buttons(left, right) => (2, -1, i32::from(left), i32::from(right), Calibration::defaults(source)),
        };
        let c = calibration;
        [i32::from(self.slot), kind, axis, left, right, i32::from(c.min), i32::from(c.center),
            i32::from(c.max), i32::from(c.deadzone), i32::from(c.unipolar),
            i32::from(c.inverted), i32::from(c.zero_at_max)]
    }

    fn summary(self, source: usize, lang: i32) -> String {
        let slot = tr(lang, "Slot", "Slot", "插槽", "插槽", "槽位");
        let control = match self.control {
            Control::Axis(axis, calibration) => {
                let c = calibration.unwrap_or_else(|| Calibration::defaults(source));
                let axis_name = ["X", "Y", "Z", "R", "U", "V"][usize::from(axis)];
                let axis_label = tr(lang, "Axis", "Axis", "軸向", "軸向", "轴向");
                let range = if c.unipolar == 1 {
                    tr(lang, "Min / max", "Min / max", "最小／最大", "最小／最大", "最小／最大")
                } else {
                    tr(lang, "Min / center / max", "Min / centre / max", "最小／中心／最大", "最小／中心／最大", "最小／中心／最大")
                };
                let dead = tr(lang, "Dead zone", "Dead zone", "死區", "死區", "死区");
                let polarity = if c.unipolar == 1 {
                    tr(lang, "Unipolar", "Unipolar", "單極", "單極", "单极")
                } else { tr(lang, "Bipolar", "Bipolar", "雙極", "雙極", "双极") };
                let invert = if c.inverted == 1 && c.unipolar == 1 {
                    tr(lang, "Negative direction", "Negative direction", "負方向", "負方向", "负方向")
                } else if c.inverted == 1 {
                    tr(lang, "Inverted", "Inverted", "反向", "反向", "反向")
                } else { tr(lang, "Normal", "Normal", "正常", "正常", "正常") };
                let zero = if c.zero_at_max == 1 {
                    tr(lang, "Zero at max", "Zero at max", "最大值為零點", "最大值為零點", "最大值为零点")
                } else if c.unipolar == 1 {
                    tr(lang, "Zero at min", "Zero at min", "最小值為零點", "最小值為零點", "最小值为零点")
                } else { tr(lang, "Center zero", "Centre zero", "中心零點", "中心零點", "中心零点") };
                let limits = if c.unipolar == 1 { format!("{} / {}", c.min, c.max) }
                    else { format!("{} / {} / {}", c.min, c.center, c.max) };
                format!("{axis_label} {axis_name} · {range} {limits} · {dead} {}% · {polarity} · {invert} · {zero}",
                    c.deadzone)
            }
            Control::Pov => tr(lang, "Direction pad (POV)", "Direction pad (POV)", "方向帽（POV）", "方向帽（POV）", "方向帽（POV）").to_string(),
            Control::Buttons(left, right) => {
                let l = tr(lang, "Left button", "Left button", "向左按鈕", "向左按鈕", "向左按钮");
                let r = tr(lang, "Right button", "Right button", "向右按鈕", "向右按鈕", "向右按钮");
                format!("{l} {} · {r} {}", u16::from(left) + 1, u16::from(right) + 1)
            }
        };
        format!("{slot} {} · {control}", u16::from(self.slot) + 1)
    }
}

// Physical identity excludes calibration and direction. A slot may still host
// distinct axes, a POV and button pairs.
fn overlaps_selected_binding(
    binding: Binding, source: usize, bindings: &[Option<Binding>; 14], selected: i32,
) -> bool {
    (4..14).any(|i| i != source && selected & (1_i32 << i) != 0
        && bindings[i].is_some_and(|other| binding.overlaps(other)))
}

fn selected_bindings_overlap(bindings: &[Option<Binding>; 14], selected: i32) -> bool {
    (4..14).any(|i| selected & (1_i32 << i) != 0 && bindings[i].is_some_and(|binding|
        overlaps_selected_binding(binding, i, bindings, selected)))
}

fn applied_model(bindings: &[Option<Binding>; 14]) -> Vec<i32> {
    let mut values = Vec::with_capacity(14 * 12);
    for (source, binding) in bindings.iter().enumerate() {
        values.extend_from_slice(&binding.map_or([-1; 12], |b| b.applied_values(source)));
    }
    values
}

#[derive(Clone, Copy)]
struct TestRequest {
    index: usize,
    selected: i32,
    page: i32,
    binding: Binding,
    expected: Option<DeviceIdentity>,
}

#[derive(Clone, Copy)]
enum Request {
    Warm,
    Poll(i32),
    Test(TestRequest),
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
    identities: [Option<DeviceIdentity>; 14],
    rebind: [bool; 14],
    active_selected: i32,
    drafts: [bool; 14],
    rendered: Option<(i32, [Option<Binding>; 14], [bool; 14])>,
    pending: Option<Pending>,
    deferred: Option<Deferred>,
    opened: bool,
    input: Option<(f64, Instant)>,
    observed_at: Option<Instant>,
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
            identities: [None; 14], rebind: [false; 14], active_selected: 0,
            drafts: [false; 14], rendered: None,
            pending: None, deferred: None, opened: false, input: None, observed_at: None, last_poll: None, active: false,
            blocked: false, lang: -1, notice: Notice::Ready,
        }
    }
}

fn index(value: &str, maximum: usize) -> Option<usize> {
    // Reject signs, whitespace and noncanonical numbers at the action boundary.
    let parsed = value.parse::<usize>().ok()?;
    (parsed <= maximum && parsed.to_string() == value).then_some(parsed)
}

fn fresh_at(started: Instant, now: Instant) -> bool {
    now.checked_duration_since(started).is_some_and(|age| age <= INPUT_AGE)
}

// Validate the complete selected set before accepting either a sample or a conflict.
fn read_states(result: &serde_json::Value, selected: i32, allow_conflict: bool) -> Option<bool> {
    let object = result.as_object()?;
    if object.len() != 2 || selected <= 0 || selected & !CONTROLLER_MASK != 0 { return None; }
    let states = result.get("states")?.as_array()?;
    let mut seen = 0_i32;
    let mut conflict = false;
    for state in states {
        let pair = state.as_array()?;
        if pair.len() != 2 { return None; }
        match pair[1].as_str()? {
            "connected" => (),
            "direction_conflict" if allow_conflict => conflict = true,
            _ => return None,
        }
        let index = usize::try_from(pair[0].as_u64()?).ok()?;
        if !(4..14).contains(&index) { return None; }
        let bit = 1_i32 << index;
        if selected & bit == 0 || seen & bit != 0 { return None; }
        seen |= bit;
    }
    (seen == selected).then_some(conflict)
}

// A numeric zero is valid only when every requested control was read without conflict.
fn read_value(result: &serde_json::Value, selected: i32) -> Option<f64> {
    if read_states(result, selected, false) != Some(false) { return None; }
    result.get("value")?.as_f64().filter(|value| value.is_finite() && (-1.0..=1.0).contains(value))
}

fn read_conflict(result: &serde_json::Value, selected: i32) -> bool {
    read_states(result, selected, true) == Some(true)
        && result.get("value").is_some_and(serde_json::Value::is_null)
}

// OpenAI-Codex_ControllerIdentityBA: These identities never leave the local session.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum IdentityPlatform { Windows, Linux }

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum DeviceIdentity {
    Windows([i64; 16]),
    Linux([i64; 4]),
}

fn identity_platform() -> Option<IdentityPlatform> {
    if cfg!(target_os = "windows") { Some(IdentityPlatform::Windows) }
    else if cfg!(target_os = "linux") { Some(IdentityPlatform::Linux) }
    else { None }
}

impl DeviceIdentity {
    fn platform(self) -> IdentityPlatform {
        match self { Self::Windows(_) => IdentityPlatform::Windows, Self::Linux(_) => IdentityPlatform::Linux }
    }

    fn wire(self) -> serde_json::Value {
        match self { Self::Windows(v) => json!(v), Self::Linux(v) => json!(v) }
    }

    fn parse(value: &serde_json::Value, platform: IdentityPlatform) -> Option<Self> {
        let items = value.as_array()?;
        match platform {
            IdentityPlatform::Windows => {
                if items.len() != 16 { return None; }
                let mut out = [0_i64; 16];
                for (dst, item) in out.iter_mut().zip(items) { *dst = item.as_i64()?; }
                if !(1..=65535).contains(&out[0]) || !(1..=65535).contains(&out[1])
                    || !(0..=32).contains(&out[2]) || !(0..=1).contains(&out[3])
                    || !out[4..].chunks_exact(2).all(|p|
                        (p[0] == -1 && p[1] == -1) || (0 <= p[0] && p[0] < p[1] && p[1] <= 65535))
                { return None; }
                Some(Self::Windows(out))
            }
            IdentityPlatform::Linux => {
                if items.len() != 4 { return None; }
                let mut out = [0_i64; 4];
                for (dst, item) in out.iter_mut().zip(items) {
                    *dst = item.as_i64()?;
                    if *dst <= 0 { return None; }
                }
                Some(Self::Linux(out))
            }
        }
    }
}

// Resolve every selected binding on the same slot before making a request.
fn slot_identity(index: usize, selected: i32, bindings: &[Option<Binding>; 14],
    identities: &[Option<DeviceIdentity>; 14], platform: IdentityPlatform) -> Option<Option<DeviceIdentity>>
{
    if !(4..14).contains(&index) || selected < 0 || selected & !DEVICE_MASK != 0
        || selected & (1_i32 << index) == 0 { return None; }
    let slot = bindings[index]?.slot;
    let mut expected = None;
    for i in 4..14 {
        if selected & (1_i32 << i) == 0 || bindings[i].is_none_or(|b| b.slot != slot) { continue; }
        if let Some(identity) = identities[i] {
            if identity.platform() != platform || expected.is_some_and(|old| old != identity) { return None; }
            expected = Some(identity);
        }
    }
    Some(expected)
}

fn resolved_identities(selected: i32, bindings: &[Option<Binding>; 14],
    identities: &[Option<DeviceIdentity>; 14], platform: IdentityPlatform) -> Option<[Option<DeviceIdentity>; 14]>
{
    let mut resolved = [None; 14];
    for i in 4..14 {
        if selected & (1_i32 << i) != 0 {
            resolved[i] = slot_identity(i, selected, bindings, identities, platform)?;
        }
    }
    Some(resolved)
}

// Accept the complete ordered identity reply before using either values or conflicts.
fn verified_identified(
    result: &serde_json::Value, selected: i32, expected: &[Option<DeviceIdentity>; 14],
    bindings: &[Option<Binding>; 14], platform: IdentityPlatform,
) -> Option<(serde_json::Value, Vec<(usize, DeviceIdentity)>)> {
    if result.as_object()?.len() != 3 || selected & !CONTROLLER_MASK != 0 { return None; }
    let entries = result.get("identities")?.as_array()?;
    let states = result.get("states")?.as_array()?;
    let indices: Vec<_> = (4..14).filter(|i| selected & (1 << i) != 0).collect();
    if indices.is_empty() || entries.len() != indices.len() || states.len() != indices.len() { return None; }
    let mut identities: Vec<(usize, DeviceIdentity)> = Vec::new();
    for ((entry, state), index) in entries.iter().zip(states).zip(indices) {
        let pair = entry.as_array()?;
        let state = state.as_array()?;
        if pair.len() != 2 || state.len() != 2 || pair[0].as_u64()? != index as u64
            || state[0].as_u64()? != index as u64 { return None; }
        let identity = DeviceIdentity::parse(&pair[1], platform)?;
        let prior = slot_identity(index, selected, bindings, expected, platform)?;
        if prior.is_some_and(|old| old != identity) { return None; }
        let slot = bindings[index]?.slot;
        if identities.iter().any(|(i, old)| bindings[*i].is_some_and(|b| b.slot == slot) && *old != identity) {
            return None;
        }
        identities.push((index, identity));
    }
    let mut sample = result.clone();
    sample.as_object_mut()?.remove("identities");
    match read_states(&sample, selected, true)? {
        true if read_conflict(&sample, selected) => (),
        false if read_value(&sample, selected).is_some() => (),
        _ => return None,
    }
    Some((sample, identities))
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
        let render_key = (lang, self.bindings, self.drafts);
        if self.rendered != Some(render_key) {
            let summaries: Vec<SharedString> = self.bindings.iter().enumerate()
                .map(|(i, binding)| binding.map_or_else(SharedString::default, |b| b.summary(i, lang).into()))
                .collect();
            desk.set_applied_bindings(ModelRc::new(VecModel::from(applied_model(&self.bindings))));
            desk.set_binding_summaries(ModelRc::new(VecModel::from(summaries)));
            desk.set_binding_drafts(ModelRc::new(VecModel::from(self.drafts.to_vec())));
            self.rendered = Some(render_key);
        }
        let notice = if self.cleanup_uncertain { Notice::Restart } else { self.notice };
        let words = match notice {
            Notice::Ready => ["Select inputs and bind controllers.", "Select inputs and bind controllers.", "請選擇輸入並綁定控制器。", "請選擇輸入並綁定控制器。", "请选择输入并绑定控制器。"],
            Notice::Bind => ["Bind each selected controller before Teach.", "Bind each selected controller before Teach.", "請先綁定每個已選控制器。", "請先綁定每個已選控制器。", "请先绑定每个已选控制器。"],
            Notice::Busy => ["Reading the selected controller.", "Reading the selected controller.", "正在讀取所選控制器。", "正在讀取所選控制器。", "正在读取所选控制器。"],
            Notice::Connected => ["Selected controls are available.", "Selected controls are available.", "所選控制項可用。", "所選控制項可用。", "所选控制项可用。"],
            Notice::Unavailable => ["Controller input is unavailable. Check the binding before resuming.", "Controller input is unavailable. Check the binding before resuming.", "控制器輸入不可用。繼續前請檢查綁定。", "控制器輸入無法使用。繼續前請檢查綁定。", "控制器输入不可用。继续前请检查绑定。"],
            Notice::Conflict => ["Controller directions conflict. Release the controls, then resume.", "Controller directions conflict. Release the controls, then resume.", "控制器方向輸入衝突。請放開控制後繼續。", "控制器方向輸入衝突。請放開控制後繼續。", "控制器方向输入冲突。请松开控制后继续。"],
            Notice::Expired => ["Controller input expired. Resume only after checking the device.", "Controller input expired. Resume only after checking the device.", "控制器輸入已逾期。請檢查裝置後再繼續。", "控制器輸入已逾期。請檢查裝置後再繼續。", "控制器输入已过期。请检查设备后再继续。"],
            Notice::StopFirst => ["Stop Teach before changing or testing devices.", "Stop Teach before changing or testing devices.", "請先停止教學再變更或測試裝置。", "請先停止教學再變更或測試裝置。", "请先停止教学再更改或测试设备。"],
            Notice::Invalid => ["Invalid device binding.", "Invalid device binding.", "裝置綁定無效。", "裝置綁定無效。", "设备绑定无效。"],
            Notice::Overlap => ["Selected controls overlap. Adjust the selected bindings before Teach.", "Selected controls overlap. Adjust the selected bindings before Teach.", "所選控制項重複。請先調整已選綁定再教學。", "所選控制項重複。請先調整已選綁定再開始教學。", "所选控制项重复。请先调整已选绑定再教学。"],
            Notice::Canvas => ["Test keyboard and pointer input on the Teach canvas.", "Test keyboard and pointer input on the Teach canvas.", "請在教學畫布測試鍵盤及指標輸入。", "請在教學畫布測試鍵盤及指標輸入。", "请在教学画布测试键盘和指针输入。"],
            Notice::Draft => ["Apply or discard the device changes before testing or starting Teach.", "Apply or discard the device changes before testing or starting Teach.", "測試或開始教學前，請先套用或捨棄裝置變更。", "測試或開始教學前，請先套用或捨棄裝置變更。", "测试或开始教学前，请先应用或放弃设备更改。"],
            Notice::Bound => ["Controller binding saved for this session.", "Controller binding saved for this session.", "已在本次工作階段儲存控制器綁定。", "已在本次工作階段儲存控制器綁定。", "已在本次会话保存控制器绑定。"],
            Notice::Rebind => ["Controller identity changed or could not be verified. Bind the selected controls again.", "Controller identity changed or could not be verified. Bind the selected controls again.", "控制器身分已變更或無法核實。請重新綁定所選控制項。", "控制器身分已變更或無法確認。請重新綁定所選控制項。", "控制器身份已更改或无法确认。请重新绑定所选控制项。"],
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
        self.observed_at = None;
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

    fn fail_poll(&mut self, expired: bool) {
        for i in 4..14 {
            if self.active_selected & (1 << i) != 0 { self.rebind[i] = true; }
        }
        self.retire();
        self.blocked = true;
        self.notice = if self.rebind_selected(self.active_selected) { Notice::Rebind }
            else if expired { Notice::Expired } else { Notice::Unavailable };
    }

    fn rebind_selected(&self, selected: i32) -> bool {
        (4..14).any(|i| selected & (1 << i) != 0 && self.rebind[i])
    }

    fn poll_params(&self, selected: i32, bindings: Vec<serde_json::Value>) -> Option<serde_json::Value> {
        let platform = identity_platform()?;
        let expected = resolved_identities(selected, &self.bindings, &self.identities, platform)?;
        let identities: Vec<_> = (4..14).filter(|i| selected & (1 << i) != 0)
            .map(|i| json!([i, expected[i].map(DeviceIdentity::wire)])).collect();
        Some(json!({"selected": selected, "bindings": bindings, "focused": true, "identities": identities}))
    }

    fn test_current(&self, test: TestRequest, selected: i32, page: i32, allowed: bool) -> bool {
        let Some(platform) = identity_platform() else { return false; };
        allowed && selected == test.selected && page == test.page
            && self.bindings[test.index] == Some(test.binding)
            && !self.drafts[test.index] && !self.rebind[test.index]
            && slot_identity(test.index, selected, &self.bindings, &self.identities, platform) == Some(test.expected)
    }

    fn test_params(&self, index: usize, selected: i32, page: i32) -> Option<(serde_json::Value, TestRequest)> {
        let binding = self.bindings.get(index).copied().flatten()?;
        let expected = slot_identity(index, selected, &self.bindings, &self.identities, identity_platform()?)?;
        let mut params = binding.test_value(index);
        params["identities"] = json!([[index, expected.map(DeviceIdentity::wire)]]);
        Some((params, TestRequest { index, selected, page, binding, expected }))
    }

    fn rebind_slot(&mut self, selected: i32, slot: u8) {
        for i in 4..14 {
            if selected & (1 << i) != 0 && self.bindings[i].is_some_and(|b| b.slot == slot) {
                self.rebind[i] = true;
            }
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

    fn apply_binding(&mut self, source: usize, binding: Binding, selected: i32) -> bool {
        if overlaps_selected_binding(binding, source, &self.bindings, selected) {
            return false;
        }
        self.bindings[source] = Some(binding);
        // Only an explicit binding may establish a new product expectation.
        self.identities[source] = None;
        self.rebind[source] = false;
        self.drafts[source] = false;
        true
    }

    /// Handle only explicit device actions. Movement is owned by the shell.
    pub fn handle(&mut self, ui: &DeskWindow, op: &str, value: &str, _confirmed: bool) -> bool {
        if !matches!(op, "device" | "device-bind" | "device-test" | "device-draft" | "device-restore") {
            return false;
        }
        let desk = ui.global::<Desk>();
        if !desk.get_consented() {
            return true;
        }
        // User edits revoke any queued sample before it can reach Teach.
        if op == "device-draft" {
            if let Some(i) = index(value, 13) {
                self.drafts[i] = true;
                self.retire();
                self.blocked = true;
                self.notice = Notice::Draft;
            } else {
                // An unidentifiable edit must not leave a queued sample usable.
                let selected = desk.get_selected_devices();
                for i in 0..14 { if selected & (1_i32 << i) != 0 { self.drafts[i] = true; } }
                self.retire();
                self.blocked = true;
                self.notice = Notice::Invalid;
            }
            self.render(ui);
            return true;
        }
        if desk.get_running() || desk.get_paused() {
            self.notice = Notice::StopFirst;
            self.render(ui);
            return true;
        }
        if op == "device-restore" {
            if let Some(i) = index(value, 13) {
                self.retire();
                self.drafts[i] = false;
                self.blocked = false;
                self.notice = Notice::Ready;
            } else { self.notice = Notice::Invalid; }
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
                    let selected = (desk.get_selected_devices() & DEVICE_MASK) ^ (1 << i);
                    desk.set_selected_devices(selected);
                    self.notice = if selected_bindings_overlap(&self.bindings, selected) {
                        Notice::Overlap
                    } else { Notice::Ready };
                    self.blocked = false;
                } else {
                    self.notice = Notice::Invalid;
                }
            }
            "device-bind" => {
                let source = value.split(',').next().and_then(|v| index(v, 13)).filter(|i| *i >= 4);
                if let Some(i) = source { self.drafts[i] = true; }
                match Binding::parse(value) {
                    Some((i, binding)) if desk.get_selected_devices() & (1_i32 << i) != 0 => {
                        if self.apply_binding(i, binding, desk.get_selected_devices() & DEVICE_MASK) {
                            self.notice = Notice::Bound;
                            self.blocked = false;
                        } else {
                            // Keep the previous binding and the uncommitted draft.
                            self.retire();
                            self.blocked = true;
                            self.notice = Notice::Overlap;
                        }
                    }
                    _ => { self.notice = Notice::Invalid; }
                }
            }
            "device-test" => {
                match index(value, 13) {
                    Some(i) if self.drafts[i] => self.notice = Notice::Draft,
                    Some(i) if self.rebind_selected(1 << i) => self.notice = Notice::Rebind,
                    Some(i) if desk.get_selected_devices() & (1_i32 << i) == 0 => self.notice = Notice::Invalid,
                    Some(i) if i < 4 => self.notice = Notice::Canvas,
                    Some(i) => {
                        if self.bindings[i].is_none() {
                            self.notice = Notice::Bind;
                        } else {
                            let selected = desk.get_selected_devices() & DEVICE_MASK;
                            self.notice = match self.test_params(i, selected, desk.get_page()) {
                                Some((params, test)) => if self.submit("devices_test", params, Request::Test(test)) {
                                    Notice::Busy
                                } else { Notice::Unavailable },
                                None => Notice::Rebind,
                            };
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
        self.active_selected = if active { desk.get_selected_devices() & DEVICE_MASK } else { 0 };
        // Reject overlap before consuming a queued reply or submitting another poll.
        if active && selected_bindings_overlap(&self.bindings, desk.get_selected_devices() & DEVICE_MASK) {
            self.retire();
            self.blocked = true;
            self.notice = Notice::Overlap;
            self.render(ui);
            return;
        }
        if active && (self.deferred.as_ref().is_some_and(|d| matches!(d.kind, Request::Test(_)))
            || self.pending.as_ref().is_some_and(|p| matches!(p.kind, Request::Test(_))))
        {
            self.fail_poll(false);
            self.render(ui);
        }
        if let Some(reply) = self.worker.poll() {
            let Some(pending) = self.pending.take() else {
                if active { self.fail_poll(false); self.render(ui); }
                return;
            };
            if pending.id != reply.id {
                self.fail_poll(false);
                self.render(ui);
                return;
            }
            {
                let now = Instant::now();
                let timely = fresh_at(pending.started, now);
                // A late or unverified reply cannot establish a replacement binding.
                let result = match pending.kind {
                    Request::Poll(selected) => {
                        if !active || !timely || selected != (desk.get_selected_devices() & DEVICE_MASK) {
                            self.fail_poll(!timely);
                            self.render(ui);
                            return;
                        }
                        let verified = identity_platform().and_then(|platform| {
                            reply.result.as_ref().ok().and_then(|v|
                                verified_identified(v, selected & CONTROLLER_MASK, &self.identities, &self.bindings, platform))
                        });
                        match verified {
                            Some((sample, identities)) => {
                                for (index, identity) in identities { self.identities[index] = Some(identity); }
                                Some(sample)
                            }
                            None => {
                                self.fail_poll(false);
                                self.render(ui);
                                return;
                            }
                        }
                    }
                    Request::Test(test) => {
                        let allowed = desk.get_consented() && !desk.get_running() && !desk.get_paused();
                        if !timely || !self.test_current(test, desk.get_selected_devices() & DEVICE_MASK, desk.get_page(), allowed) {
                            self.notice = if !timely { Notice::Expired } else { Notice::Invalid };
                            self.retire();
                            self.render(ui);
                            return;
                        }
                        let mut expected = [None; 14];
                        expected[test.index] = test.expected;
                        let verified = identity_platform().and_then(|platform| {
                            reply.result.as_ref().ok().and_then(|v|
                                verified_identified(v, 1_i32 << test.index, &expected, &self.bindings, platform))
                        });
                        match verified {
                            Some((sample, identities)) => {
                                for (index, identity) in identities { self.identities[index] = Some(identity); }
                                Some(sample)
                            }
                            None => {
                                if test.expected.is_some() {
                                    self.rebind_slot(test.selected, test.binding.slot);
                                    self.notice = Notice::Rebind;
                                } else { self.notice = Notice::Unavailable; }
                                self.retire();
                                self.render(ui);
                                return;
                            }
                        }
                    }
                    Request::Warm => reply.result.as_ref().ok().cloned(),
                };
                let value = result.as_ref().and_then(|result| match pending.kind {
                    Request::Poll(selected) => read_value(result, selected & CONTROLLER_MASK),
                    Request::Test(test) => read_value(result, 1_i32 << test.index),
                    Request::Warm => None,
                });
                match pending.kind {
                    Request::Warm => {
                        let ready = pending.started.elapsed() <= START_LIMIT
                            && reply.result.as_ref().ok().and_then(|v| v.get("version"))
                                .and_then(|v| v.as_str()) == Some("1.1.1");
                        let deferred = self.deferred.take();
                        let allowed = deferred.as_ref().is_some_and(|d| match d.kind {
                            Request::Poll(selected) => active && selected == (desk.get_selected_devices() & DEVICE_MASK),
                            Request::Test(test) => self.test_current(test, desk.get_selected_devices() & DEVICE_MASK,
                                desk.get_page(), desk.get_consented() && !desk.get_running() && !desk.get_paused()),
                            Request::Warm => false,
                        });
                        if ready && allowed {
                            if let Some(job) = deferred {
                                if !self.send(job.op, job.params, job.kind) {
                                    if active { self.fail_poll(false); }
                                    else { self.notice = Notice::Unavailable; }
                                    self.render(ui);
                                }
                            }
                        } else {
                            if active { self.fail_poll(false); }
                            else { self.notice = Notice::Unavailable; self.retire(); }
                            self.render(ui);
                        }
                    }
                    Request::Test(test) => {
                        self.notice = if result.as_ref().is_some_and(|v| read_conflict(v, 1_i32 << test.index)) {
                            Notice::Conflict
                        } else { value.map(Notice::Tested).unwrap_or(Notice::Unavailable) };
                        self.retire();
                    }
                    Request::Poll(selected) if active && timely && value.is_some()
                        && selected == (desk.get_selected_devices() & DEVICE_MASK) => {
                        self.input = value.map(|v| (v, pending.started));
                        self.observed_at = Some(pending.started);
                        self.notice = Notice::Connected;
                    }
                    Request::Poll(selected) if active && timely
                        && selected == (desk.get_selected_devices() & DEVICE_MASK)
                        && result.as_ref().is_some_and(|v| read_conflict(v, selected & CONTROLLER_MASK)) => {
                        // A verified direction conflict preserves the product binding.
                        self.retire();
                        self.blocked = true;
                        self.notice = Notice::Conflict;
                    }
                    Request::Poll(_) => self.fail_poll(!timely),
                }
                self.render(ui);
            }
        }
        if self.pending.as_ref().is_some_and(|p| p.started.elapsed() >
            if matches!(p.kind, Request::Warm) { START_LIMIT } else { INPUT_AGE }) {
            if active {
                self.fail_poll(true);
            } else {
                self.retire();
                self.notice = Notice::Expired;
            }
            self.render(ui);
        }
        if active && self.observed_at.is_some_and(|at| !fresh_at(at, Instant::now())) {
            self.fail_poll(true);
            self.render(ui);
        }
        if active && !self.blocked && !self.bindings_ready(desk.get_selected_devices()) {
            self.blocked = true;
            self.notice = if self.rebind_selected(desk.get_selected_devices()) { Notice::Rebind }
            else if (0..14).any(|i| self.drafts[i] && desk.get_selected_devices() & (1_i32 << i) != 0) {
                Notice::Draft
            } else { Notice::Bind };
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
                    let submitted = self.poll_params(selected, bindings)
                        .is_some_and(|params| self.submit("devices_poll", params, Request::Poll(selected)));
                    if submitted {
                        self.last_poll = Some(Instant::now());
                    } else {
                        self.fail_poll(false);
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
            && !selected_bindings_overlap(&self.bindings, selected)
            && !self.rebind_selected(selected)
            && (selected & CONTROLLER_MASK == 0 || identity_platform().and_then(|platform|
                resolved_identities(selected, &self.bindings, &self.identities, platform)).is_some())
            && (0..14).all(|i| selected & (1_i32 << i) == 0 || !self.drafts[i])
            && (4..14).all(|i| selected & (1_i32 << i) == 0 || self.bindings[i].is_some())
    }

    /// Only a live regular poll (or its warm-up) may leave controls unlocked.
    pub fn blocks_controls(&self) -> bool {
        if self.retiring.is_some() { return true; }
        if !self.busy() { return false; }
        let regular = self.pending.as_ref().is_some_and(|p| match p.kind {
            Request::Poll(_) => true,
            Request::Warm => self.deferred.as_ref().is_some_and(|d| matches!(d.kind, Request::Poll(_))),
            Request::Test(_) => false,
        });
        !(self.active && !self.blocked && !self.cleanup_uncertain && regular)
    }

    /// Keep polling and cleanup scheduled even when they do not lock controls.
    pub fn needs_timer(&self) -> bool {
        self.busy() || (self.active && !self.blocked && !self.cleanup_uncertain && self.last_poll.is_some())
    }

    fn polling_failed_at(&self, selected: i32, now: Instant) -> bool {
        selected & CONTROLLER_MASK != 0 && (self.blocked || self.cleanup_uncertain
            || self.observed_at.is_some_and(|at| !fresh_at(at, now))
            || self.pending.as_ref().is_some_and(|p| {
                let limit = match p.kind {
                    Request::Poll(_) => INPUT_AGE,
                    Request::Warm if self.deferred.as_ref().is_some_and(|d| matches!(d.kind, Request::Poll(_))) => START_LIMIT,
                    _ => return false,
                };
                now.checked_duration_since(p.started).map_or(true, |age| age > limit)
            }))
    }

    /// Distinguish a failed live poll from an explicit device test.
    pub fn input_conflict(&self) -> bool {
        self.blocked && matches!(self.notice, Notice::Conflict)
    }

    /// A selected controller must not silently continue after failure or expiry.
    pub fn polling_failed(&self, selected: i32) -> bool {
        self.polling_failed_at(selected, Instant::now())
    }

    fn take_observation_at(&mut self, now: Instant) -> Option<(f64, Instant)> {
        if self.observed_at.is_some_and(|at| !fresh_at(at, now)) {
            self.fail_poll(true);
            return None;
        }
        let (value, at) = self.input.take()?;
        if self.observed_at != Some(at) || !fresh_at(at, now) || !value.is_finite()
            || !(-1.0..=1.0).contains(&value)
        {
            self.fail_poll(!fresh_at(at, now));
            return None;
        }
        Some((value, at))
    }

    /// Consume a verified sample once, preserving the original request time.
    pub fn take_observation(&mut self) -> Option<(f64, Instant)> {
        self.take_observation_at(Instant::now())
    }

    /// Compatibility for callers that do not need the observation timestamp.
    pub fn take_input(&mut self) -> Option<f64> {
        self.take_observation().map(|(value, _)| value)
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
    // OpenAI-Codex_DeviceImport: Import the calibration and applied-model test targets.
    use super::{
        applied_model, read_conflict, read_value, Binding, Calibration, Control, Deferred, Devices, Pending, Request, TestRequest,
        INPUT_AGE, START_LIMIT,
    };
    use serde_json::json;
    use std::time::Instant;

    fn test_request() -> TestRequest {
        TestRequest { index: 4, selected: 1 << 4, page: 2,
            binding: Binding::parse("4,0,0").unwrap().1, expected: None }
    }

    #[test]
    fn controller_results_require_every_selected_source_and_preserve_zero() {
        let selected = (1 << 4) | (1 << 13);
        let good = json!({"value": 0.0, "states": [[4, "connected"], [13, "connected"]]});
        assert_eq!(read_value(&good, selected), Some(0.0));
        assert_eq!(read_value(&good, 1 << 4), None);
        for bad in [
            json!({"value": null, "states": [[4, "connected"], [13, "unavailable"]]}),
            json!({"value": false, "states": [[4, "connected"], [13, "connected"]]}),
            json!({"value": 0.0, "states": [[4, "connected"], [4, "connected"]]}),
            json!({"value": 0.0, "states": [[4, "connected"]]}),
            json!({"value": 1.1, "states": [[4, "connected"], [13, "connected"]]}),
            json!({"value": 0.0, "states": [[4, "connected"], [13, "connected"]], "extra": true}),
        ] {
            assert_eq!(read_value(&bad, selected), None);
        }
        assert_eq!(read_value(&good, selected | 1), None);
    }

    #[test]
    fn conflicting_results_never_become_neutral_or_partial_samples() {
        let selected = (1 << 4) | (1 << 5);
        let conflict = json!({"value": null, "states": [[4, "direction_conflict"], [5, "connected"]]});
        assert!(read_conflict(&conflict, selected));
        assert_eq!(read_value(&conflict, selected), None);
        for invalid in [
            json!({"value": 0.0, "states": [[4, "direction_conflict"], [5, "connected"]]}),
            json!({"value": null, "states": [[4, "direction_conflict"]]}),
            json!({"value": null, "states": [[4, "direction_conflict"], [4, "connected"]]}),
            json!({"value": null, "states": [[4, "direction_conflict"], [5, "unavailable"]]}),
            json!({"value": null, "states": [[4, "direction_conflict"], [5, "connected"]], "extra": 1}),
            json!({"value": null, "states": [[4, "connected"], [5, "connected"]]}),
        ] {
            assert!(!read_conflict(&invalid, selected));
            assert_eq!(read_value(&invalid, selected), None);
        }
    }

    #[test]
    fn first_failure_expiry_and_cleanup_never_hide_as_no_sample() {
        let now = Instant::now();
        let mut devices = Devices::default();
        let selected = (1 << 4) | 1;
        devices.active = true;
        devices.pending = Some(Pending { id: 1, started: now, kind: Request::Poll(selected) });
        assert!(!devices.polling_failed_at(selected, now));
        assert!(devices.polling_failed_at(selected, now + INPUT_AGE + std::time::Duration::from_millis(1)));
        devices.fail_poll(false);
        assert!(devices.polling_failed_at(selected, now));
        assert!(!devices.polling_failed_at(1, now));
        devices.blocked = false;
        devices.cleanup_uncertain = true;
        assert!(devices.polling_failed_at(selected, now));
        assert!(!devices.polling_failed_at(0, now));
        devices.cleanup_uncertain = false;
        devices.observed_at = Some(now);
        assert!(!devices.polling_failed_at(selected, now + INPUT_AGE));
        assert!(devices.polling_failed_at(selected, now + INPUT_AGE + std::time::Duration::from_millis(1)));
        assert!(devices.take_observation_at(now + INPUT_AGE + std::time::Duration::from_millis(1)).is_none());
        assert!(devices.polling_failed_at(selected, now));
    }

    #[test]
    fn observation_is_single_use_and_retains_request_time() {
        let started = Instant::now();
        let mut devices = Devices::default();
        devices.observed_at = Some(started);
        devices.input = Some((0.0, started));
        assert_eq!(devices.take_observation_at(started), Some((0.0, started)));
        assert_eq!(devices.take_observation_at(started), None);
        assert!(!devices.polling_failed_at(1 << 4, started));
        devices.input = Some((0.5, started));
        assert_eq!(devices.take_observation_at(started).map(|(v, _)| v), Some(0.5));
        devices.input = Some((0.0, started));
        devices.observed_at = None;
        assert_eq!(devices.take_observation_at(started), None);
        assert!(devices.polling_failed_at(1 << 4, started));
    }

    #[test]
    fn value_only_input_cannot_bypass_observation_verification() {
        let mut devices = Devices::default();
        devices.input = Some((0.5, Instant::now()));
        assert_eq!(devices.take_input(), None);
        assert!(devices.polling_failed(1 << 4));
        assert!(devices.input.is_none());
    }

    #[test]
    fn only_live_polling_and_its_warmup_leave_controls_unlocked() {
        let now = Instant::now();
        let mut devices = Devices::default();
        devices.active = true;
        devices.pending = Some(Pending { id: 1, started: now, kind: Request::Warm });
        devices.deferred = Some(Deferred { op: "devices_poll", params: json!({}), kind: Request::Poll(1 << 4) });
        assert!(devices.busy() && devices.needs_timer());
        assert!(!devices.blocks_controls());
        assert!(!devices.polling_failed_at(1 << 4, now + START_LIMIT));
        assert!(devices.polling_failed_at(1 << 4, now + START_LIMIT + std::time::Duration::from_millis(1)));
        devices.deferred = Some(Deferred { op: "devices_test", params: json!({}), kind: Request::Test(test_request()) });
        assert!(devices.blocks_controls());
        devices.pending = Some(Pending { id: 2, started: now, kind: Request::Test(test_request()) });
        assert!(devices.blocks_controls());
        devices.pending = Some(Pending { id: 3, started: now, kind: Request::Poll(1 << 4) });
        assert!(!devices.blocks_controls());
        devices.active = false;
        assert!(devices.blocks_controls());
        devices.active = true;
        devices.blocked = true;
        assert!(devices.blocks_controls());
        devices.pending = None;
        assert!(!devices.busy() && !devices.needs_timer());
    }

    #[test]
    fn accepts_only_explicit_canonical_controls() {
        for (text, control) in [
            ("4,0,0", Control::Axis(0, None)),
            ("13,15,5", Control::Axis(5, None)),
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
    fn calibration_is_canonical_and_axis_only() {
        let (i, binding) = Binding::parse("6,15,5,0,32767,65535,8,1,1,1").unwrap();
        assert_eq!(binding.poll_value(i), serde_json::json!([6, 15, 5, 0, 32767, 65535, 8, 1, 1, 1]));
        assert_eq!(binding.test_value(i), serde_json::json!({
            "index": 6, "slot": 15, "axis": 5, "focused": true,
            "calibration": [0, 32767, 65535, 8, 1, 1, 1]
        }));
        for value in [
            "6,15,5,0,32767,65535,8,0,0,1", "6,15,5,0,0,65535,8,0,0,0",
            "6,15,5,0,32767,65536,8,1,0,0", "6,15,5,0,32767,65535,100,1,0,0",
            "6,15,5,0,32767,65535,08,1,0,0", "6,15,5,0,32767,65535,8,true,0,0",
            "6,15,5,0,32767,65535,8,1,-1,0", "6,15,5,0,32767,65535,8,1, 0,0",
            "6,15,pov,0,32767,65535,8,1,0,0", "6,15,buttons,0,1,0,32767,65535,8,1,0,0",
        ] {
            assert!(Binding::parse(value).is_none(), "{value}");
        }
        for i in 0..14 {
            assert_eq!(Calibration::defaults(i).unipolar, u8::from(matches!(i, 6 | 7 | 8 | 11)));
        }
    }

    #[test]
    fn unipolar_uses_endpoints_and_models_preserve_every_applied_field() {
        let (_, pedal) = Binding::parse("6,15,5,100,100,103,8,1,1,1").unwrap();
        assert_eq!(pedal.applied_values(6), [15, 0, 5, -1, -1, 100, 101, 103, 8, 1, 1, 1]);
        assert_eq!(pedal.poll_value(6), json!([6, 15, 5, 100, 101, 103, 8, 1, 1, 1]));
        assert!(Binding::parse("6,0,0,65534,0,65535,8,1,0,0").is_none());
        assert!(Binding::parse("4,0,0,100,100,103,8,0,0,0").is_none());
        let (_, pov) = Binding::parse("6,0,pov").unwrap();
        let (_, buttons) = Binding::parse("4,2,buttons,0,31").unwrap();
        assert_eq!(pov.applied_values(6), [0, 1, -1, -1, -1, 0, 32767, 65535, 8, 1, 0, 0]);
        assert_eq!(buttons.applied_values(4), [2, 2, -1, 0, 31, 0, 32767, 65535, 8, 0, 0, 0]);
        let mut bindings = [None; 14];
        bindings[4] = Some(buttons);
        bindings[6] = Some(pedal);
        let values = applied_model(&bindings);
        assert_eq!(values.len(), 14 * 12);
        for source in 0..14 {
            let expected = bindings[source].map_or([-1; 12], |b| b.applied_values(source));
            assert_eq!(&values[source * 12..(source + 1) * 12], &expected);
        }
        assert!(!pedal.summary(6, 0).contains("center"));
        assert!(pedal.summary(6, 0).contains("Negative direction"));
        assert!(buttons.summary(4, 0).contains("Right button 32"));
        assert!(buttons.summary(4, 0).contains("Slot 3"));
    }

    #[test]
    fn physical_overlap_ignores_calibration_and_button_direction() {
        let (_, axis) = Binding::parse("4,2,0").unwrap();
        let (_, calibrated) = Binding::parse("6,2,0,0,32767,65535,8,1,1,0").unwrap();
        let (_, other_axis) = Binding::parse("6,2,1").unwrap();
        let (_, other_slot) = Binding::parse("6,3,0").unwrap();
        let (_, pov) = Binding::parse("5,2,pov").unwrap();
        let (_, other_pov) = Binding::parse("6,2,pov").unwrap();
        let (_, buttons) = Binding::parse("4,2,buttons,1,8").unwrap();
        let (_, reversed) = Binding::parse("6,2,buttons,8,1").unwrap();
        let (_, other_buttons) = Binding::parse("6,2,buttons,2,9").unwrap();
        let (_, shared_same) = Binding::parse("6,2,buttons,1,9").unwrap();
        let (_, shared_opposite) = Binding::parse("6,2,buttons,9,1").unwrap();
        assert!(axis.overlaps(calibrated));
        assert!(pov.overlaps(other_pov));
        assert!(buttons.overlaps(reversed));
        assert!(!axis.overlaps(other_axis));
        assert!(!axis.overlaps(other_slot));
        assert!(!axis.overlaps(pov));
        assert!(!pov.overlaps(buttons));
        assert!(!buttons.overlaps(other_buttons));
        assert!(buttons.overlaps(shared_same));
        assert!(buttons.overlaps(shared_opposite));
        let (_, other_slot_buttons) = Binding::parse("6,3,buttons,1,9").unwrap();
        assert!(!buttons.overlaps(other_slot_buttons));
    }

    #[test]
    fn overlap_blocks_only_simultaneously_selected_bindings_and_preserves_drafts() {
        let mut devices = Devices::default();
        let (_, axis) = Binding::parse("4,2,0").unwrap();
        let (_, distinct) = Binding::parse("6,2,1").unwrap();
        let (_, duplicate) = Binding::parse("6,2,0,0,32767,65535,8,1,1,0").unwrap();
        devices.bindings[4] = Some(axis);
        devices.bindings[6] = Some(distinct);
        devices.drafts[6] = true;
        let selected = (1 << 4) | (1 << 6);
        assert!(!devices.apply_binding(6, duplicate, selected));
        assert_eq!(devices.bindings[6], Some(distinct));
        assert!(devices.drafts[6]);
        devices.drafts[6] = false;
        assert!(devices.bindings_ready(selected));
        // A previously saved mapping must be checked again when reselected.
        devices.bindings[6] = Some(duplicate);
        assert!(devices.bindings_ready(1 << 4));
        assert!(!devices.bindings_ready(selected));
        assert!(devices.apply_binding(6, distinct, selected));
        assert!(devices.bindings_ready(selected));
    }

    #[test]
    fn shared_buttons_block_only_selected_same_slot_bindings() {
        let mut devices = Devices::default();
        let (_, first) = Binding::parse("4,2,buttons,1,8").unwrap();
        let (_, same) = Binding::parse("6,2,buttons,1,9").unwrap();
        let (_, opposite) = Binding::parse("6,2,buttons,9,1").unwrap();
        let (_, distinct) = Binding::parse("6,2,buttons,2,9").unwrap();
        let (_, other_slot) = Binding::parse("6,3,buttons,1,9").unwrap();
        let selected = (1 << 4) | (1 << 6);
        devices.bindings[4] = Some(first);
        devices.bindings[6] = Some(distinct);
        devices.drafts[6] = true;
        for conflict in [same, opposite] {
            assert!(!devices.apply_binding(6, conflict, selected));
            assert_eq!(devices.bindings[6], Some(distinct));
            assert!(devices.drafts[6]);
            devices.bindings[6] = Some(conflict);
            devices.drafts[6] = false;
            assert!(devices.bindings_ready(1 << 4));
            assert!(!devices.bindings_ready(selected));
            devices.bindings[6] = Some(distinct);
            devices.drafts[6] = true;
        }
        assert!(devices.apply_binding(6, other_slot, selected));
        devices.drafts[6] = false;
        assert!(devices.bindings_ready(selected));
        assert!(devices.apply_binding(6, distinct, selected));
        assert!(devices.bindings_ready(selected));
    }

    #[test]
    fn drafts_block_only_their_selected_source_and_preserve_applied_bindings() {
        let mut devices = Devices::default();
        let (_, binding) = Binding::parse("4,2,0,0,32767,65535,8,0,0,0").unwrap();
        devices.bindings[4] = Some(binding);
        devices.drafts[4] = true;
        assert!(!devices.bindings_ready(1 << 4));
        assert!(devices.bindings_ready(1));
        assert_eq!(devices.bindings[4], Some(binding));
        devices.drafts[4] = false;
        assert!(devices.bindings_ready(1 << 4));
        assert_eq!(devices.bindings[4], Some(binding));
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

    // OpenAI-Codex_InputMatrixAP: Synthetic source and binding contract coverage.
    #[test]
    fn source_labels_keep_the_five_language_identity_matrix() {
        let expected = [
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
        assert_eq!(super::LABELS, expected);
        assert_eq!(super::DEVICE_MASK, (1 << 14) - 1);
        assert_eq!(super::CONTROLLER_MASK, super::DEVICE_MASK & !0x0f);
        let devices = Devices::default();
        for source in 0..4 {
            assert!(devices.bindings_ready(1 << source));
            assert!(Binding::parse(&format!("{source},0,0")).is_none());
        }
        assert_eq!(1_i32 << 1, 2); // Mouse and touchpad share the pointer source.
    }

    #[test]
    fn every_controller_keeps_its_index_calibration_and_complete_poll_set() {
        let mut devices = Devices::default();
        let mut states = Vec::new();
        for source in 4..14 {
            let slot = source - 4;
            let axis = source % 6;
            let unipolar = u8::from(matches!(source, 6 | 7 | 8 | 11));
            let inverted = u8::from(source % 2 == 1);
            let zero = u8::from(unipolar == 1 && source % 2 == 0);
            let text = format!("{source},{slot},{axis},100,500,900,8,{unipolar},{inverted},{zero}");
            let (actual_source, binding) = Binding::parse(&text).unwrap();
            assert_eq!(actual_source, source);
            let Control::Axis(actual_axis, Some(c)) = binding.control else { panic!("Expected calibrated axis") };
            assert_eq!(usize::from(actual_axis), axis);
            assert_eq!(c.values(), [100, 500, 900, 8, u32::from(unipolar), u32::from(inverted), u32::from(zero)]);
            assert_eq!(binding.poll_value(source), json!([source, slot, axis, 100, 500, 900, 8, unipolar, inverted, zero]));
            assert_eq!(binding.test_value(source), json!({"index": source, "slot": slot, "axis": axis,
                "focused": true, "calibration": [100, 500, 900, 8, unipolar, inverted, zero]}));
            let values = binding.applied_values(source);
            assert_eq!(&values[0..5], &[slot as i32, 0, axis as i32, -1, -1]);
            assert_eq!(&values[5..], &[100, 500, 900, 8, i32::from(unipolar), i32::from(inverted), i32::from(zero)]);
            let summary = binding.summary(source, 0);
            assert!(summary.contains(&format!("Slot {}", slot + 1)));
            assert!(summary.contains(if unipolar == 1 { "Unipolar" } else { "Bipolar" }));
            assert!(summary.contains(if inverted == 1 && unipolar == 1 { "Negative direction" }
                else if inverted == 1 { "Inverted" } else { "Normal" }));
            assert!(summary.contains(if zero == 1 { "Zero at max" }
                else if unipolar == 1 { "Zero at min" } else { "Center zero" }));
            devices.bindings[source] = Some(binding);
            states.push(json!([source, "connected"]));
        }
        let selected = super::DEVICE_MASK;
        let controllers = selected & super::CONTROLLER_MASK;
        assert!(devices.bindings_ready(selected));
        let model = applied_model(&devices.bindings);
        for source in 0..4 { assert_eq!(&model[source * 12..(source + 1) * 12], &[-1; 12]); }
        for source in 4..14 {
            let binding = devices.bindings[source].take();
            assert!(!devices.bindings_ready(selected));
            assert!(devices.bindings_ready(selected & !(1 << source)));
            devices.bindings[source] = binding;
        }
        for value in [-1.0, -0.25, 0.0, 0.25, 1.0] {
            let reply = json!({"value": value, "states": states});
            assert_eq!(read_value(&reply, controllers), Some(value));
            assert_eq!(read_value(&reply, selected), None);
        }
        for source in 4..14 {
            let mut missing = states.clone();
            missing.remove(source - 4);
            assert_eq!(read_value(&json!({"value": 0.0, "states": missing}), controllers), None);
            for state in ["unfocused", "unavailable", "direction_conflict"] {
                let mut invalid = states.clone();
                invalid[source - 4] = json!([source, state]);
                assert_eq!(read_value(&json!({"value": 0.0, "states": invalid}), controllers), None);
            }
        }
        assert_eq!(read_value(&json!({"value": 0.0, "states": states, "focused": false}), controllers), None);
        assert_eq!(read_value(&json!({"value": null, "states": states}), controllers), None);
    }

    // OpenAI-Codex_ControllerIdentityBA: Both platforms use the same complete-reply gate.
    #[test]
    fn identified_replies_require_matching_platform_slot_and_all_sources() {
        use super::{resolved_identities, slot_identity, verified_identified, DeviceIdentity, IdentityPlatform};
        let windows = [1, 2, 2, 0, 0, 65535, 0, 65535, -1, -1, -1, -1, -1, -1, -1, -1];
        for (platform, identity, changed) in [
            (IdentityPlatform::Windows, DeviceIdentity::Windows(windows),
                DeviceIdentity::Windows({ let mut v = windows; v[1] = 3; v })),
            (IdentityPlatform::Linux, DeviceIdentity::Linux([1, 2, 3, 4]), DeviceIdentity::Linux([1, 2, 3, 5])),
        ] {
            let mut bindings = [None; 14];
            bindings[4] = Some(Binding::parse("4,2,0").unwrap().1);
            bindings[5] = Some(Binding::parse("5,2,1").unwrap().1);
            let selected = (1 << 4) | (1 << 5);
            let mut prior = [None; 14];
            prior[4] = Some(identity);
            assert_eq!(slot_identity(5, selected, &bindings, &prior, platform), Some(Some(identity)));
            let resolved = resolved_identities(selected, &bindings, &prior, platform).unwrap();
            assert_eq!(resolved[4], resolved[5]);
            let good = json!({"value": 0.25, "states": [[4, "connected"], [5, "connected"]],
                "identities": [[4, identity.wire()], [5, identity.wire()]]});
            assert!(verified_identified(&good, selected, &resolved, &bindings, platform).is_some());
            for bad in [
                json!({"value": 0.25, "states": [[4, "connected"], [5, "connected"]]}),
                json!({"value": 0.25, "states": [[4, "connected"], [5, "connected"]],
                    "identities": [[5, identity.wire()], [4, identity.wire()]]}),
                json!({"value": 0.25, "states": [[5, "connected"], [4, "connected"]],
                    "identities": [[4, identity.wire()], [5, identity.wire()]]}),
                json!({"value": 0.25, "states": [[4, "connected"], [5, "connected"]],
                    "identities": [[4, identity.wire()], [5, changed.wire()]]}),
                json!({"value": 0.25, "states": [[4, "connected"], [5, "unavailable"]],
                    "identities": [[4, identity.wire()], [5, identity.wire()]]}),
                json!({"value": 0.25, "states": [[4, "connected"], [5, "connected"]],
                    "identities": [[4, identity.wire()], [5, [true]]]}),
            ] {
                assert!(verified_identified(&bad, selected, &resolved, &bindings, platform).is_none());
            }
            let conflict = json!({"value": null, "states": [[4, "direction_conflict"], [5, "connected"]],
                "identities": [[4, identity.wire()], [5, identity.wire()]]});
            let (sample, _) = verified_identified(&conflict, selected, &resolved, &bindings, platform).unwrap();
            assert!(read_conflict(&sample, selected));
            assert_eq!(read_value(&sample, selected), None);
            prior[5] = Some(changed);
            assert_eq!(slot_identity(4, selected, &bindings, &prior, platform), None);
            assert!(resolved_identities(selected, &bindings, &prior, platform).is_none());
        }
    }

    #[test]
    fn identity_shapes_are_strict_and_platform_specific() {
        use super::{DeviceIdentity, IdentityPlatform};
        let win = json!([1, 2, 2, 0, 0, 65535, 0, 65535, -1, -1, -1, -1, -1, -1, -1, -1]);
        assert!(DeviceIdentity::parse(&win, IdentityPlatform::Windows).is_some());
        assert!(DeviceIdentity::parse(&win, IdentityPlatform::Linux).is_none());
        for bad in [json!([0, 1, 2, 3]), json!([1, 2, 3]), json!([1, 2, 3, 0]),
            json!([1, 2, 3, -1]), json!([1, 2, 3, true]), json!([1, 2, 3, 4.0]),
            json!([1, 2, 3, 9223372036854775808_u64])] {
            assert!(DeviceIdentity::parse(&bad, IdentityPlatform::Linux).is_none());
        }
        assert!(DeviceIdentity::parse(&json!([1, 2, 3, i64::MAX]), IdentityPlatform::Linux).is_some());
    }

    #[test]
    fn explicit_test_binds_the_current_slot_but_never_supplies_teach_input() {
        use super::{identity_platform, DeviceIdentity, IdentityPlatform};
        let platform = identity_platform().unwrap();
        let identity = match platform {
            IdentityPlatform::Windows => DeviceIdentity::Windows(
                [1, 2, 2, 0, 0, 65535, 0, 65535, -1, -1, -1, -1, -1, -1, -1, -1]),
            IdentityPlatform::Linux => DeviceIdentity::Linux([1, 2, 3, 4]),
        };
        let mut devices = Devices::default();
        devices.bindings[4] = Some(Binding::parse("4,2,0").unwrap().1);
        devices.bindings[5] = Some(Binding::parse("5,2,1").unwrap().1);
        devices.identities[5] = Some(identity);
        let selected = (1 << 4) | (1 << 5);
        let (params, test) = devices.test_params(4, selected, 2).unwrap();
        assert_eq!(params["identities"], json!([[4, identity.wire()]]));
        assert!(devices.test_current(test, selected, 2, true));
        assert!(!devices.test_current(test, 1 << 4, 2, true));
        assert!(!devices.test_current(test, selected, 3, true));
        assert!(!devices.test_current(test, selected, 2, false));
        devices.drafts[4] = true;
        assert!(!devices.test_current(test, selected, 2, true));
        devices.drafts[4] = false;
        devices.rebind[4] = true;
        assert!(!devices.test_current(test, selected, 2, true));
        devices.rebind[4] = false;
        devices.bindings[4] = Some(Binding::parse("4,3,0").unwrap().1);
        assert!(!devices.test_current(test, selected, 2, true));
        assert!(devices.input.is_none() && devices.observed_at.is_none());
        assert_eq!(devices.identities[5], Some(identity));
        // A single test reply must match its locked slot and cannot create a live observation.
        let mut expected = [None; 14];
        expected[4] = Some(identity);
        let good = json!({"value": 0.0, "states": [[4, "connected"]], "identities": [[4, identity.wire()]]});
        assert!(super::verified_identified(&good, 1 << 4, &expected, &devices.bindings, platform).is_some());
        let missing = json!({"value": 0.0, "states": [[4, "connected"]], "identities": []});
        assert!(super::verified_identified(&missing, 1 << 4, &expected, &devices.bindings, platform).is_none());
        devices.bindings[4] = Some(test.binding);
        devices.rebind_slot(selected, 2);
        assert!(devices.rebind[4] && devices.rebind[5]);
        assert!(!devices.bindings_ready(selected));
        assert!(devices.apply_binding(4, test.binding, selected));
        assert_eq!(devices.identities[4], None);
        assert_eq!(devices.identities[5], Some(identity));
        assert!(devices.rebind[5]);
        assert!(devices.input.is_none() && devices.observed_at.is_none());
    }

    #[test]
    fn only_an_explicit_binding_clears_the_rebind_latch() {
        let mut devices = Devices::default();
        let binding = Binding { slot: 2, control: Control::Axis(0, None) };
        assert!(devices.apply_binding(4, binding, 1 << 4));
        devices.identities[4] = Some(super::DeviceIdentity::Linux([1; 4]));
        devices.rebind[4] = true;
        assert!(!devices.bindings_ready(1 << 4));
        assert!(devices.apply_binding(4, binding, 1 << 4));
        assert!(!devices.rebind[4]);
        assert_eq!(devices.identities[4], None);
        assert!(devices.bindings_ready(1 << 4));
    }

    #[test]
    fn selected_controller_failure_does_not_block_manual_only_selection() {
        let now = Instant::now();
        let mut devices = Devices::default();
        devices.blocked = true;
        for source in 4..14 {
            assert!(devices.polling_failed_at(1 << source, now));
            assert!(!devices.polling_failed_at(0x0f, now));
        }
    }
}
