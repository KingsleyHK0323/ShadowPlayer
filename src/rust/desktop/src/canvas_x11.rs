//! Scoped X11 pen evidence for the focused teaching window.
//! OpenAI-Codex_PenSignalX
//! OpenAI-Codex_PenImportZ
//! OpenAI-Codex_PenHoldAI

use slint::winit_030::{winit, WinitWindowAccessor};
use std::ffi::{c_char, c_void, CStr};
use std::sync::{atomic::{AtomicBool, Ordering}, mpsc, Arc};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};
use winit::event::{ElementState, MouseButton, WindowEvent};
use winit::raw_window_handle::{HasDisplayHandle, HasWindowHandle, RawDisplayHandle, RawWindowHandle};
use x11rb::protocol::xproto::ConnectionExt;
use x11rb::{connection::Connection, protocol::{xinput, xproto::AtomEnum, Event}, rust_connection::RustConnection};

const MAX_AGE: Duration = Duration::from_millis(50);
const POLL: Duration = Duration::from_millis(2);
const HEARTBEAT: Duration = Duration::from_millis(20);
const HOLD_AGE: Duration = Duration::from_millis(100);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum ContactSource {
    Pen,
    Pointer,
    Unavailable,
}

// Only a local X11 display is accepted. A remote host or transport prefix is never used.
fn local_display(s: &str) -> bool {
    let Some(rest) = s.strip_prefix(':') else { return false };
    let mut parts = rest.split('.');
    let number = |s: &str, max: u32| {
        !s.is_empty() && s.len() <= 5 && s.bytes().all(|c| c.is_ascii_digit())
            && s.parse::<u32>().is_ok_and(|n| n <= max)
    };
    number(parts.next().unwrap_or_default(), 65535)
        && parts.next().map_or(true, |s| number(s, 255))
        && parts.next().is_none()
}

// XDisplayString reads the already-open Winit display without a server round trip.
// Resolve only the already-loaded Xlib, so Wayland does not acquire an X11 dependency.
#[link(name = "dl")]
extern "C" {
    fn dlopen(name: *const c_char, flags: i32) -> *mut c_void;
    fn dlsym(handle: *mut c_void, name: *const c_char) -> *mut c_void;
    fn dlclose(handle: *mut c_void) -> i32;
}

fn display_name(display: *mut c_void) -> Option<String> {
    if display.is_null() { return None; }
    // RTLD_NOW | RTLD_NOLOAD: do not load a library that Winit has not already used.
    unsafe {
        let lib = dlopen(c"libX11.so.6".as_ptr(), 2 | 4);
        if lib.is_null() { return None; }
        let symbol = dlsym(lib, c"XDisplayString".as_ptr());
        let result = if symbol.is_null() {
            None
        } else {
            let get: unsafe extern "C" fn(*mut c_void) -> *const c_char =
                std::mem::transmute(symbol);
            let name = get(display);
            if name.is_null() { None } else {
                CStr::from_ptr(name).to_str().ok().filter(|s| local_display(s)).map(str::to_owned)
            }
        };
        dlclose(lib);
        result
    }
}

#[derive(Clone, Copy, Debug)]
struct Evidence {
    x: i32,
    y: i32,
    at: Instant,
    source: ContactSource,
    sequence: u64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum PenHold {
    Active,
    Released,
    Invalid,
}

#[derive(Clone, Copy, Debug)]
enum Notice {
    Ready,
    Press(Evidence),
    Alive(u64, Instant),
    Released(u64, Instant),
    Invalid,
}

// A missed press invalidates the sequence until a fresh listener is ready.
#[derive(Default)]
struct PressSequence {
    ready: bool,
    resync: bool,
    count: u64,
}

impl PressSequence {
    fn press(&mut self, evidence: Option<u64>, position_matches: bool) -> bool {
        if !self.ready || self.resync { return false; }
        let Some(next) = self.count.checked_add(1) else { self.resync = true; return false };
        self.count = next;
        let matched = evidence == Some(next) && position_matches;
        if !matched { self.resync = true; }
        matched
    }
}

// A Winit release may consume only an XI2 release already observed in this call.
fn release_snapshot(terminal: Option<PenHold>) -> PenHold {
    if terminal == Some(PenHold::Released) { PenHold::Released } else { PenHold::Invalid }
}

fn hold_status(last: Instant, now: Instant, terminal: Option<PenHold>, healthy: bool) -> PenHold {
    if !healthy || last > now || now.duration_since(last) > HOLD_AGE { PenHold::Invalid }
    else { terminal.unwrap_or(PenHold::Active) }
}

fn matches_press(e: Evidence, pos: (f64, f64), since: Instant, now: Instant) -> bool {
    e.at >= since && e.at <= now && now.duration_since(e.at) <= MAX_AGE
        && pos.0.is_finite() && pos.1.is_finite()
        && (f64::from(e.x) / 65536.0 - pos.0).abs() <= 0.5
        && (f64::from(e.y) / 65536.0 - pos.1).abs() <= 0.5
}

fn same_release(expected: u16, actual: u16, detail: u32, flags: u32, timely: bool) -> bool {
    timely && expected == actual && detail == 1 && flags & (1 << 16) == 0
}

fn tool_source(tool: Option<&[u8]>) -> ContactSource {
    match tool {
        Some(b"STYLUS") => ContactSource::Pen,
        Some(b"MOUSE") => ContactSource::Pointer,
        _ => ContactSource::Unavailable,
    }
}

/// Require one matching button class, an unremapped device and only button 1 down.
/// XI2 button masks use bit 1 for button 1; bit 0 is not a button.
fn primary_down<'a>(
    id: u16, mut buttons: impl Iterator<Item = (u16, &'a [u32], &'a [u32])>,
    left: u32, mapping: &[u8],
) -> bool {
    let Some((source, state, labels)) = buttons.next() else { return false };
    if buttons.next().is_some() || source != id || left == 0 || labels.first() != Some(&left)
        || labels[1..].contains(&left) || labels.len() != mapping.len()
        || mapping.is_empty() || mapping.len() > 255
        || !mapping.iter().enumerate().all(|(i, &n)| usize::from(n) == i + 1)
        || state.len() > (labels.len() + 32) / 32
    {
        return false;
    }
    state.first() == Some(&2) && state[1..].iter().all(|&word| word == 0)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Heartbeat { Drain, Alive, Invalid }

fn heartbeat_result(queued: bool, focused: bool, same_pen: bool, fresh: bool) -> Heartbeat {
    if !fresh || !focused { Heartbeat::Invalid }
    else if queued { Heartbeat::Drain }
    else if same_pen { Heartbeat::Alive }
    else { Heartbeat::Invalid }
}

// Only the driver-reported Wacom tool type can identify a stylus. Do not infer
// it from a name, pressure alone, a touch event, or an emulated pointer.
fn source_for(conn: &RustConnection, id: u16, require_down: bool) -> Option<ContactSource> {
    let reply = xinput::xi_query_device(conn, id).ok()?.reply().ok()?;
    let [device] = reply.infos.as_slice() else { return None };
    if device.deviceid != id || !device.enabled || u16::from(device.type_) != 3 {
        return None;
    }
    let property = conn.intern_atom(true, b"Wacom Tool Type").ok()?.reply().ok()?.atom;
    if property == 0 { return None; }
    let value = xinput::xi_get_property(conn, id, false, property, u32::from(AtomEnum::ATOM), 0, 1)
        .ok()?.reply().ok()?;
    if value.type_ != u32::from(AtomEnum::ATOM)
        || value.bytes_after != 0 || value.num_items != 1 { return None; }
    let xinput::XIGetPropertyItems::Data32(items) = value.items else { return None };
    let [atom] = items.as_slice() else { return None };
    let name = conn.get_atom_name(*atom).ok()?.reply().ok()?.name;
    let source = tool_source(Some(&name));
    if require_down {
        if !cfg!(all(target_os = "linux", target_arch = "x86_64", target_endian = "little"))
            || source != ContactSource::Pen || id == 0 || id > 127 { return None; }
        let left = conn.intern_atom(true, b"Button Left").ok()?.reply().ok()?.atom;
        // XInput 1 exposes the device button map. Reject non-identity mappings
        // rather than treating a logical button as a verified physical primary.
        let mapping = xinput::get_device_button_mapping(conn, u8::try_from(id).ok()?)
            .ok()?.reply().ok()?.map;
        let buttons = device.classes.iter().filter_map(|class| match &class.data {
            xinput::DeviceClassData::Button(button) =>
                Some((class.sourceid, button.state.as_slice(), button.labels.as_slice())),
            _ => None,
        });
        if !primary_down(id, buttons, left, &mapping) { return None; }
    }
    Some(source)
}

fn listen(display: String, window: u32, stop: Arc<AtomicBool>, tx: mpsc::SyncSender<Notice>) {
    let run = || -> Option<()> {
        let (conn, _) = RustConnection::connect(Some(&display)).ok()?;
        let version = xinput::xi_query_version(&conn, 2, 0).ok()?.reply().ok()?;
        if version.major_version < 2 { return None; }
        let mask = xinput::EventMask {
            deviceid: 1, // XIAllMasterDevices, on this window only.
            mask: vec![xinput::XIEventMask::BUTTON_PRESS | xinput::XIEventMask::BUTTON_RELEASE
                | xinput::XIEventMask::MOTION | xinput::XIEventMask::LEAVE | xinput::XIEventMask::FOCUS_OUT],
        };
        xinput::xi_select_events(&conn, window, &[mask]).ok()?.check().ok()?;
        tx.try_send(Notice::Ready).ok()?;
        let mut last_poll = Instant::now();
        let mut last_heartbeat = last_poll;
        let mut last_time: Option<u32> = None;
        let mut sequence = 0u64;
        let mut queued: Option<Event> = None;
        // The source ID exists only while verifying this single held contact.
        let mut held: Option<(u16, u64)> = None;
        let send = |n| tx.try_send(n).ok();
        while !stop.load(Ordering::Acquire) {
            let now = Instant::now();
            let timely = now.duration_since(last_poll) <= MAX_AGE;
            last_poll = now;
            let event = match queued.take() { Some(event) => Some(event), None => conn.poll_for_event().ok()? };
            match event {
                Some(Event::XinputButtonPress(e)) if e.event == window => {
                    if held.take().is_some() { send(Notice::Invalid)?; }
                    if e.detail != 1 { continue; }
                    sequence = sequence.checked_add(1)?;
                    let ordered = last_time.map_or(true, |t| {
                        let d = e.time.wrapping_sub(t);
                        d > 0 && d < (1 << 31)
                    });
                    last_time = Some(e.time);
                    let focused = conn.get_input_focus().ok()?.reply().ok()?.focus == window;
                    let source = if timely && ordered && focused && u32::from(e.flags) & (1 << 16) == 0 {
                        source_for(&conn, e.sourceid, false).unwrap_or(ContactSource::Unavailable)
                    } else { ContactSource::Unavailable };
                    if now.elapsed() > MAX_AGE || stop.load(Ordering::Acquire) { return None; }
                    if source == ContactSource::Pen {
                        held = Some((e.sourceid, sequence));
                        last_heartbeat = now;
                    }
                    send(Notice::Press(Evidence { x: e.event_x, y: e.event_y, at: now, source, sequence }))?;
                }
                Some(Event::XinputButtonRelease(e)) if e.event == window => {
                    if let Some((source, seq)) = held.take() {
                        if same_release(source, e.sourceid, e.detail, u32::from(e.flags), timely) {
                            send(Notice::Released(seq, now))?;
                        } else { send(Notice::Invalid)?; }
                    } else { send(Notice::Invalid)?; }
                }
                Some(Event::XinputMotion(e)) if e.event == window => {
                    if held.is_some_and(|(source, _)| source != e.sourceid || u32::from(e.flags) & (1 << 16) != 0) {
                        held = None;
                        send(Notice::Invalid)?;
                    }
                }
                Some(Event::XinputLeave(e)) if e.event == window => {
                    held = None;
                    send(Notice::Invalid)?;
                }
                Some(Event::XinputFocusOut(e)) if e.event == window => {
                    held = None;
                    send(Notice::Invalid)?;
                }
                Some(_) => {}
                None => {
                    if let Some((source, seq)) = held {
                        if !timely { held = None; send(Notice::Invalid)?; }
                        else if now.duration_since(last_heartbeat) >= HEARTBEAT {
                            // A round trip proves the connection is still responding. A stalled
                            // server cannot refresh the UI's independent deadline.
                            let focused = conn.get_input_focus().ok()?.reply().ok()?.focus == window;
                            let same_pen = source_for(&conn, source, true) == Some(ContactSource::Pen);
                            // Reply processing may have queued a release or focus event.
                            // Process it before issuing any new heartbeat; never discard it.
                            queued = conn.poll_for_event().ok()?;
                            let fresh = now.elapsed() <= MAX_AGE && !stop.load(Ordering::Acquire);
                            match heartbeat_result(queued.is_some(), focused, same_pen, fresh) {
                                Heartbeat::Drain => continue,
                                Heartbeat::Invalid => {
                                    held = None;
                                    send(Notice::Invalid)?;
                                }
                                Heartbeat::Alive => {
                                    send(Notice::Alive(seq, now))?;
                                    last_heartbeat = now;
                                }
                            }
                        }
                    }
                    thread::sleep(POLL);
                }
            }
        }
        Some(())
    };
    let _ = run();
    // A disconnected sender invalidates all pending evidence on the UI side.
}

struct Listener {
    stop: Arc<AtomicBool>,
    rx: mpsc::Receiver<Notice>,
    join: JoinHandle<()>,
}

#[derive(Default)]
pub(super) struct WindowPenProbe {
    binding: Option<(u32, String)>,
    native_display: usize,
    listener: Option<Listener>,
    attempted: bool,
    evidence: Option<Evidence>,
    position: Option<(f64, f64)>,
    inside: bool,
    focused: bool,
    since: Option<Instant>,
    sequence: PressSequence,
    held: Option<(u64, Instant)>,
    terminal: Option<PenHold>,
    heartbeat: Option<(u64, Instant)>,
}

impl WindowPenProbe {
    fn clear_contact(&mut self) {
        self.evidence = None;
        self.heartbeat = None;
        self.since = Some(Instant::now());
        // Keep queued releases and invalidations for the held-contact check.
    }

    fn reap(&mut self) {
        if self.listener.as_ref().is_some_and(|l| l.join.is_finished()) {
            drop(self.listener.take()); // Never join from the UI thread.
            self.evidence = None;
            if self.held.is_some() { self.terminal = Some(PenHold::Invalid); }
        }
    }

    fn receive(&mut self) {
        let Some(listener) = &self.listener else { return };
        if listener.stop.load(Ordering::Acquire) || listener.join.is_finished() {
            self.evidence = None;
            self.heartbeat = None;
            if self.held.is_some() { self.terminal = Some(PenHold::Invalid); }
            return;
        }
        let mut drained = false;
        for _ in 0..32 {
            match listener.rx.try_recv() {
                Ok(Notice::Ready) => {
                    self.sequence = PressSequence { ready: true, ..PressSequence::default() };
                    self.evidence = None;
                    self.heartbeat = None;
                    self.since = Some(Instant::now());
                }
                Ok(Notice::Press(e)) => {
                    if self.held.is_some() {
                        self.terminal = Some(PenHold::Invalid);
                        self.evidence = None;
                    } else {
                        self.evidence = Some(e);
                        self.heartbeat = None;
                    }
                }
                Ok(Notice::Alive(seq, at)) => {
                    if let Some((held_seq, last)) = &mut self.held {
                        if *held_seq == seq && self.terminal.is_none() { *last = at; }
                    } else if self.evidence.is_some_and(|e| e.sequence == seq) {
                        self.heartbeat = Some((seq, at));
                    }
                }
                Ok(Notice::Released(seq, at)) => {
                    self.evidence = None;
                    self.heartbeat = None;
                    if let Some((held_seq, last)) = &mut self.held {
                        if *held_seq == seq && self.terminal.is_none() {
                            *last = at;
                            self.terminal = Some(PenHold::Released);
                        } else { self.terminal = Some(PenHold::Invalid); }
                    }
                }
                Ok(Notice::Invalid) => {
                    self.evidence = None;
                    self.heartbeat = None;
                    if self.held.is_some() { self.terminal = Some(PenHold::Invalid); }
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.evidence = None;
                    self.heartbeat = None;
                    if self.held.is_some() { self.terminal = Some(PenHold::Invalid); }
                    break;
                }
                Err(mpsc::TryRecvError::Empty) => { drained = true; break; }
            }
        }
        // A flooded channel cannot keep the UI busy or preserve old authority.
        if !drained { listener.stop.store(true, Ordering::Release); }
        if listener.stop.load(Ordering::Acquire) || listener.join.is_finished() {
            self.evidence = None;
            if self.held.is_some() { self.terminal = Some(PenHold::Invalid); }
        }
    }

    pub(super) fn sync(&mut self, window: &slint::Window, active: bool) {
        if !active { self.revoke(); self.reap(); return; }
        let native = window.with_winit_window(|w| {
            let RawWindowHandle::Xlib(handle) = w.window_handle().ok()?.as_raw() else { return None };
            let RawDisplayHandle::Xlib(display) = w.display_handle().ok()?.as_raw() else { return None };
            let id = u32::try_from(handle.window).ok()?;
            let ptr = display.display?.as_ptr();
            if id == 0 { return None; }
            let name = match &self.binding {
                Some((old_id, name)) if *old_id == id && self.native_display == ptr as usize => name.clone(),
                _ => display_name(ptr)?,
            };
            if std::env::var("DISPLAY").ok()?.as_str() != name { return None; }
            Some((id, ptr as usize, name))
        }).flatten();
        let Some((id, ptr, display)) = native else { self.revoke(); self.reap(); return };
        if self.native_display != ptr || self.binding.as_ref() != Some(&(id, display.clone())) {
            self.revoke();
            self.native_display = ptr;
            self.binding = Some((id, display));
            self.focused = true; // The caller supplies active only while focused.
            self.inside = true;
            self.since = Some(Instant::now());
        }
        if self.sequence.resync {
            // Stop the old connection once. Keep ordinary pointer handling independent.
            if let Some(listener) = &self.listener { listener.stop.store(true, Ordering::Release); }
            self.sequence = PressSequence::default();
            self.evidence = None;
            self.heartbeat = None;
            self.since = Some(Instant::now());
            self.attempted = false;
        }
        self.reap();
        if self.listener.is_none() && !self.attempted {
            let (window, display) = self.binding.as_ref().unwrap().clone();
            let stop = Arc::new(AtomicBool::new(false));
            let worker_stop = Arc::clone(&stop);
            let (tx, rx) = mpsc::sync_channel(32);
            self.attempted = true;
            if let Ok(join) = thread::Builder::new().name("canvas-x11".into())
                .spawn(move || listen(display, window, worker_stop, tx)) {
                self.listener = Some(Listener { stop, rx, join });
            }
        }
        self.receive();
    }

    fn winit_release(&mut self, left: bool) {
        self.receive();
        if self.held.is_some() {
            if !left { self.revoke(); return; }
            // Freeze the evidence now. A later XI2 reply cannot rescue this release.
            self.terminal = Some(release_snapshot(self.terminal));
        }
        self.clear_contact();
    }

    pub(super) fn observe(&mut self, event: &WindowEvent) -> ContactSource {
        match event {
            WindowEvent::Focused(false) | WindowEvent::Destroyed | WindowEvent::CloseRequested => self.revoke(),
            WindowEvent::Focused(true) => { self.focused = true; self.clear_contact(); }
            WindowEvent::CursorEntered { .. } => {
                self.inside = true;
                self.position = None;
                self.clear_contact();
            }
            WindowEvent::CursorLeft { .. } => {
                self.inside = false;
                self.position = None;
                self.clear_contact();
                if self.held.is_some() { self.terminal = Some(PenHold::Invalid); }
            }
            WindowEvent::CursorMoved { position, .. } => self.position = Some((position.x, position.y)),
            WindowEvent::MouseInput { state: ElementState::Pressed, button, .. } => {
                self.receive();
                let now = Instant::now();
                let evidence = self.evidence.take();
                let heartbeat = self.heartbeat.take();
                let position_matches = match (evidence, self.position, self.since) {
                    (Some(e), Some(pos), Some(since)) => matches_press(e, pos, since, now),
                    _ => false,
                };
                let matched = *button == MouseButton::Left && self.binding.is_some()
                    && self.focused && self.inside && self.held.is_none()
                    && self.sequence.press(evidence.map(|e| e.sequence), position_matches);
                let source = if matched {
                    let e = evidence.unwrap();
                    if e.source == ContactSource::Pen {
                        let at = heartbeat.filter(|(seq, _)| *seq == e.sequence)
                            .map_or(e.at, |(_, at)| at);
                        self.held = Some((e.sequence, at));
                        self.terminal = None;
                    }
                    e.source
                } else { ContactSource::Unavailable };
                self.clear_contact();
                return source;
            }
            WindowEvent::MouseInput { state: ElementState::Released, button, .. } => {
                self.winit_release(*button == MouseButton::Left);
            }
            _ => {}
        }
        ContactSource::Unavailable
    }

    pub(super) fn pen_hold(&mut self) -> PenHold {
        self.receive();
        let now = Instant::now();
        let healthy = self.binding.is_some() && self.focused && self.inside
            && self.listener.as_ref().is_some_and(|l| !l.stop.load(Ordering::Acquire) && !l.join.is_finished());
        let result = self.held.map_or(PenHold::Invalid, |(_, at)|
            hold_status(at, now, self.terminal, healthy));
        if result == PenHold::Invalid {
            self.revoke();
        } else if result == PenHold::Released {
            self.held = None;
            self.terminal = None;
            self.clear_contact();
        }
        result
    }

    pub(super) fn revoke(&mut self) {
        if let Some(listener) = &self.listener { listener.stop.store(true, Ordering::Release); }
        self.binding = None;
        self.native_display = 0;
        self.attempted = false;
        self.evidence = None;
        self.position = None;
        self.inside = false;
        self.focused = false;
        self.since = None;
        self.sequence = PressSequence::default();
        self.held = None;
        self.terminal = None;
        self.heartbeat = None;
    }
}

impl Drop for WindowPenProbe {
    fn drop(&mut self) { self.revoke(); }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_local_display_names() {
        for s in [":0", ":12.1", ":65535.255"] { assert!(local_display(s)); }
        for s in ["", "localhost:0", "unix:0", ":0/anything", ":0.", ":0.1.2",
                  ":-1", ":65536", ":0.256", ":0\n"] { assert!(!local_display(s)); }
    }

    #[test]
    fn driver_type_and_fresh_matching_press_are_required() {
        assert_eq!(tool_source(Some(b"STYLUS")), ContactSource::Pen);
        assert_eq!(tool_source(Some(b"MOUSE")), ContactSource::Pointer);
        for t in [None, Some(&b"TOUCH"[..]), Some(&b"ERASER"[..]), Some(&b"stylus"[..])] {
            assert_eq!(tool_source(t), ContactSource::Unavailable);
        }
        let now = Instant::now();
        let e = Evidence { x: 12 * 65536, y: 7 * 65536, at: now, source: ContactSource::Pen, sequence: 1 };
        assert!(matches_press(e, (12.0, 7.0), now, now));
        assert!(!matches_press(e, (13.0, 7.0), now, now));
        assert!(!matches_press(e, (12.0, 7.0), now, now + MAX_AGE + Duration::from_millis(1)));
        assert!(!matches_press(e, (12.0, 7.0), now + Duration::from_millis(1), now + Duration::from_millis(1)));
        assert!(!matches_press(e, (f64::NAN, 7.0), now, now));
    }

    #[test]
    fn a_missed_press_resyncs_once_and_only_a_new_press_can_match() {
        let mut sequence = PressSequence::default();
        assert!(!sequence.press(Some(1), true));
        sequence.ready = true;
        assert!(!sequence.press(None, false));
        assert!(sequence.resync);
        assert!(!sequence.press(Some(2), true));
        assert_eq!(sequence.count, 1);
        sequence = PressSequence::default(); // Old listener stopped.
        sequence.ready = true; // New listener subscribed.
        assert!(sequence.press(Some(1), true));
        assert!(!sequence.resync);
        assert!(!sequence.press(Some(2), false));
        assert!(sequence.resync);
    }

    #[test]
    fn winit_release_only_consumes_an_already_verified_xi_release() {
        let now = Instant::now();
        let mut probe = WindowPenProbe::default();
        probe.held = Some((1, now));
        probe.terminal = Some(PenHold::Released);
        probe.winit_release(true);
        assert!(probe.held.is_some());
        assert_eq!(probe.terminal, Some(PenHold::Released));
        assert_eq!(hold_status(now, now, probe.terminal, true), PenHold::Released);

        // Winit first: a later XI2 release cannot authorize continued movement.
        probe.terminal = None;
        probe.winit_release(true);
        assert!(probe.held.is_some());
        assert_eq!(probe.terminal, Some(PenHold::Invalid));
        assert_eq!(release_snapshot(probe.terminal), PenHold::Invalid);
        assert_eq!(hold_status(now, now, probe.terminal, true), PenHold::Invalid);
        probe.winit_release(false);
        assert!(probe.held.is_none());
        assert_eq!(release_snapshot(None), PenHold::Invalid);
    }

    #[test]
    fn release_requires_the_same_unemulated_contact() {
        assert!(same_release(9, 9, 1, 0, true));
        assert!(!same_release(9, 10, 1, 0, true));
        assert!(!same_release(9, 9, 2, 0, true));
        assert!(!same_release(9, 9, 1, 1 << 16, true));
        assert!(!same_release(9, 9, 1, 0, false));
    }

    #[test]
    fn primary_requires_one_matching_class_and_an_unmapped_button() {
        let valid = |source, state: &[u32], labels: &[u32], left, mapping: &[u8]| {
            primary_down(9, std::iter::once((source, state, labels)), left, mapping)
        };
        assert!(valid(9, &[2], &[42, 43], 42, &[1, 2]));
        let labels: Vec<u32> = (1..=33).collect();
        let mapping: Vec<u8> = (1..=33).collect();
        assert!(valid(9, &[2, 0], &labels, 1, &mapping));
        assert!(!valid(9, &[2, 1], &labels, 1, &mapping));
        assert!(!valid(8, &[2], &[42], 42, &[1]));
        assert!(!valid(9, &[], &[42], 42, &[1]));
        assert!(!valid(9, &[0], &[42], 42, &[1]));
        assert!(!valid(9, &[1], &[42], 42, &[1]));
        assert!(!valid(9, &[6], &[42, 43], 42, &[1, 2]));
        assert!(!valid(9, &[2, 1], &[42], 42, &[1]));
        assert!(!valid(9, &[2], &[], 42, &[]));
        assert!(!valid(9, &[2], &[0], 0, &[1]));
        assert!(!valid(9, &[2], &[43, 42], 42, &[1, 2]));
        assert!(!valid(9, &[2], &[42, 42], 42, &[1, 2]));
        assert!(!valid(9, &[2], &[42, 43], 42, &[2, 1]));
        assert!(!valid(9, &[2], &[42, 43], 42, &[1, 0]));
        assert!(!valid(9, &[2], &[42], 42, &[]));
        assert!(!primary_down(9, std::iter::empty(), 42, &[1]));
        assert!(!primary_down(9, [(9, &[2][..], &[42][..]), (9, &[2][..], &[42][..])].into_iter(), 42, &[1]));
        assert!(!primary_down(9, [(9, &[2][..], &[42][..]), (8, &[2][..], &[42][..])].into_iter(), 42, &[1]));
    }

    #[test]
    fn a_queued_release_is_processed_before_a_heartbeat() {
        assert_eq!(heartbeat_result(false, true, true, true), Heartbeat::Alive);
        assert_eq!(heartbeat_result(true, true, true, true), Heartbeat::Drain);
        assert_eq!(heartbeat_result(true, true, false, true), Heartbeat::Drain);
        assert_eq!(heartbeat_result(false, true, false, true), Heartbeat::Invalid);
        assert_eq!(heartbeat_result(true, false, true, true), Heartbeat::Invalid);
        assert_eq!(heartbeat_result(true, true, true, false), Heartbeat::Invalid);
        assert_eq!(release_snapshot(None), PenHold::Invalid);
    }

    #[test]
    fn hold_requires_a_live_recent_single_contact() {
        let now = Instant::now();
        assert_eq!(hold_status(now, now, None, true), PenHold::Active);
        assert_eq!(hold_status(now, now, Some(PenHold::Released), true), PenHold::Released);
        assert_eq!(hold_status(now, now, Some(PenHold::Invalid), true), PenHold::Invalid);
        assert_eq!(hold_status(now, now, None, false), PenHold::Invalid);
        assert_eq!(hold_status(now, now + HOLD_AGE + Duration::from_millis(1), None, true), PenHold::Invalid);
        assert_eq!(hold_status(now + Duration::from_millis(1), now, None, true), PenHold::Invalid);
    }

    #[test]
    fn revoke_and_release_discard_evidence() {
        let now = Instant::now();
        let mut probe = WindowPenProbe::default();
        probe.evidence = Some(Evidence { x: 0, y: 0, at: now, source: ContactSource::Pen, sequence: 1 });
        probe.position = Some((0.0, 0.0));
        probe.focused = true;
        probe.inside = true;
        probe.revoke();
        assert!(probe.evidence.is_none() && probe.position.is_none() && !probe.focused && !probe.inside);
        assert_eq!(probe.sequence.count, 0);
        assert!(probe.since.is_none());
    }
}
