//! One explicit direction confirmation and its bounded, non-retrying receipt.
//! OpenAI-Codex_DirectionNative
//! OpenAI-Codex_DirectionRevoke
//! OpenAI-Codex_FrameWire
//! OpenAI-Codex_LiveStatus
//! OpenAI-Codex_SourceCode04

use crate::messages::tr;
use crate::worker::{Reply, Worker};
use crate::{Desk, DeskWindow};
use serde_json::{json, Value};
use slint::ComponentHandle;
use std::time::{Duration, Instant};

const CONFIRM_WINDOW: Duration = Duration::from_secs(10);
const RECEIPT_WINDOW: Duration = Duration::from_secs(5);

// This is an identity snapshot supplied by Monitor, never an authorization.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(super) struct DirectionFrame {
    pub(super) generation: u64,
    pub(super) frame: u64,
    pub(super) serial: u64,
    pub(super) width: u32,
    pub(super) height: u32,
    pub(super) name: String,
}

impl DirectionFrame {
    fn valid(&self) -> bool {
        self.generation > 0 && self.frame > 0 && self.serial > 0
            && (1..=8192).contains(&self.width) && (1..=8192).contains(&self.height)
            && u64::from(self.width) * u64::from(self.height) <= 16_000_000
            && !self.name.trim().is_empty() && self.name.len() <= 2048
            && !self.name.chars().any(|c| c.is_control()
                || matches!(c, '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}'))
    }
}

fn direction_name(lang: i32, direction: &str) -> Option<slint::SharedString> {
    Some(match direction {
        "left" => tr(lang, "Left", "Left", "向左", "向左", "向左"),
        "right" => tr(lang, "Right", "Right", "向右", "向右", "向右"),
        "up" => tr(lang, "Up", "Up", "向上", "向上", "向上"),
        "down" => tr(lang, "Down", "Down", "向下", "向下", "向下"),
        _ => return None,
    })
}

struct Armed {
    frame: DirectionFrame,
    direction: String,
    opened: Instant,
}

struct Waiting {
    worker: Worker,
    id: u64,
    started: Instant,
    visible: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Outcome {
    Queued,
    Rejected,
    Unknown,
}

fn classify(id: u64, reply: Reply) -> Outcome {
    if reply.id != id || reply.frame_rgb.is_some() {
        return Outcome::Unknown;
    }
    let Ok(value) = reply.result else { return Outcome::Unknown };
    let Some(fields) = value.as_object() else { return Outcome::Unknown };
    if fields.len() != 1 {
        return Outcome::Unknown;
    }
    match fields.get("status").and_then(Value::as_str) {
        Some("queued") => Outcome::Queued,
        Some("rejected") => Outcome::Rejected,
        Some("unknown") | _ => Outcome::Unknown,
    }
}

pub(super) fn receipt_released(id: u64, reply: Reply) -> bool {
    classify(id, reply) != Outcome::Unknown
}

#[derive(Default)]
pub(super) struct DirectionGate {
    armed: Option<Armed>,
    committed: bool,
    waiting: Option<Waiting>,
}

impl DirectionGate {
    fn arm(&mut self, frame: DirectionFrame, direction: &str, now: Instant) -> bool {
        if self.armed.is_some() || self.committed || self.waiting.is_some()
            || !frame.valid() || direction_name(0, direction).is_none()
        {
            return false;
        }
        self.armed = Some(Armed { frame, direction: direction.into(), opened: now });
        true
    }

    /// The caller has checked that the displayed still is current and authorized.
    pub(super) fn prepare(&mut self, ui: &DeskWindow, frame: DirectionFrame, direction: &str) -> bool {
        let desk = ui.global::<Desk>();
        if desk.get_page() != 1 || !desk.get_authorized() || desk.get_running()
            || desk.get_busy() || desk.get_confirming()
        {
            return false;
        }
        let lang = desk.get_lang();
        let Some(label) = direction_name(lang, direction) else { return false };
        let name = frame.name.clone();
        if !self.arm(frame, direction, Instant::now()) {
            return false;
        }
        desk.set_prompt(tr(lang, "Confirm one direction?", "Confirm one direction?",
            "確認單次方向？", "確認單次方向？", "确认单次方向？"));
        let explanation = tr(lang,
            "Focus will move to the selected window. One direction is requested; the window may not act on it.",
            "Focus will move to the selected window. One direction is requested; the window may not act on it.",
            "焦點將移至所選視窗。只要求一次方向輸入，視窗未必會執行。",
            "焦點將移至所選視窗。只要求一次方向輸入，視窗未必會執行。",
            "焦点将移至所选窗口。只请求一次方向输入，窗口未必会执行。");
        let target = tr(lang, "Window", "Window", "視窗", "視窗", "窗口");
        let requested = tr(lang, "Direction", "Direction", "方向", "方向", "方向");
        desk.set_prompt_detail(format!("{explanation}\n{target}: {name}\n{requested}: {label}").into());
        desk.set_confirm_label(tr(lang, "Confirm", "Confirm", "確認", "確認", "确认"));
        desk.set_confirming(true);
        true
    }

    fn take_params(&mut self, frame: &DirectionFrame, direction: &str, now: Instant) -> Option<Value> {
        // A mismatched or expired confirmation consumes the prompt as well.
        let armed = self.armed.take()?;
        let age = now.checked_duration_since(armed.opened)?;
        if age >= CONFIRM_WINDOW || &armed.frame != frame || armed.direction != direction
            || direction_name(0, direction).is_none()
        {
            return None;
        }
        self.committed = true;
        Some(json!({
            "frame": frame.frame, "width": frame.width, "height": frame.height,
            "direction": direction, "confirmed": true
        }))
    }

    /// Call only after an explicit yes and a fresh Monitor context check.
    pub(super) fn confirm(&mut self, frame: &DirectionFrame, direction: &str) -> Option<Value> {
        self.take_params(frame, direction, Instant::now())
    }

    /// Transfer the already submitted worker. An unexpected transfer is returned.
    pub(super) fn wait(&mut self, worker: Worker, id: u64) -> Result<(), Worker> {
        if self.waiting.is_some() || !self.committed || id == 0 {
            return Err(worker);
        }
        self.committed = false;
        self.waiting = Some(Waiting { worker, id, started: Instant::now(), visible: true });
        Ok(())
    }

    /// Clear pending consent and revoke any uncommitted direction request.
    /// The expected focus handoff must not call cancel. After the press checkpoint,
    /// keep draining so the worker can release the key and return its receipt.
    pub(super) fn cancel(&mut self) {
        self.armed = None;
        self.committed = false;
        if let Some(waiting) = self.waiting.as_mut() {
            waiting.worker.revoke_direction();
            waiting.visible = false;
        }
    }

    pub(super) fn busy(&self) -> bool {
        self.waiting.is_some()
    }

    // A focus handoff can be expected. Hide its result without interrupting paired release.
    pub(super) fn hide_result(&mut self) {
        if let Some(waiting) = self.waiting.as_mut() { waiting.visible = false; }
    }

    // The caller decides whether the original context still permits displaying the result.
    pub(super) fn poll(&mut self) -> Option<(Outcome, bool)> {
        let waiting = self.waiting.as_mut()?;
        let outcome = if waiting.started.elapsed() >= RECEIPT_WINDOW {
            // Reject any late checkpoint before closing the bounded receipt channel.
            waiting.worker.revoke_direction();
            Some(Outcome::Unknown)
        } else {
            waiting.worker.poll().map(|reply| classify(waiting.id, reply))
        };
        let outcome = outcome?;
        let mut waiting = self.waiting.take()?;
        waiting.worker.close();
        Some((outcome, waiting.visible))
    }

    pub(super) fn publish_outcome(ui: &DeskWindow, outcome: Outcome) {
        crate::messages::publish_status(ui, |lang| match outcome {
            Outcome::Queued => tr(lang,
                "Direction request queued. Window action is not confirmed.",
                "Direction request queued. Window action is not confirmed.",
                "方向要求已排隊。尚未確認視窗有執行動作。",
                "方向要求已排入佇列。尚未確認視窗有執行動作。",
                "方向请求已排队。尚未确认窗口执行了动作。"),
            Outcome::Rejected => tr(lang,
                "Direction request rejected. No retry was sent.",
                "Direction request rejected. No retry was sent.",
                "方向要求已拒絕。未有重試。",
                "方向要求已拒絕。未重試。",
                "方向请求已拒绝。未重试。"),
            Outcome::Unknown => tr(lang,
                "Direction outcome is unknown. Check the target before making a new request.",
                "Direction outcome is unknown. Check the target before making a new request.",
                "方向結果不明。提出新要求前請檢查目標。",
                "方向結果不明。提出新要求前請檢查目標。",
                "方向结果不明。提出新请求前请检查目标。"),
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn frame() -> DirectionFrame {
        DirectionFrame {
            generation: 2, frame: 3, serial: 4, width: 320, height: 180,
            name: "Synthetic window".into(),
        }
    }

    #[test]
    fn confirmation_is_exact_and_single_use() {
        let now = Instant::now();
        let mut gate = DirectionGate::default();
        let still = frame();
        assert!(gate.arm(still.clone(), "left", now));
        let params = gate.take_params(&still, "left", now).unwrap();
        assert_eq!(params, json!({
            "frame": 3, "width": 320, "height": 180, "direction": "left", "confirmed": true
        }));
        assert!(gate.take_params(&still, "left", now).is_none());
        assert!(!gate.arm(still.clone(), "right", now));
        gate.cancel();
        assert!(gate.arm(still, "right", now));
    }

    #[test]
    fn changed_expired_or_cancelled_confirmation_cannot_be_replayed() {
        let now = Instant::now();
        let still = frame();
        let mut changed = Vec::new();
        let mut f = still.clone(); f.generation += 1; changed.push(f);
        let mut f = still.clone(); f.frame += 1; changed.push(f);
        let mut f = still.clone(); f.serial += 1; changed.push(f);
        let mut f = still.clone(); f.width += 1; changed.push(f);
        let mut f = still.clone(); f.height += 1; changed.push(f);
        let mut f = still.clone(); f.name = "Other window".into(); changed.push(f);
        for other in changed {
            let mut gate = DirectionGate::default();
            assert!(gate.arm(still.clone(), "left", now));
            assert!(gate.take_params(&other, "left", now).is_none());
            assert!(gate.take_params(&still, "left", now).is_none());
        }
        let mut gate = DirectionGate::default();
        assert!(gate.arm(still.clone(), "left", now));
        assert!(gate.take_params(&still, "right", now).is_none());
        assert!(gate.arm(still.clone(), "left", now));
        assert!(gate.take_params(&still, "left", now + CONFIRM_WINDOW).is_none());
        assert!(gate.arm(still.clone(), "left", now));
        gate.cancel();
        assert!(gate.take_params(&still, "left", now).is_none());
    }

    #[test]
    fn invalid_frames_and_directions_do_not_arm() {
        let now = Instant::now();
        let mut gate = DirectionGate::default();
        assert!(!gate.arm(frame(), "space", now));
        let mut bad = frame(); bad.generation = 0;
        assert!(!gate.arm(bad, "left", now));
        let mut bad = frame(); bad.width = 8193;
        assert!(!gate.arm(bad, "left", now));
        let mut bad = frame(); bad.width = 8192; bad.height = 8192;
        assert!(!gate.arm(bad, "left", now));
        let mut bad = frame(); bad.name = "Window\nOther".into();
        assert!(!gate.arm(bad, "left", now));
    }

    #[test]
    fn focus_handoff_hides_result_without_discarding_the_receipt() {
        let now = Instant::now();
        let still = frame();
        let mut gate = DirectionGate::default();
        assert!(gate.arm(still.clone(), "left", now));
        assert!(gate.take_params(&still, "left", now).is_some());
        assert!(gate.wait(Worker::default(), 7).is_ok());
        gate.hide_result();
        let waiting = gate.waiting.as_ref().unwrap();
        assert_eq!(waiting.id, 7);
        assert!(!waiting.visible);
        assert!(gate.busy());
    }

    #[test]
    fn cancellation_revokes_without_discarding_the_receipt() {
        let now = Instant::now();
        let still = frame();
        let mut gate = DirectionGate::default();
        assert!(gate.arm(still.clone(), "left", now));
        assert!(gate.take_params(&still, "left", now).is_some());
        assert!(gate.wait(Worker::default(), 7).is_ok());
        gate.cancel();
        assert!(gate.busy());
        let waiting = gate.waiting.as_ref().unwrap();
        assert_eq!(waiting.id, 7);
        assert!(!waiting.visible);
        assert!(!gate.arm(still, "right", now));
    }

    #[test]
    fn only_exact_receipts_are_reported() {
        let reply = |id, result| Reply { id, result, frame_rgb: None };
        assert_eq!(classify(7, reply(7, Ok(json!({"status": "queued"})))), Outcome::Queued);
        assert_eq!(classify(7, reply(7, Ok(json!({"status": "rejected"})))), Outcome::Rejected);
        for value in [
            json!({"status": "unknown"}), json!({"status": "executed"}),
            json!({"status": "queued", "detail": "private"}), json!({}), json!("queued"),
        ] {
            assert_eq!(classify(7, reply(7, Ok(value))), Outcome::Unknown);
        }
        assert_eq!(classify(7, reply(8, Ok(json!({"status": "queued"})))), Outcome::Unknown);
        assert_eq!(classify(7, reply(7, Err("private".into()))), Outcome::Unknown);
        assert_eq!(classify(7, Reply {
            id: 7, result: Ok(json!({"status": "queued"})), frame_rgb: Some(vec![0, 1, 2]),
        }), Outcome::Unknown);
    }
}
