//! Bounded, local IPC to the fixed sibling engine.
//!
//! OpenAI-Codex_native111_bridge
//! OpenAI-Codex_native111_bridge_sync
//! OpenAI-Codex_FrameWire
//! OpenAI-Codex_SourceCode03
//! OpenAI-Codex_TimingWireX
//! OpenAI-Codex_SourceCode01_Runtime
//! OpenAI-Codex_main_regression

use crate::shell::v3_runtime::{InputLease, RuntimeBus};
use serde::Deserialize;
use serde_json::Value;
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU8, AtomicU64, Ordering};
use std::sync::{mpsc, Arc, Condvar, Mutex, OnceLock};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

const REQUEST_LIMIT: usize = 1024 * 1024;
const RESPONSE_LIMIT: usize = 8 * 1024 * 1024;
const WORKSPACE_LIMIT: usize = 10 * 1024 * 1024;
const TICK: Duration = Duration::from_millis(10);

// OpenAI-Codex_SourceCode01: only the second direction gate commits input.
const DIRECTION_LIVE: u8 = 0;
const DIRECTION_REVOKED: u8 = 1;
const DIRECTION_COMMITTED: u8 = 2;
const DIRECTION_FOCUS: &[u8] = b"!sp-direction-focus-v1";
const DIRECTION_PRESS: &[u8] = b"!sp-direction-press-v1";
const DIRECTION_GO: &[u8] = b"!sp-direction-go-v1\n";
const DIRECTION_STOP: &[u8] = b"!sp-direction-stop-v1\n";



#[derive(Default)]
struct ActivityState {
    active: usize,
    failed: bool,
}

/// Tracks supervisors from before spawning until their owned children have been reaped.
#[derive(Default)]
struct EngineActivity {
    state: Mutex<ActivityState>,
    changed: Condvar,
}

impl EngineActivity {
    fn begin(self: &Arc<Self>) -> ActivityLease {
        let mut state = self.state.lock().unwrap_or_else(|e| e.into_inner());
        state.active += 1;
        ActivityLease(Arc::clone(self))
    }

    fn mark_failed(&self) {
        let mut state = self.state.lock().unwrap_or_else(|e| e.into_inner());
        state.failed = true;
        self.changed.notify_all();
    }

    fn wait(&self, timeout: Duration) -> bool {
        let state = self.state.lock().unwrap_or_else(|e| e.into_inner());
        let (state, _) = self.changed.wait_timeout_while(state, timeout, |s| s.active != 0)
            .unwrap_or_else(|e| e.into_inner());
        state.active == 0 && !state.failed
    }
}

struct ActivityLease(Arc<EngineActivity>);

impl Drop for ActivityLease {
    fn drop(&mut self) {
        let mut state = self.0.state.lock().unwrap_or_else(|e| e.into_inner());
        state.active -= 1;
        self.0.changed.notify_all();
    }
}

fn engine_activity() -> Arc<EngineActivity> {
    static ACTIVITY: OnceLock<Arc<EngineActivity>> = OnceLock::new();
    Arc::clone(ACTIVITY.get_or_init(|| Arc::new(EngineActivity::default())))
}

/// Call only after the UI event loop has exited and all workers have been stopped and dropped.
/// False means the deadline elapsed or an owned child could not be confirmed reaped.
pub fn wait_for_engine_shutdown(timeout: Duration) -> bool {
    engine_activity().wait(timeout)
}

pub struct Reply {
    pub id: u64,
    pub result: Result<Value, String>,
    pub frame_rgb: Option<Vec<u8>>,
}

struct Pending {
    id: u64,
    bytes: Vec<u8>,
    token: Arc<AtomicBool>,
    deadline: Instant,
    response_limit: usize,
    direction: Option<Arc<AtomicU8>>,
    direction_authority: Option<Arc<dyn DirectionAuthority>>,
    rgb: bool,
}

// The original lease stays alive through the bounded paired release and receipt.
trait DirectionAuthority: Send + Sync {
    fn current(&self) -> bool;
}

struct OwnedDirection {
    lease: InputLease,
    bus: RuntimeBus,
}

impl DirectionAuthority for OwnedDirection {
    fn current(&self) -> bool { self.lease.is_current(&self.bus) == Ok(true) }
}

#[cfg(test)]
struct TestDirectionAuthority;
#[cfg(test)]
impl DirectionAuthority for TestDirectionAuthority {
    fn current(&self) -> bool { true }
}

enum CommandMessage {
    Request(Pending),
    Cancel(Arc<AtomicBool>),
    Stop,
}

trait Connection: Send {
    fn transact(&mut self, request: &Pending) -> Result<Value, String>;
    fn take_frame_rgb(&mut self) -> Option<Vec<u8>> { None }
}

type Factory = Box<dyn FnMut() -> Result<Box<dyn Connection>, &'static str> + Send>;

/// A lazy, single-request bridge. Poll from the UI thread; no pipe IO occurs there.
pub struct Worker {
    sender: Option<mpsc::Sender<CommandMessage>>,
    replies: Option<mpsc::Receiver<Reply>>,
    thread: Option<JoinHandle<()>>,
    token: Arc<AtomicBool>,
    active: Option<u64>,
    direction: Option<Arc<AtomicU8>>,
    transfer_apply: bool,
    rgb_expected: Arc<AtomicU64>,
    next_id: u64,
    closed: bool,
}

impl Default for Worker {
    fn default() -> Self {
        Self {
            sender: None,
            replies: None,
            thread: None,
            token: Arc::new(AtomicBool::new(false)),
            active: None,
            direction: None,
            transfer_apply: false,
            rgb_expected: Arc::new(AtomicU64::new(0)),
            next_id: 1,
            closed: false,
        }
    }
}

impl Worker {
    fn start(&mut self, factory: Factory) -> Result<(), &'static str> {
        self.start_tracked(factory, engine_activity())
    }

    fn start_tracked(&mut self, factory: Factory, activity: Arc<EngineActivity>) -> Result<(), &'static str> {
        let (sender, commands) = mpsc::channel();
        let (results, replies) = mpsc::channel();
        // Register before spawn so shutdown cannot race a newly starting supervisor.
        let lease = activity.begin();
        let handle = thread::Builder::new()
            .name("shadowplayer-engine-bridge".into())
            .spawn(move || {
                let _lease = lease;
                supervise(commands, results, factory);
            })
            .map_err(|_| "worker_unavailable")?;
        self.sender = Some(sender);
        self.replies = Some(replies);
        self.thread = Some(handle);
        Ok(())
    }

    pub fn submit(&mut self, op: &str, params: Value) -> Result<u64, &'static str> {
        // Direction requests require the original ownership lease.
        if op == "monitor_direction" { return Err("direction_ownership_required"); }
        self.submit_inner(op, params, None)
    }

    pub(crate) fn submit_direction(&mut self, params: Value, lease: &InputLease,
                                   bus: &RuntimeBus) -> Result<u64, &'static str> {
        if lease.is_current(bus) != Ok(true) { return Err("direction_ownership_unavailable"); }
        let authority = OwnedDirection { lease: lease.clone(), bus: bus.clone() };
        self.submit_inner("monitor_direction", params, Some(Arc::new(authority)))
    }

    fn submit_inner(&mut self, op: &str, params: Value,
                    direction_authority: Option<Arc<dyn DirectionAuthority>>) -> Result<u64, &'static str> {
        if self.closed {
            return Err("worker_closed");
        }
        if self.active.is_some() {
            return Err("worker_busy");
        }
        if !valid_op(op) || !params.is_object() {
            return Err("invalid_request");
        }
        let rgb = op == "monitor_frame_rgb";
        if rgb && !params.as_object().is_some_and(|object| object.is_empty()) {
            return Err("invalid_request");
        }
        let id = self.next_id;
        let next = id.checked_add(1).ok_or("id_exhausted")?;
        let started = Instant::now();
        let timeout = request_timeout(op, &params);
        let bytes = encode_request(id, op, params)?;
        if self.sender.is_none() {
            let rgb_expected = Arc::clone(&self.rgb_expected);
            self.start(Box::new(move || {
                PipeConnection::launch(Arc::clone(&rgb_expected)).map(|c| Box::new(c) as Box<dyn Connection>)
            }))?;
        }
        let direction = (op == "monitor_direction").then(|| Arc::new(AtomicU8::new(DIRECTION_LIVE)));
        let request = Pending {
            id,
            bytes,
            token: Arc::clone(&self.token),
            deadline: started + timeout,
            response_limit: response_limit(op),
            direction: direction.clone(),
            direction_authority,
            rgb,
        };
        self.sender.as_ref().ok_or("worker_unavailable")?
            .send(CommandMessage::Request(request))
            .map_err(|_| "worker_unavailable")?;
        self.next_id = next;
        self.active = Some(id);
        self.direction = direction;
        self.transfer_apply = op == "workspace_transfer_apply";
        Ok(id)
    }

    pub fn poll(&mut self) -> Option<Reply> {
        let active = self.active?;
        loop {
            match self.replies.as_ref()?.try_recv() {
                Ok(mut reply) if reply.id == active => {
                    self.active = None;
                    self.direction = None;
                    // An unsuccessful exchange cannot establish whether publication occurred.
                    if self.transfer_apply && reply.result.is_err() {
                        reply.result = Err("outcome_unknown".into());
                    }
                    self.transfer_apply = false;
                    return Some(reply);
                }
                Ok(_) => continue,
                Err(mpsc::TryRecvError::Empty) => return None,
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.active = None;
                    self.direction = None;
                    let code = if self.transfer_apply { "outcome_unknown" } else { "worker_unavailable" };
                    self.transfer_apply = false;
                    return Some(Reply { id: active, result: Err(code.into()), frame_rgb: None });
                }
            }
        }
    }

    pub fn busy(&self) -> bool {
        self.active.is_some()
    }

    /// Revoke only this direction request. A committed press must finish its paired release.
    pub fn revoke_direction(&self) {
        if let Some(direction) = self.direction.as_ref() {
            let _ = direction.compare_exchange(
                DIRECTION_LIVE, DIRECTION_REVOKED, Ordering::AcqRel, Ordering::Acquire,
            );
        }
    }

    pub fn cancel(&mut self) {
        // Keep the request and pipe alive until its bounded exchange finishes.
        if self.direction.is_some() {
            self.revoke_direction();
            return;
        }
        // A confirmed transfer may already be writing. Let its bounded exchange finish.
        if self.transfer_apply {
            return;
        }
        self.token.store(true, Ordering::Release);
        self.rgb_expected.store(0, Ordering::Release);
        if let Some(sender) = self.sender.as_ref() {
            let _ = sender.send(CommandMessage::Cancel(Arc::clone(&self.token)));
        }
        self.active = None;
        if !self.closed {
            self.token = Arc::new(AtomicBool::new(false));
        }
    }

    pub fn close(&mut self) {
        if self.closed {
            return;
        }
        self.closed = true;
        self.cancel();
        if let Some(sender) = self.sender.take() {
            let _ = sender.send(CommandMessage::Stop);
        }
        self.replies.take();
        // The supervisor owns the child and reaps it after Stop. Never wait on the UI thread.
        drop(self.thread.take());
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        self.close();
    }
}

fn supervise(
    commands: mpsc::Receiver<CommandMessage>,
    replies: mpsc::Sender<Reply>,
    mut factory: Factory,
) {
    let mut connection: Option<(Arc<AtomicBool>, Box<dyn Connection>)> = None;
    loop {
        let request = match commands.recv() {
            Ok(CommandMessage::Request(request)) => request,
            Ok(CommandMessage::Cancel(token)) => {
                if connection.as_ref().is_some_and(|(owner, _)| Arc::ptr_eq(owner, &token)) {
                    connection.take();
                }
                continue;
            }
            Ok(CommandMessage::Stop) | Err(_) => break,
        };
        if request.token.load(Ordering::Acquire) {
            continue;
        }
        if connection.as_ref().is_some_and(|(token, _)| !Arc::ptr_eq(token, &request.token)) {
            connection.take();
        }
        let mut result = if Instant::now() >= request.deadline {
            Err("request_timeout".into())
        } else {
            if connection.is_none() {
                match factory() {
                    Ok(engine) => connection = Some((Arc::clone(&request.token), engine)),
                    Err(code) => {
                        if !request.token.load(Ordering::Acquire) {
                            let _ = replies.send(Reply { id: request.id, result: Err(code.into()), frame_rgb: None });
                        }
                        continue;
                    }
                }
            }
            // A launch may finish after cancellation. Do not send the stale request.
            if request.token.load(Ordering::Acquire) {
                connection.take();
                continue;
            }
            connection.as_mut().expect("connection initialized").1.transact(&request)
        };
        let frame_rgb = if request.rgb && result.is_ok() {
            connection.as_mut().and_then(|(_, engine)| engine.take_frame_rgb())
        } else { None };
        if request.rgb && result.is_ok() && frame_rgb.is_none() {
            result = Err("invalid_response".into());
        }
        // A failed or cancelled exchange cannot leave a reusable pipe.
        if result.is_err() || request.token.load(Ordering::Acquire) {
            connection.take();
        }
        if !request.token.load(Ordering::Acquire)
            && replies.send(Reply { id: request.id, result, frame_rgb }).is_err()
        {
            break;
        }
    }
}

fn identifier(s: &str, max: usize) -> bool {
    let bytes = s.as_bytes();
    !bytes.is_empty() && bytes.len() <= max && bytes[0].is_ascii_lowercase()
        && bytes.last() != Some(&b'_')
        && !bytes.windows(2).any(|pair| pair == b"__")
        && bytes.iter().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || *b == b'_')
}

fn valid_op(op: &str) -> bool {
    // OpenAI-Codex_VisualRoute: visual operations are explicitly enumerated.
    identifier(op, 64) && (matches!(op, "ping" | "train" | "export_zip" | "load_zip"
        | "visual_add" | "visual_remove" | "visual_open" | "visual_export" | "visual_recognize")
        || ["monitor_", "workspace_", "update_", "profile_", "devices_"]
            .iter().any(|prefix| op.strip_prefix(prefix).is_some_and(|tail| !tail.is_empty())))
}

fn workspace_op(op: &str) -> bool {
    valid_op(op) && op.starts_with("workspace_")
}

// OpenAI-Codex_WorkspaceDeadline: Only reviewed transfers receive extended deadlines.
fn operation_timeout(op: &str) -> Duration {
    match op {
        "train" | "workspace_import_plan" | "workspace_export_plan" => Duration::from_secs(120),
        "workspace_transfer_apply" => Duration::from_secs(300),
        _ => Duration::from_secs(30),
    }
}

// OpenAI-Codex_SourceCode03: lexical checks only; file identity is verified by
// the video service. These checks never open a file or grant a capability.
pub(crate) fn batch_video_path_key(s: &str) -> Option<String> {
    if s.is_empty() || s.len() > 4096 || s.contains("://")
        || s.chars().any(|c| c.is_control() || matches!(c,
            '\u{00ad}' | '\u{061c}' | '\u{180e}' | '\u{200b}'..='\u{200f}'
            | '\u{2028}'..='\u{202e}' | '\u{2060}'..='\u{206f}' | '\u{feff}'))
        || s.contains(['*', '?', '[', ']', '"']) { return None; }
    #[cfg(windows)]
    let parts: Vec<&str> = {
        let b = s.as_bytes();
        if b.len() < 4 || !b[0].is_ascii_alphabetic() || b[1] != b':'
            || !matches!(b[2], b'/' | b'\\') { return None; }
        s[3..].split(['/', '\\']).collect()
    };
    #[cfg(target_os = "linux")]
    let parts: Vec<&str> = {
        if !s.starts_with('/') || s.starts_with("//") || s.contains(':') { return None; }
        s[1..].split('/').collect()
    };
    #[cfg(not(any(windows, target_os = "linux")))]
    let parts: Vec<&str> = return None;
    for part in &parts {
        if part.is_empty() || matches!(*part, "." | "..") { return None; }
        #[cfg(windows)]
        {
            if part.ends_with([' ', '.']) || part.contains(['<', '>', ':', '|']) { return None; }
            let stem = part.split('.').next()?.trim_end_matches(' ').to_ascii_uppercase();
            if matches!(stem.as_str(), "CON" | "PRN" | "AUX" | "NUL" | "CONIN$" | "CONOUT$")
                || stem.strip_prefix("COM").or_else(|| stem.strip_prefix("LPT"))
                    .is_some_and(|n| matches!(n, "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8" | "9" | "¹" | "²" | "³")) {
                return None;
            }
        }
        let lower = part.to_lowercase();
        if matches!(lower.as_str(), ".env" | ".ssh" | ".aws" | ".azure" | ".gnupg")
            || [".env.", ".shadowplayer-", ".pending-", ".stage-", ".restore-"]
                .iter().any(|p| lower.starts_with(p))
            || [".env", ".pem", ".key", ".p12", ".pfx", ".pkcs8"]
                .iter().any(|p| lower.ends_with(p))
            || lower.split(|c: char| !c.is_ascii_alphanumeric()).any(|t|
                matches!(t, "apikey" | "auth" | "credential" | "credentials" | "password"
                    | "passwd" | "privatekey" | "secret" | "secrets" | "token")) {
            return None;
        }
    }
    let ext = std::path::Path::new(s).extension()?.to_str()?;
    if !["mp4", "mkv", "mov", "avi", "webm"].iter().any(|e| ext.eq_ignore_ascii_case(e)) {
        return None;
    }
    #[cfg(windows)]
    { Some(s.replace('\\', "/").to_lowercase()) }
    #[cfg(not(windows))]
    { Some(s.to_owned()) }
}

fn batch_time_ms(s: &str) -> Option<u64> {
    fn digits(s: &str, max: usize) -> Option<u64> {
        if s.is_empty() || s.len() > max || !s.bytes().all(|b| b.is_ascii_digit()) { return None; }
        s.parse().ok()
    }
    if !s.contains(':') { return digits(s, 12); }
    let mut parts = s.split(':');
    let h = digits(parts.next()?, 6)?;
    let m = parts.next()?;
    if m.len() != 2 { return None; }
    let m = digits(m, 2)?;
    let sec = parts.next()?;
    if parts.next().is_some() { return None; }
    let (sec, frac) = match sec.split_once('.') {
        Some((sec, frac)) if (1..=3).contains(&frac.len()) => (sec, Some(frac)),
        Some(_) => return None,
        None => (sec, None),
    };
    if sec.len() != 2 { return None; }
    let sec = digits(sec, 2)?;
    if m >= 60 || sec >= 60 { return None; }
    let ms = match frac {
        Some(f) => digits(f, 3)?.checked_mul(10_u64.pow(3 - f.len() as u32))?,
        None => 0,
    };
    h.checked_mul(60)?.checked_add(m)?.checked_mul(60)?.checked_add(sec)?
        .checked_mul(1000)?.checked_add(ms)
}

// Extend only the exact batch request shape. The service still validates file
// identity and content; this function cannot turn a request into authorization.
fn video_batch_count(op: &str, params: &Value) -> Option<usize> {
    if op != "workspace_video" { return None; }
    let p = params.as_object()?;
    if p.len() != 6 || p.get("action")?.as_str()? != "add-clips"
        || p.get("value")?.as_str()? != ""
        || !["en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"].contains(&p.get("language")?.as_str()?) {
        return None;
    }
    let game = p.get("game_id")?.as_str()?;
    if game.len() != 32 || !game.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)) {
        return None;
    }
    const EDITS: [&str; 22] = [
        "clip_start", "clip_end", "region_left", "region_top", "region_right",
        "region_bottom", "mask_left", "mask_top", "mask_right", "mask_bottom",
        "annotation_time", "annotation_label", "annotation_value", "configuration_name",
        "configuration_value", "catalog_query", "sync_source_clip", "sync_target_clip",
        "sync_source_time", "sync_target_time", "transfer_path", "annotation_input_time",
    ];
    let edits = p.get("edits")?.as_object()?;
    // Batch submissions omit video_path and retain the transfer path.
    if edits.len() != EDITS.len() || !EDITS.iter().all(|k| edits.contains_key(*k))
        || !edits.values().all(|v| v.as_str().is_some_and(|s| s.chars().count() <= 4096 && !s.contains('\0'))) {
        return None;
    }
    let start = batch_time_ms(edits.get("clip_start")?.as_str()?)?;
    let end = batch_time_ms(edits.get("clip_end")?.as_str()?)?;
    if start >= end || end > 3_600_000 || end - start > 120_000 { return None; }
    let payload = p.get("payload")?.as_object()?;
    if payload.len() != 1 { return None; }
    let clips = payload.get("clips")?.as_array()?;
    if !(2..=16).contains(&clips.len()) { return None; }
    let mut paths = std::collections::HashSet::new();
    let mut total = 0usize;
    for clip in clips {
        let c = clip.as_object()?;
        if c.len() != 2 { return None; }
        let path = c.get("path")?.as_str()?;
        let key = batch_video_path_key(path)?;
        if !paths.insert(key) { return None; }
        total = total.checked_add(path.len())?;
        let digest = c.get("clip_sha256")?.as_str()?;
        if digest.len() != 64 || !digest.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)) {
            return None;
        }
    }
    if total.checked_add(clips.len() - 1)? > 65_536 { return None; }
    Some(clips.len())
}

fn request_timeout(op: &str, params: &Value) -> Duration {
    match video_batch_count(op, params) {
        Some(count) => Duration::from_secs((30 + 20 * count as u64).min(300)),
        None => operation_timeout(op),
    }
}

fn request_limit(op: &str) -> usize {
    if workspace_op(op) { WORKSPACE_LIMIT } else { REQUEST_LIMIT }
}

fn response_limit(op: &str) -> usize {
    if workspace_op(op) { WORKSPACE_LIMIT } else { RESPONSE_LIMIT }
}

struct LimitedWriter {
    bytes: Vec<u8>,
    limit: usize,
}

impl Write for LimitedWriter {
    fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
        if bytes.len() > self.limit.saturating_sub(self.bytes.len()) {
            return Err(std::io::Error::new(std::io::ErrorKind::InvalidData, "limit"));
        }
        self.bytes.extend_from_slice(bytes);
        Ok(bytes.len())
    }

    fn flush(&mut self) -> std::io::Result<()> {
        Ok(())
    }
}

#[derive(serde::Serialize)]
struct RequestEnvelope<'a> {
    id: u64,
    op: &'a str,
    params: &'a Value,
}

fn encode_request(id: u64, op: &str, params: Value) -> Result<Vec<u8>, &'static str> {
    let mut out = LimitedWriter { bytes: Vec::new(), limit: request_limit(op) };
    serde_json::to_writer(&mut out, &RequestEnvelope { id, op, params: &params })
        .map_err(|_| "request_too_large")?;
    out.bytes.push(b'\n');
    Ok(out.bytes)
}

fn present_value<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<Value>, D::Error> {
    Value::deserialize(d).map(Some)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Envelope {
    id: u64,
    ok: bool,
    #[serde(default, deserialize_with = "present_value")]
    result: Option<Value>,
    #[serde(default, deserialize_with = "present_value")]
    error: Option<Value>,
}

fn decode_reply(bytes: &[u8], expected: u64, limit: usize) -> Result<Result<Value, String>, &'static str> {
    if bytes.len() > limit || expected == 0
        || bytes.iter().find(|b| !b.is_ascii_whitespace()) != Some(&b'{')
    {
        return Err("invalid_response");
    }
    let envelope: Envelope = serde_json::from_slice(bytes).map_err(|_| "invalid_response")?;
    if envelope.id != expected {
        return Err("stale_response");
    }
    match (envelope.ok, envelope.result, envelope.error) {
        (true, Some(value), None) if value.is_object() => Ok(Ok(value)),
        (false, None, Some(Value::String(code))) if identifier(&code, 64) => Ok(Err(code)),
        _ => Err("invalid_response"),
    }
}

fn read_frame<R: BufRead>(reader: &mut R) -> Result<Vec<u8>, ()> {
    read_delimited(reader, WORKSPACE_LIMIT)
}

fn read_delimited<R: BufRead>(reader: &mut R, limit: usize) -> Result<Vec<u8>, ()> {
    let mut frame = Vec::new();
    loop {
        let available = reader.fill_buf().map_err(|_| ())?;
        if available.is_empty() {
            return Err(());
        }
        let newline = available.iter().position(|&b| b == b'\n');
        let count = newline.unwrap_or(available.len());
        if count > limit.saturating_sub(frame.len()) {
            return Err(());
        }
        frame.extend_from_slice(&available[..count]);
        let consumed = count + if newline.is_some() { 1 } else { 0 };
        reader.consume(consumed);
        if newline.is_some() {
            return Ok(frame);
        }
    }
}

const RGB_HEADER: &[u8] = b"!sp-rgb-v1";
const RGB_HEADER_LIMIT: usize = 80;
const RGB_LIMIT: usize = 1_555_200;
const FRAME_MAX: u64 = (1u64 << 53) - 1;

#[derive(Debug, PartialEq, Eq)]
struct RgbFrame {
    id: u64,
    frame: u64,
    width: u32,
    height: u32,
    pixels: Vec<u8>,
}

#[derive(Debug, PartialEq, Eq)]
enum WireFrame {
    Line(Vec<u8>),
    Rgb(RgbFrame),
}

fn positive_decimal(bytes: &[u8]) -> Option<u64> {
    if bytes.is_empty() || bytes[0] == b'0' || !bytes.iter().all(u8::is_ascii_digit) {
        return None;
    }
    std::str::from_utf8(bytes).ok()?.parse().ok()
}

// Consume the one-use permit before allocating or reading any binary payload.
fn read_wire_frame<R: BufRead>(reader: &mut R, expected: &AtomicU64) -> Result<WireFrame, ()> {
    let first = *reader.fill_buf().map_err(|_| ())?.first().ok_or(())?;
    if first != b'!' {
        return read_frame(reader).map(WireFrame::Line);
    }
    let header = read_delimited(reader, RGB_HEADER_LIMIT)?;
    if header.as_slice() == DIRECTION_FOCUS || header.as_slice() == DIRECTION_PRESS {
        return Ok(WireFrame::Line(header));
    }
    let mut fields = header.split(|&byte| byte == b' ');
    if fields.next() != Some(RGB_HEADER) { return Err(()); }
    let id = positive_decimal(fields.next().ok_or(())?).ok_or(())?;
    let frame = positive_decimal(fields.next().ok_or(())?).ok_or(())?;
    let width = positive_decimal(fields.next().ok_or(())?).ok_or(())?;
    let height = positive_decimal(fields.next().ok_or(())?).ok_or(())?;
    let length = positive_decimal(fields.next().ok_or(())?).ok_or(())?;
    if fields.next().is_some() || frame > FRAME_MAX || !(1..=960).contains(&width)
        || !(1..=540).contains(&height) || length != width * height * 3
        || length > RGB_LIMIT as u64
    {
        return Err(());
    }
    expected.compare_exchange(id, 0, Ordering::AcqRel, Ordering::Acquire).map_err(|_| ())?;
    let mut pixels = vec![0; length as usize];
    reader.read_exact(&mut pixels).map_err(|_| ())?;
    let mut end = [0u8; 1];
    reader.read_exact(&mut end).map_err(|_| ())?;
    if end[0] != b'\n' { return Err(()); }
    Ok(WireFrame::Rgb(RgbFrame { id, frame, width: width as u32, height: height as u32, pixels }))
}

// Hosted QA can exercise the exact wire reader without launching an engine.
#[cfg(test)]
pub(crate) fn decode_live_fixture(bytes: &[u8], id: u64) -> Option<Reply> {
    if id == 0 { return None; }
    let expected = AtomicU64::new(id);
    let mut reader = std::io::Cursor::new(bytes);
    let WireFrame::Rgb(frame) = read_wire_frame(&mut reader, &expected).ok()? else { return None };
    if reader.position() != bytes.len() as u64 || expected.load(Ordering::Acquire) != 0 {
        return None;
    }
    Some(Reply {
        id,
        result: Ok(serde_json::json!({"frame": frame.frame, "width": frame.width, "height": frame.height})),
        frame_rgb: Some(frame.pixels),
    })
}

struct RgbPermit {
    expected: Arc<AtomicU64>,
    id: u64,
}

impl Drop for RgbPermit {
    fn drop(&mut self) {
        let _ = self.expected.compare_exchange(self.id, 0, Ordering::AcqRel, Ordering::Acquire);
    }
}

enum IoEvent {
    Written(bool),
    Frame(Result<WireFrame, ()>),
}

struct OwnedChild {
    child: Option<Child>,
    activity: Arc<EngineActivity>,
}

impl Drop for OwnedChild {
    fn drop(&mut self) {
        let Some(mut child) = self.child.take() else { return };
        if matches!(child.try_wait(), Ok(Some(_))) {
            return;
        }
        let _ = child.kill();
        // Only the supervisor waits here. Its activity lease remains live through reaping.
        // The UI never waits, and the post-event-loop caller supplies the deadline.
        if child.wait().is_err() {
            self.activity.mark_failed();
        }
    }
}

struct PipeConnection {
    _child: OwnedChild,
    writes: mpsc::SyncSender<Vec<u8>>,
    events: mpsc::Receiver<IoEvent>,
    rgb_expected: Arc<AtomicU64>,
    frame_rgb: Option<Vec<u8>>,
}

impl PipeConnection {
    fn launch(rgb_expected: Arc<AtomicU64>) -> Result<Self, &'static str> {
        let exe = std::env::current_exe().map_err(|_| "engine_unavailable")?;
        let dir = exe.parent().ok_or("engine_unavailable")?;
        #[cfg(windows)]
        let name = "ShadowPlayerEngine.exe";
        #[cfg(not(windows))]
        let name = "ShadowPlayerEngine";
        let mut command = Command::new(dir.join(name));
        command.arg("--native-engine").stdin(Stdio::piped())
            .stdout(Stdio::piped()).stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x08000000;
            command.creation_flags(CREATE_NO_WINDOW);
        }
        let child = command.spawn().map_err(|_| "engine_unavailable")?;
        let mut owned = OwnedChild { child: Some(child), activity: engine_activity() };
        let child = owned.child.as_mut().ok_or("engine_unavailable")?;
        let mut stdin = child.stdin.take().ok_or("engine_unavailable")?;
        let stdout = child.stdout.take().ok_or("engine_unavailable")?;
        let (writes, input) = mpsc::sync_channel::<Vec<u8>>(1);
        let (events_tx, events) = mpsc::sync_channel(4);
        let writer_events = events_tx.clone();
        thread::Builder::new().name("shadowplayer-engine-write".into()).spawn(move || {
            while let Ok(bytes) = input.recv() {
                let success = stdin.write_all(&bytes).and_then(|_| stdin.flush()).is_ok();
                if writer_events.send(IoEvent::Written(success)).is_err() || !success {
                    break;
                }
            }
        }).map_err(|_| "engine_unavailable")?;
        let reader_expected = Arc::clone(&rgb_expected);
        thread::Builder::new().name("shadowplayer-engine-read".into()).spawn(move || {
            let mut reader = BufReader::new(stdout);
            loop {
                let frame = read_wire_frame(&mut reader, &reader_expected);
                let failed = frame.is_err();
                if events_tx.send(IoEvent::Frame(frame)).is_err() || failed {
                    break;
                }
            }
        }).map_err(|_| "engine_unavailable")?;
        Ok(Self { _child: owned, writes, events, rgb_expected, frame_rgb: None })
    }
}

// The child can print a frame before the writer reports its corresponding flush.
// At most one frame may wait for that acknowledgement.
struct FrameOrder {
    write_pending: bool,
    deferred: Option<WireFrame>,
}

impl FrameOrder {
    fn new() -> Self {
        Self { write_pending: true, deferred: None }
    }

    fn accept(&mut self, event: IoEvent) -> Result<Option<WireFrame>, &'static str> {
        match event {
            IoEvent::Written(true) if self.write_pending => {
                self.write_pending = false;
                Ok(self.deferred.take())
            }
            IoEvent::Frame(Ok(bytes)) if self.write_pending && self.deferred.is_none() => {
                self.deferred = Some(bytes);
                Ok(None)
            }
            IoEvent::Frame(Ok(bytes)) if !self.write_pending => Ok(Some(bytes)),
            _ => Err("pipe_error"),
        }
    }

    fn expect_write(&mut self) {
        self.write_pending = true;
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum DirectionStage {
    Focus,
    Press,
    Final,
}

struct DirectionHandshake {
    permit: Arc<AtomicU8>,
    stage: DirectionStage,
}

enum FrameAction {
    Send(&'static [u8]),
    Complete(Result<Value, String>),
}

impl DirectionHandshake {
    fn new(permit: Arc<AtomicU8>) -> Self {
        Self { permit, stage: DirectionStage::Focus }
    }

    fn marker(&mut self, bytes: &[u8], authorized: bool) -> Option<&'static [u8]> {
        match (self.stage, bytes) {
            (DirectionStage::Focus, DIRECTION_FOCUS) => {
                self.stage = DirectionStage::Press;
                Some(if authorized && self.permit.load(Ordering::Acquire) == DIRECTION_LIVE {
                    DIRECTION_GO
                } else {
                    self.stage = DirectionStage::Final;
                    DIRECTION_STOP
                })
            }
            (DirectionStage::Press, DIRECTION_PRESS) => {
                self.stage = DirectionStage::Final;
                if !authorized {
                    let _ = self.permit.compare_exchange(DIRECTION_LIVE, DIRECTION_REVOKED,
                        Ordering::AcqRel, Ordering::Acquire);
                    return Some(DIRECTION_STOP);
                }
                // This is the sole linearization point for a press. Revocation after
                // this point must not interrupt the child's paired release.
                Some(match self.permit.compare_exchange(
                    DIRECTION_LIVE, DIRECTION_COMMITTED, Ordering::AcqRel, Ordering::Acquire,
                ) {
                    Ok(_) => DIRECTION_GO,
                    Err(_) => DIRECTION_STOP,
                })
            }
            _ => None,
        }
    }

    fn committed(&self) -> bool {
        self.stage == DirectionStage::Final
            && self.permit.load(Ordering::Acquire) == DIRECTION_COMMITTED
    }
}

// Deserialize direction success separately so duplicate status keys cannot be collapsed
// by serde_json::Value before the exact-schema check.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct DirectionSuccess {
    id: u64,
    ok: bool,
    result: DirectionStatus,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct DirectionStatus {
    status: String,
}

// OpenAI-Codex_SourceCode01: Recheck immediately before queuing a permission
// reply. A later stop can still race the child after this pipe boundary.
fn recheck_direction_answer(answer: &'static [u8], request: &Pending) -> &'static [u8] {
    if answer != DIRECTION_GO { return answer; }
    let permit_current = request.direction.as_ref().is_some_and(|permit|
        matches!(permit.load(Ordering::Acquire), DIRECTION_LIVE | DIRECTION_COMMITTED));
    if permit_current && !request.token.load(Ordering::Acquire)
        && request.direction_authority.as_ref().is_some_and(|owner| owner.current())
    {
        DIRECTION_GO
    } else {
        DIRECTION_STOP
    }
}

fn receive_frame(
    bytes: &[u8],
    request: &Pending,
    direction: &mut Option<DirectionHandshake>,
) -> Result<FrameAction, String> {
    if let Some(handshake) = direction.as_mut() {
        let authorized = if bytes == DIRECTION_FOCUS || bytes == DIRECTION_PRESS {
            !request.token.load(Ordering::Acquire)
                && request.direction_authority.as_ref().is_some_and(|owner| owner.current())
        } else { false };
        if let Some(answer) = handshake.marker(bytes, authorized) {
            return Ok(FrameAction::Send(answer));
        }
    }
    // Unknown markers, repeated markers and ordinary extra lines are not JSON replies.
    let result = decode_reply(bytes, request.id, request.response_limit)
        .map_err(|code| code.to_owned())?;
    if let (Some(gate), Ok(value)) = (direction.as_ref(), &result) {
        // Direction replies have exactly one field. Only queued commits input.
        let reply: DirectionSuccess = serde_json::from_slice(bytes)
            .map_err(|_| "invalid_response".to_owned())?;
        if reply.id != request.id || !reply.ok || !value.is_object() {
            return Err("invalid_response".into());
        }
        match reply.result.status.as_str() {
            "queued" if gate.committed() => {}
            "rejected" | "unknown" => {}
            _ => return Err("invalid_response".into()),
        }
    }
    Ok(FrameAction::Complete(result))
}

impl Connection for PipeConnection {
    fn take_frame_rgb(&mut self) -> Option<Vec<u8>> { self.frame_rgb.take() }

    fn transact(&mut self, request: &Pending) -> Result<Value, String> {
        self.frame_rgb = None;
        // Unsolicited output, including a prior duplicate response, poisons the pipe.
        if !matches!(self.events.try_recv(), Err(mpsc::TryRecvError::Empty)) {
            return Err("invalid_response".into());
        }
        if request.token.load(Ordering::Acquire) {
            return Err("cancelled".into());
        }
        if Instant::now() >= request.deadline {
            return Err("request_timeout".into());
        }
        let _rgb_permit = if request.rgb {
            if request.id == 0 || self.rgb_expected.compare_exchange(
                0, request.id, Ordering::AcqRel, Ordering::Acquire,
            ).is_err() { return Err("invalid_response".into()); }
            Some(RgbPermit { expected: Arc::clone(&self.rgb_expected), id: request.id })
        } else { None };
        // Cancellation may race the permit installation.
        if request.token.load(Ordering::Acquire) { return Err("cancelled".into()); }
        self.writes.try_send(request.bytes.clone()).map_err(|_| "pipe_error".to_string())?;
        let mut order = FrameOrder::new();
        let mut direction = request.direction.as_ref().map(|permit| {
            DirectionHandshake::new(Arc::clone(permit))
        });
        let mut deadline = request.deadline;
        loop {
            if request.token.load(Ordering::Acquire) {
                return Err("cancelled".into());
            }
            let now = Instant::now();
            if now >= deadline {
                return Err("request_timeout".into());
            }
            match self.events.recv_timeout(TICK.min(deadline - now)) {
                Ok(event) => {
                    if let Some(frame) = order.accept(event).map_err(str::to_owned)? {
                        if request.token.load(Ordering::Acquire) { return Err("cancelled".into()); }
                        let bytes = match frame {
                            WireFrame::Line(bytes) => bytes,
                            WireFrame::Rgb(rgb) => {
                                if !request.rgb || rgb.id != request.id {
                                    return Err("invalid_response".into());
                                }
                                self.frame_rgb = Some(rgb.pixels);
                                return Ok(serde_json::json!({
                                    "frame": rgb.frame, "width": rgb.width, "height": rgb.height
                                }));
                            }
                        };
                        match receive_frame(&bytes, request, &mut direction)? {
                            FrameAction::Send(answer) => {
                                let answer = recheck_direction_answer(answer, request);
                                self.writes.try_send(answer.to_vec())
                                    .map_err(|_| "pipe_error".to_string())?;
                                order.expect_write();
                                if direction.as_ref().is_some_and(DirectionHandshake::committed) {
                                    // Give the committed release and its reply a bounded window.
                                    deadline = Instant::now() + Duration::from_secs(30);
                                }
                            }
                            FrameAction::Complete(result) => {
                                // A live success is binary only; JSON remains valid for errors.
                                if request.rgb && result.is_ok() { return Err("invalid_response".into()); }
                                return result;
                            }
                        }
                    }
                }
                Err(mpsc::RecvTimeoutError::Disconnected) => return Err("pipe_error".into()),
                Err(mpsc::RecvTimeoutError::Timeout) => {}
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::io::Cursor;
    use std::sync::atomic::AtomicUsize;

    // OpenAI-Codex_SourceCode03: synthetic request shapes do not access media.
    fn batch_request(count: usize) -> Value {
        let mut edits = serde_json::Map::new();
        for key in ["clip_start", "clip_end", "region_left", "region_top",
            "region_right", "region_bottom", "mask_left", "mask_top", "mask_right", "mask_bottom",
            "annotation_time", "annotation_label", "annotation_value", "configuration_name",
            "configuration_value", "catalog_query", "sync_source_clip", "sync_target_clip",
            "sync_source_time", "sync_target_time", "transfer_path", "annotation_input_time"] {
            edits.insert(key.into(), serde_json::json!(""));
        }
        edits.insert("clip_start".into(), serde_json::json!("0"));
        edits.insert("clip_end".into(), serde_json::json!("120000"));
        let clips: Vec<_> = (0..count).map(|i| {
            #[cfg(windows)]
            let path = format!(r"C:\Videos\clip{i}.mp4");
            #[cfg(not(windows))]
            let path = format!("/videos/clip{i}.mp4");
            serde_json::json!({"path":path, "clip_sha256":"a".repeat(64)})
        }).collect();
        serde_json::json!({"action":"add-clips", "value":"", "edits":edits,
            "language":"en-US", "game_id":"a".repeat(32), "payload":{"clips":clips}})
    }

    #[test]
    fn selecting_a_video_moment_does_not_extend_a_batch_deadline() {
        let mut p = batch_request(2);
        p["action"] = serde_json::json!("select-moment");
        p["value"] = serde_json::json!("0");
        p["payload"] = serde_json::json!({});
        assert_eq!(video_batch_count("workspace_video", &p), None);
        assert_eq!(request_timeout("workspace_video", &p), Duration::from_secs(30));
    }

    #[test]
    fn video_batch_deadlines_require_the_exact_request() {
        for count in [2, 3, 16] {
            let p = batch_request(count);
            assert_eq!(video_batch_count("workspace_video", &p), Some(count));
            assert_eq!(request_timeout("workspace_video", &p),
                Duration::from_secs((30 + 20 * count as u64).min(300)));
            assert_eq!(request_timeout("workspace_other", &p), Duration::from_secs(30));
        }
        for count in [0, 1, 17] {
            assert_eq!(request_timeout("workspace_video", &batch_request(count)), Duration::from_secs(30));
        }
        let original = batch_request(2);
        let mut invalid = Vec::new();
        let mut p = original.clone(); p["edits"]["video_path"] = serde_json::json!(""); invalid.push(p);
        let mut p = original.clone(); p["edits"].as_object_mut().unwrap().remove("transfer_path"); invalid.push(p);
        let mut p = original.clone(); p["edits"].as_object_mut().unwrap().remove("annotation_input_time"); invalid.push(p);
        let mut p = original.clone(); p["edits"]["annotation_input_time"] = serde_json::json!(true); invalid.push(p);
        let mut p = original.clone(); p["value"] = serde_json::json!("unexpected"); invalid.push(p);
        let mut p = original.clone(); p["game_id"] = serde_json::json!(true); invalid.push(p);
        let mut p = original.clone(); p["language"] = serde_json::json!("xx"); invalid.push(p);
        let mut p = original.clone(); p["edits"]["clip_end"] = serde_json::json!("120001"); invalid.push(p);
        let mut p = original.clone(); p["payload"]["clips"][1] = p["payload"]["clips"][0].clone(); invalid.push(p);
        let mut p = original.clone(); p["payload"]["clips"][0]["path"] = serde_json::json!("../clip.mp4"); invalid.push(p);
        let mut p = original.clone(); p["payload"]["clips"][0]["clip_sha256"] = serde_json::json!("A".repeat(64)); invalid.push(p);
        let mut p = original.clone(); p["payload"]["extra"] = serde_json::json!(1); invalid.push(p);
        for p in invalid {
            assert_eq!(request_timeout("workspace_video", &p), Duration::from_secs(30));
        }
    }

    #[test]
    fn transfer_deadlines_are_exact_and_bounded() {
        for op in ["train", "workspace_import_plan", "workspace_export_plan"] {
            assert_eq!(operation_timeout(op), Duration::from_secs(120));
        }
        assert_eq!(operation_timeout("workspace_transfer_apply"), Duration::from_secs(300));
        for op in [
            "workspace_transfer_cancel", "workspace_reload_file", "workspace_save",
            "workspace_import_planx", "Workspace_import_plan", "workspace_transfer_appl",
            "monitor_direction", "update_check", "ping", "",
        ] {
            assert_eq!(operation_timeout(op), Duration::from_secs(30), "{op}");
        }
    }

    #[test]
    fn confirmed_transfer_is_not_cancelled_and_failed_reply_is_unknown() {
        let (sender, receiver) = mpsc::channel();
        let mut worker = Worker::default();
        worker.active = Some(1);
        worker.transfer_apply = true;
        worker.replies = Some(receiver);
        worker.cancel();
        assert!(worker.busy());
        assert!(!worker.token.load(Ordering::Acquire));
        sender.send(Reply { id: 1, result: Err("request_timeout".into()), frame_rgb: None }).unwrap();
        let reply = worker.poll().unwrap();
        assert_eq!(reply.result, Err("outcome_unknown".into()));
        assert!(!worker.busy());
    }

    fn direction_request(permit: Option<Arc<AtomicU8>>) -> Pending {
        Pending {
            id: 1,
            bytes: Vec::new(),
            token: Arc::new(AtomicBool::new(false)),
            deadline: Instant::now() + Duration::from_secs(30),
            response_limit: RESPONSE_LIMIT,
            direction: permit,
            direction_authority: Some(Arc::new(TestDirectionAuthority)),
            rgb: false,
        }
    }

    fn sent(action: Result<FrameAction, String>, expected: &[u8]) {
        match action {
            Ok(FrameAction::Send(bytes)) => assert_eq!(bytes, expected),
            _ => panic!("expected a direction gate reply"),
        }
    }

    #[test]
    fn direction_gates_commit_once_and_only_after_focus() {
        let permit = Arc::new(AtomicU8::new(DIRECTION_LIVE));
        let request = direction_request(Some(Arc::clone(&permit)));
        let mut gate = Some(DirectionHandshake::new(Arc::clone(&permit)));
        let success = br#"{"id":1,"ok":true,"result":{"status":"queued"}}"#;
        let rejected = br#"{"id":1,"ok":false,"error":"not_authorized"}"#;
        assert!(receive_frame(DIRECTION_PRESS, &request, &mut gate).is_err());
        assert!(receive_frame(success, &request, &mut gate).is_err());
        assert!(matches!(receive_frame(rejected, &request, &mut gate),
            Ok(FrameAction::Complete(Err(_)))));
        sent(receive_frame(DIRECTION_FOCUS, &request, &mut gate), DIRECTION_GO);
        assert_eq!(permit.load(Ordering::Acquire), DIRECTION_LIVE);
        assert!(receive_frame(DIRECTION_FOCUS, &request, &mut gate).is_err());
        sent(receive_frame(DIRECTION_PRESS, &request, &mut gate), DIRECTION_GO);
        assert_eq!(permit.load(Ordering::Acquire), DIRECTION_COMMITTED);
        assert!(receive_frame(DIRECTION_PRESS, &request, &mut gate).is_err());
        assert!(matches!(receive_frame(success, &request, &mut gate),
            Ok(FrameAction::Complete(Ok(_)))));
    }

    #[test]
    fn direction_reply_rechecks_authority_before_enqueue() {
        struct Revocable(Arc<AtomicBool>);
        impl DirectionAuthority for Revocable {
            fn current(&self) -> bool { self.0.load(Ordering::Acquire) }
        }
        let valid = Arc::new(AtomicBool::new(true));
        let permit = Arc::new(AtomicU8::new(DIRECTION_LIVE));
        let mut request = direction_request(Some(Arc::clone(&permit)));
        request.direction_authority = Some(Arc::new(Revocable(Arc::clone(&valid))));
        assert_eq!(recheck_direction_answer(DIRECTION_GO, &request), DIRECTION_GO);
        valid.store(false, Ordering::Release);
        assert_eq!(recheck_direction_answer(DIRECTION_GO, &request), DIRECTION_STOP);
        valid.store(true, Ordering::Release);
        permit.store(DIRECTION_REVOKED, Ordering::Release);
        assert_eq!(recheck_direction_answer(DIRECTION_GO, &request), DIRECTION_STOP);
        permit.store(DIRECTION_COMMITTED, Ordering::Release);
        request.token.store(true, Ordering::Release);
        assert_eq!(recheck_direction_answer(DIRECTION_GO, &request), DIRECTION_STOP);
    }

    #[test]
    fn direction_refuses_lost_authority_at_the_final_checkpoint() {
        struct Revocable(Arc<AtomicBool>);
        impl DirectionAuthority for Revocable {
            fn current(&self) -> bool { self.0.load(Ordering::Acquire) }
        }
        let valid = Arc::new(AtomicBool::new(true));
        let permit = Arc::new(AtomicU8::new(DIRECTION_LIVE));
        let mut request = direction_request(Some(Arc::clone(&permit)));
        request.direction_authority = Some(Arc::new(Revocable(Arc::clone(&valid))));
        let mut gate = Some(DirectionHandshake::new(Arc::clone(&permit)));
        sent(receive_frame(DIRECTION_FOCUS, &request, &mut gate), DIRECTION_GO);
        valid.store(false, Ordering::Release);
        sent(receive_frame(DIRECTION_PRESS, &request, &mut gate), DIRECTION_STOP);
        assert_eq!(permit.load(Ordering::Acquire), DIRECTION_REVOKED);
        assert!(!gate.as_ref().unwrap().committed());
    }

    #[test]
    fn direction_status_validates_exact_schema_at_every_gate() {
        for stage in 0..=2 {
            let permit = Arc::new(AtomicU8::new(DIRECTION_LIVE));
            let request = direction_request(Some(Arc::clone(&permit)));
            let mut gate = Some(DirectionHandshake::new(Arc::clone(&permit)));
            for marker in [DIRECTION_FOCUS, DIRECTION_PRESS].into_iter().take(stage) {
                sent(receive_frame(marker, &request, &mut gate), DIRECTION_GO);
            }
            for status in ["rejected", "unknown", "queued"] {
                let frame = serde_json::to_vec(&json!({
                    "id": 1, "ok": true, "result": {"status": status}
                })).unwrap();
                let result = receive_frame(&frame, &request, &mut gate);
                if status == "queued" && stage < 2 {
                    assert!(result.is_err());
                } else {
                    match result {
                        Ok(FrameAction::Complete(Ok(value))) => {
                            assert_eq!(value, json!({"status": status}));
                        }
                        _ => panic!("expected a valid direction status"),
                    }
                }
            }
            assert!(receive_frame(
                br#"{"id":1,"ok":true,"result":{"status":"rejected","status":"rejected"}}"#,
                &request, &mut gate,
            ).is_err());
            for value in [
                json!({}), json!({"status": null}), json!({"status": 1}),
                json!({"status": "other"}), json!({"status": "queued", "extra": true}),
                json!({"status": "rejected", "extra": null}),
            ] {
                let frame = serde_json::to_vec(&json!({
                    "id": 1, "ok": true, "result": value
                })).unwrap();
                assert!(receive_frame(&frame, &request, &mut gate).is_err());
            }
        }

        for stage in 0..=1 {
            let permit = Arc::new(AtomicU8::new(DIRECTION_LIVE));
            let request = direction_request(Some(Arc::clone(&permit)));
            let mut gate = Some(DirectionHandshake::new(Arc::clone(&permit)));
            if stage == 1 {
                sent(receive_frame(DIRECTION_FOCUS, &request, &mut gate), DIRECTION_GO);
            }
            let mut worker = Worker::default();
            worker.active = Some(1);
            worker.direction = Some(permit);
            worker.revoke_direction();
            assert!(matches!(receive_frame(
                br#"{"id":1,"ok":true,"result":{"status":"rejected"}}"#, &request, &mut gate,
            ), Ok(FrameAction::Complete(Ok(_)))));
            assert!(matches!(receive_frame(
                br#"{"id":1,"ok":true,"result":{"status":"unknown"}}"#, &request, &mut gate,
            ), Ok(FrameAction::Complete(Ok(_)))));
            assert!(receive_frame(
                br#"{"id":1,"ok":true,"result":{"status":"queued"}}"#, &request, &mut gate,
            ).is_err());
        }
    }

    #[test]
    fn direction_revocation_preserves_committed_release_and_never_commits_early() {
        for revoke_after_focus in [false, true] {
            let permit = Arc::new(AtomicU8::new(DIRECTION_LIVE));
            let request = direction_request(Some(Arc::clone(&permit)));
            let mut gate = Some(DirectionHandshake::new(Arc::clone(&permit)));
            let mut worker = Worker::default();
            worker.active = Some(1);
            worker.direction = Some(Arc::clone(&permit));
            if revoke_after_focus {
                sent(receive_frame(DIRECTION_FOCUS, &request, &mut gate), DIRECTION_GO);
            }
            worker.cancel();
            assert_eq!(permit.load(Ordering::Acquire), DIRECTION_REVOKED);
            assert!(!worker.token.load(Ordering::Acquire));
            assert!(worker.busy());
            let marker = if revoke_after_focus { DIRECTION_PRESS } else { DIRECTION_FOCUS };
            sent(receive_frame(marker, &request, &mut gate), DIRECTION_STOP);
            assert!(receive_frame(br#"{"id":1,"ok":true,"result":{"status":"queued"}}"#,
                &request, &mut gate).is_err());
            assert!(matches!(receive_frame(br#"{"id":1,"ok":false,"error":"cancelled"}"#,
                &request, &mut gate), Ok(FrameAction::Complete(Err(_)))));
            worker.close();
            assert!(!worker.token.load(Ordering::Acquire));
        }
        let permit = Arc::new(AtomicU8::new(DIRECTION_LIVE));
        let request = direction_request(Some(Arc::clone(&permit)));
        let mut gate = Some(DirectionHandshake::new(Arc::clone(&permit)));
        let mut worker = Worker::default();
        worker.active = Some(1);
        worker.direction = Some(Arc::clone(&permit));
        sent(receive_frame(DIRECTION_FOCUS, &request, &mut gate), DIRECTION_GO);
        sent(receive_frame(DIRECTION_PRESS, &request, &mut gate), DIRECTION_GO);
        worker.revoke_direction();
        worker.close();
        assert_eq!(permit.load(Ordering::Acquire), DIRECTION_COMMITTED);
        assert!(!request.token.load(Ordering::Acquire));
        assert!(!worker.token.load(Ordering::Acquire));
        assert!(matches!(receive_frame(br#"{"id":1,"ok":true,"result":{"status":"queued"}}"#,
            &request, &mut gate), Ok(FrameAction::Complete(Ok(_)))));
    }

    fn line(bytes: &[u8]) -> WireFrame { WireFrame::Line(bytes.to_vec()) }

    #[test]
    fn pipe_order_accepts_flush_races_but_not_extra_frames_or_markers() {
        let mut order = FrameOrder::new();
        assert_eq!(order.accept(IoEvent::Frame(Ok(line(DIRECTION_FOCUS)))), Ok(None));
        assert_eq!(order.accept(IoEvent::Written(true)), Ok(Some(line(DIRECTION_FOCUS))));
        order.expect_write();
        assert_eq!(order.accept(IoEvent::Written(true)), Ok(None));
        assert_eq!(order.accept(IoEvent::Frame(Ok(line(DIRECTION_PRESS)))),
            Ok(Some(line(DIRECTION_PRESS))));
        order.expect_write();
        assert_eq!(order.accept(IoEvent::Frame(Ok(line(b"{}")))), Ok(None));
        assert_eq!(order.accept(IoEvent::Frame(Ok(line(b"extra")))), Err("pipe_error"));
        assert_eq!(order.accept(IoEvent::Written(true)), Ok(Some(line(b"{}"))));
        assert_eq!(order.accept(IoEvent::Written(true)), Err("pipe_error"));
        assert_eq!(order.accept(IoEvent::Written(false)), Err("pipe_error"));
        assert_eq!(order.accept(IoEvent::Frame(Err(()))), Err("pipe_error"));

        let request = direction_request(None);
        let mut ordinary = None;
        for marker in [DIRECTION_FOCUS, DIRECTION_PRESS, DIRECTION_GO, DIRECTION_STOP] {
            assert!(receive_frame(marker, &request, &mut ordinary).is_err());
        }
        assert!(matches!(receive_frame(br#"{"id":1,"ok":true,"result":{}}"#,
            &request, &mut ordinary), Ok(FrameAction::Complete(Ok(_)))));
        assert!(receive_frame(br#"{"id":2,"ok":true,"result":{}}"#,
            &request, &mut ordinary).is_err());
    }

    #[test]
    fn validates_operations_and_sizes() {
        for op in ["ping", "train", "export_zip", "load_zip", "monitor_read", "workspace_list",
            "update_check", "profile_save", "devices_list", "monitor_still", "monitor_visual_feature",
            "visual_add", "visual_remove", "visual_open", "visual_export", "visual_recognize"] {
            assert!(valid_op(op));
        }
        for op in ["", "Ping", "monitor_", "monitor__read", "other_read", "ping_more", "a/b",
            "visual_", "visual_unknown", "visual_add_extra", "Visual_add"] {
            assert!(!valid_op(op));
        }
        assert!(encode_request(1, "ping", json!({})).unwrap().ends_with(b"\n"));
        assert_eq!(encode_request(1, "train", json!({"data": "x".repeat(REQUEST_LIMIT)})),
            Err("request_too_large"));
        let mut worker = Worker::default();
        assert!(worker.thread.is_none());
        assert_eq!(worker.submit("ping", Value::Null), Err("invalid_request"));
        worker.close();
        assert_eq!(worker.submit("ping", json!({})), Err("worker_closed"));
    }

    #[test]
    fn workspace_limits_preserve_multilingual_and_escaped_documents() {
        let unit = "繁體中文\"\\\n";
        let mut document = unit.repeat((4 * 1024 * 1024) / unit.len());
        document.push_str(&"x".repeat(4 * 1024 * 1024 - document.len()));
        let params = json!({"value": document, "confirmed": true});
        let frame = encode_request(1, "workspace_save", params.clone()).unwrap();
        assert!(frame.len() > 4 * 1024 * 1024 && frame.len() <= WORKSPACE_LIMIT + 1);
        let decoded: Value = serde_json::from_slice(&frame[..frame.len() - 1]).unwrap();
        assert_eq!(decoded["params"], params);
        assert_eq!(encode_request(1, "train", params), Err("request_too_large"));
        assert_eq!(encode_request(1, "workspace_save", json!({"value": "x".repeat(WORKSPACE_LIMIT)})),
            Err("request_too_large"));
        assert_eq!(request_limit("workspace_save"), WORKSPACE_LIMIT);
        assert_eq!(request_limit("workspace_"), REQUEST_LIMIT);
        assert_eq!(request_limit("monitor_read"), REQUEST_LIMIT);
        assert_eq!(request_limit("visual_add"), REQUEST_LIMIT);
        assert_eq!(response_limit("visual_recognize"), RESPONSE_LIMIT);
        assert_eq!(response_limit("workspace_open"), WORKSPACE_LIMIT);
        assert_eq!(response_limit("ping"), RESPONSE_LIMIT);
    }

    #[test]
    fn response_limit_is_scoped_to_workspace() {
        let frame = serde_json::to_vec(&json!({
            "id": 1, "ok": true, "result": {"document": "x".repeat(RESPONSE_LIMIT)}
        })).unwrap();
        assert!(frame.len() > RESPONSE_LIMIT && frame.len() < WORKSPACE_LIMIT);
        assert!(decode_reply(&frame, 1, response_limit("workspace_open")).is_ok());
        assert_eq!(decode_reply(&frame, 1, response_limit("ping")), Err("invalid_response"));
        let mut line = frame;
        line.push(b'\n');
        assert!(read_frame(&mut Cursor::new(line)).is_ok());
    }

    #[test]
    fn rejects_ambiguous_stale_and_oversized_envelopes() {
        assert_eq!(decode_reply(br#"{"id":1,"ok":true,"result":{}}"#, 1, RESPONSE_LIMIT),
            Ok(Ok(json!({}))));
        assert_eq!(decode_reply(br#"{"id":1,"ok":false,"error":"bad_input"}"#, 1, RESPONSE_LIMIT),
            Ok(Err("bad_input".into())));
        assert_eq!(decode_reply(br#"{"id":2,"ok":true,"result":{}}"#, 1, RESPONSE_LIMIT), Err("stale_response"));
        for bytes in [
            br#"{"id":1,"id":1,"ok":true,"result":{}}"#.as_slice(),
            br#"[1,true,{}]"#,
            br#"{"id":1,"ok":true,"result":{},"extra":0}"#,
            br#"{"id":1,"ok":true,"result":{},"error":null}"#,
            br#"{"id":1,"ok":false,"result":null,"error":"bad"}"#,
            br#"{"id":1,"ok":true,"result":null}"#,
            br#"{"id":1,"ok":false,"error":"private text"}"#,
        ] {
            assert_eq!(decode_reply(bytes, 1, RESPONSE_LIMIT), Err("invalid_response"));
        }
        assert_eq!(decode_reply(&vec![b' '; RESPONSE_LIMIT + 1], 1, RESPONSE_LIMIT), Err("invalid_response"));
    }

    #[test]
    fn frame_reader_is_bounded_and_requires_newline() {
        let mut reader = Cursor::new(b"{}\n{}\n");
        assert_eq!(read_frame(&mut reader), Ok(b"{}".to_vec()));
        assert_eq!(read_frame(&mut reader), Ok(b"{}".to_vec()));
        assert!(read_frame(&mut reader).is_err());
        assert!(read_frame(&mut Cursor::new(b"{}")).is_err());
        let mut oversized = vec![b'x'; WORKSPACE_LIMIT + 1];
        oversized.push(b'\n');
        assert!(read_frame(&mut Cursor::new(oversized)).is_err());
    }

    fn rgb_fixture(id: &str, frame: &str, width: &str, height: &str, length: &str, pixels: &[u8]) -> Vec<u8> {
        let mut bytes = format!("!sp-rgb-v1 {id} {frame} {width} {height} {length}\n").into_bytes();
        bytes.extend_from_slice(pixels);
        bytes.push(b'\n');
        bytes
    }

    #[test]
    fn live_rgb_is_typed_bounded_and_preserves_all_bytes() {
        let pixels = [0, b'\n', b'\r', 255, b'!', 0];
        let bytes = rgb_fixture("7", "9007199254740991", "2", "1", "6", &pixels);
        let reply = decode_live_fixture(&bytes, 7).unwrap();
        assert_eq!(reply.id, 7);
        assert_eq!(reply.result, Ok(json!({"frame": 9007199254740991u64, "width": 2, "height": 1})));
        assert_eq!(reply.frame_rgb.as_deref(), Some(pixels.as_slice()));
        assert!(decode_live_fixture(&bytes, 0).is_none());
        assert!(decode_live_fixture(&bytes, 8).is_none());
        for end in 0..bytes.len() {
            assert!(decode_live_fixture(&bytes[..end], 7).is_none());
        }
        let mut extra = bytes.clone();
        extra.extend_from_slice(b"{}\n");
        assert!(decode_live_fixture(&extra, 7).is_none());
        let mut wrong_end = bytes;
        *wrong_end.last_mut().unwrap() = b'\r';
        assert!(decode_live_fixture(&wrong_end, 7).is_none());
    }

    #[test]
    fn live_rgb_rejects_bad_headers_before_reading_payload() {
        for (id, frame, width, height, length) in [
            ("0", "1", "1", "1", "3"), ("01", "1", "1", "1", "3"),
            ("-1", "1", "1", "1", "3"), ("+1", "1", "1", "1", "3"),
            ("18446744073709551616", "1", "1", "1", "3"),
            ("1", "0", "1", "1", "3"), ("1", "9007199254740992", "1", "1", "3"),
            ("1", "1", "0", "1", "3"), ("1", "1", "961", "1", "2883"),
            ("1", "1", "1", "541", "1623"), ("1", "1", "1", "1", "2"),
            ("1", "1", "1", "1", "03"), ("1", "1", "1", "1", "18446744073709551615"),
        ] {
            let bytes = rgb_fixture(id, frame, width, height, length, &[1, 2, 3]);
            let mut reader = std::io::Cursor::new(bytes.as_slice());
            assert!(read_wire_frame(&mut reader, &AtomicU64::new(1)).is_err());
            assert!(reader.position() <= bytes.iter().position(|&byte| byte == b'\n').unwrap() as u64 + 1);
        }
        for header in [
            b"!sp-rgb-v1 1 1 1 1 3 \n".as_slice(),
            b"!sp-rgb-v1 1  1 1 1 3\n".as_slice(),
            b"!sp-rgb-v1 1 1 1 1 3\r\n".as_slice(),
            b"!sp-rgb-v2 1 1 1 1 3\n".as_slice(),
        ] {
            assert!(decode_live_fixture(header, 1).is_none());
        }
        let mut long = vec![b'!'; RGB_HEADER_LIMIT + 1];
        long.push(b'\n');
        assert!(decode_live_fixture(&long, 1).is_none());
    }

    #[test]
    fn live_rgb_requires_one_live_id_and_never_accepts_json_success() {
        let bytes = rgb_fixture("1", "1", "1", "1", "3", &[1, 2, 3]);
        let expected = AtomicU64::new(0);
        let mut reader = std::io::Cursor::new(bytes.as_slice());
        assert!(read_wire_frame(&mut reader, &expected).is_err());
        assert_eq!(reader.position(), b"!sp-rgb-v1 1 1 1 1 3\n".len() as u64);
        expected.store(1, Ordering::Release);
        let mut reader = std::io::Cursor::new(bytes.as_slice());
        assert!(matches!(read_wire_frame(&mut reader, &expected), Ok(WireFrame::Rgb(_))));
        assert_eq!(expected.load(Ordering::Acquire), 0);
        let mut again = std::io::Cursor::new(bytes.as_slice());
        assert!(read_wire_frame(&mut again, &expected).is_err());
        let error = b"{\"id\":1,\"ok\":false,\"error\":\"cancelled\"}\n";
        let mut reader = std::io::Cursor::new(error.as_slice());
        let WireFrame::Line(line) = read_wire_frame(&mut reader, &expected).unwrap() else { panic!("expected JSON") };
        assert_eq!(decode_reply(&line, 1, RESPONSE_LIMIT), Ok(Err("cancelled".into())));
        assert!(decode_live_fixture(error, 1).is_none());
        assert!(decode_live_fixture(b"{\"id\":1,\"ok\":true,\"result\":{}}\n", 1).is_none());
    }

    #[test]
    fn live_rgb_cancel_and_permit_drop_revoke_the_reader() {
        let mut worker = Worker::default();
        worker.active = Some(1);
        worker.rgb_expected.store(1, Ordering::Release);
        let permit = RgbPermit { expected: Arc::clone(&worker.rgb_expected), id: 1 };
        worker.cancel();
        assert_eq!(worker.rgb_expected.load(Ordering::Acquire), 0);
        let bytes = rgb_fixture("1", "1", "1", "1", "3", &[1, 2, 3]);
        assert!(read_wire_frame(&mut std::io::Cursor::new(bytes), &worker.rgb_expected).is_err());
        worker.rgb_expected.store(2, Ordering::Release);
        drop(permit);
        assert_eq!(worker.rgb_expected.load(Ordering::Acquire), 2);
        drop(RgbPermit { expected: Arc::clone(&worker.rgb_expected), id: 2 });
        assert_eq!(worker.rgb_expected.load(Ordering::Acquire), 0);
        assert_eq!(worker.submit("monitor_frame_rgb", json!({"extra": true})), Err("invalid_request"));
    }

    struct Fake {
        count: Arc<AtomicUsize>,
        dropped: Arc<AtomicUsize>,
        wait: bool,
    }

    impl Connection for Fake {
        fn transact(&mut self, request: &Pending) -> Result<Value, String> {
            self.count.fetch_add(1, Ordering::SeqCst);
            if self.wait {
                while !request.token.load(Ordering::Acquire) && Instant::now() < request.deadline {
                    thread::sleep(TICK);
                }
                return Err("cancelled".into());
            }
            Ok(json!({"id": request.id}))
        }
    }

    impl Drop for Fake {
        fn drop(&mut self) {
            self.dropped.fetch_add(1, Ordering::SeqCst);
        }
    }

    fn until(mut condition: impl FnMut() -> bool) {
        let deadline = Instant::now() + Duration::from_secs(3);
        while !condition() {
            assert!(Instant::now() < deadline, "fake bridge timed out");
            thread::sleep(TICK);
        }
    }

    #[test]
    fn shutdown_tracks_launch_and_rejects_cancelled_work() {
        let activity = Arc::new(EngineActivity::default());
        assert!(activity.wait(Duration::ZERO));
        let calls = Arc::new(AtomicUsize::new(0));
        let drops = Arc::new(AtomicUsize::new(0));
        let (started_tx, started_rx) = mpsc::channel();
        let (release_tx, release_rx) = mpsc::channel();
        let (c, d) = (Arc::clone(&calls), Arc::clone(&drops));
        let mut worker = Worker::default();
        worker.start_tracked(Box::new(move || {
            started_tx.send(()).map_err(|_| "engine_unavailable")?;
            release_rx.recv().map_err(|_| "engine_unavailable")?;
            Ok(Box::new(Fake { count: Arc::clone(&c), dropped: Arc::clone(&d), wait: false }))
        }), Arc::clone(&activity)).unwrap();
        worker.submit("ping", json!({})).unwrap();
        started_rx.recv_timeout(Duration::from_secs(3)).unwrap();
        worker.close();
        assert!(!activity.wait(Duration::ZERO));
        release_tx.send(()).unwrap();
        assert!(activity.wait(Duration::from_secs(3)));
        assert_eq!(calls.load(Ordering::SeqCst), 0);
        assert_eq!(drops.load(Ordering::SeqCst), 1);
    }

    #[test]
    fn shutdown_reports_unconfirmed_reaping() {
        let activity = Arc::new(EngineActivity::default());
        let lease = activity.begin();
        assert!(!activity.wait(Duration::ZERO));
        activity.mark_failed();
        drop(lease);
        assert!(!activity.wait(Duration::ZERO));
    }

    #[test]
    fn idle_cancel_and_close_release_the_owned_connection() {
        let calls = Arc::new(AtomicUsize::new(0));
        let drops = Arc::new(AtomicUsize::new(0));
        let launches = Arc::new(AtomicUsize::new(0));
        let (c, d, l) = (Arc::clone(&calls), Arc::clone(&drops), Arc::clone(&launches));
        let mut worker = Worker::default();
        worker.start_tracked(Box::new(move || {
            l.fetch_add(1, Ordering::SeqCst);
            Ok(Box::new(Fake { count: Arc::clone(&c), dropped: Arc::clone(&d), wait: false }))
        }), Arc::new(EngineActivity::default())).unwrap();
        worker.submit("ping", json!({})).unwrap();
        let mut reply = None;
        until(|| { reply = worker.poll(); reply.is_some() });
        assert!(reply.unwrap().result.is_ok());
        worker.cancel();
        until(|| drops.load(Ordering::SeqCst) == 1);
        worker.submit("ping", json!({})).unwrap();
        let mut reply = None;
        until(|| { reply = worker.poll(); reply.is_some() });
        assert!(reply.unwrap().result.is_ok());
        assert_eq!(launches.load(Ordering::SeqCst), 2);
        worker.close();
        until(|| drops.load(Ordering::SeqCst) == 2);
        assert!(!worker.busy());
    }

    #[test]
    fn reuses_connection_and_discards_cancelled_generation() {
        let calls = Arc::new(AtomicUsize::new(0));
        let drops = Arc::new(AtomicUsize::new(0));
        let launches = Arc::new(AtomicUsize::new(0));
        let mut worker = Worker::default();
        let (c, d, l) = (Arc::clone(&calls), Arc::clone(&drops), Arc::clone(&launches));
        worker.start_tracked(Box::new(move || {
            let first = l.fetch_add(1, Ordering::SeqCst) == 0;
            Ok(Box::new(Fake { count: Arc::clone(&c), dropped: Arc::clone(&d), wait: first }))
        }), Arc::new(EngineActivity::default())).unwrap();
        let first = worker.submit("ping", json!({})).unwrap();
        assert_eq!(worker.submit("ping", json!({})), Err("worker_busy"));
        until(|| calls.load(Ordering::SeqCst) == 1);
        worker.cancel();
        let second = worker.submit("ping", json!({})).unwrap();
        assert!(second > first);
        let mut reply = None;
        until(|| { reply = worker.poll(); reply.is_some() });
        let reply = reply.unwrap();
        assert_eq!(reply.id, second);
        assert_eq!(reply.result, Ok(json!({"id": second})));
        let third = worker.submit("ping", json!({})).unwrap();
        let mut reply = None;
        until(|| { reply = worker.poll(); reply.is_some() });
        assert_eq!(reply.unwrap().id, third);
        assert_eq!(launches.load(Ordering::SeqCst), 2);
        worker.close();
        until(|| drops.load(Ordering::SeqCst) == 2);
    }
}

#[cfg(all(test, any(windows, target_os = "linux")))]
mod hosted_direction_pipe_proof {
    //! Hosted-only Rust-to-Python pipe evidence. OpenAI-Codex_native111_hosted_evidence
    use super::*;
    use std::path::Path;
    use std::process::Command;

    // This fixed child only exercises the real checkpoint. It never creates an
    // adapter, enters the engine dispatcher, or accesses a window or input device.
    const CHILD: &str = r#"
import sys
sys.path.insert(0, sys.argv[1])
from shadowplayer_worker.app.native_direction import _direction_checkpoint
focus = _direction_checkpoint("focus")
press = _direction_checkpoint("press") if focus else False
receipt = (b'{"id":1,"ok":true,"result":{"status":"queued"}}\n'
           if focus and press else b'{"id":1,"ok":true,"result":{"status":"rejected"}}\n')
sys.stdout.buffer.write(receipt)
sys.stdout.buffer.flush()
"#;

    #[derive(Clone, Copy)]
    enum Case {
        Allow,
        CancelBeforeFocus,
        RevokeAfterFocus,
    }

    struct ChildGuard(Child);

    impl Drop for ChildGuard {
        fn drop(&mut self) {
            if !matches!(self.0.try_wait(), Ok(Some(_))) {
                let _ = self.0.kill();
            }
            let _ = self.0.wait();
        }
    }

    fn exchange(case: Case) {
        // Local cargo tests must never start this child.
        if std::env::var("GITHUB_ACTIONS").ok().as_deref() != Some("true")
            || std::env::var("RUNNER_ENVIRONMENT").ok().as_deref() != Some("github-hosted")
        {
            return;
        }

        let python = if cfg!(windows) { "python" } else { "python3" };
        let source = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../python");
        let mut command = Command::new(python);
        command.arg("-I").arg("-B").arg("-S").arg("-c").arg(CHILD).arg(source)
            .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000); // CREATE_NO_WINDOW, as in the engine bridge.
        }
        let mut child = ChildGuard(command.spawn().expect("start hosted checkpoint child"));
        let mut input = child.0.stdin.take().expect("checkpoint stdin");
        let output = child.0.stdout.take().expect("checkpoint stdout");
        let (frames, received) = mpsc::channel();
        let reader = thread::spawn(move || {
            let mut stream = BufReader::new(output);
            loop {
                let frame = read_frame(&mut stream);
                let end = frame.is_err();
                if frames.send(frame).is_err() || end {
                    break;
                }
            }
        });
        let deadline = Instant::now() + Duration::from_secs(20);
        let next = || received.recv_timeout(deadline.saturating_duration_since(Instant::now()))
            .expect("checkpoint frame deadline");
        let permit = Arc::new(AtomicU8::new(DIRECTION_LIVE));
        let request = Pending {
            id: 1,
            bytes: Vec::new(),
            token: Arc::new(AtomicBool::new(false)),
            deadline,
            response_limit: RESPONSE_LIMIT,
            direction: Some(Arc::clone(&permit)),
            direction_authority: Some(Arc::new(TestDirectionAuthority)),
            rgb: false,
        };
        let mut worker = Worker::default();
        worker.active = Some(1);
        worker.direction = Some(Arc::clone(&permit));
        let mut gate = Some(DirectionHandshake::new(Arc::clone(&permit)));
        if matches!(case, Case::CancelBeforeFocus) {
            worker.cancel();
        }

        let focus = next().expect("focus marker");
        assert_eq!(focus.as_slice(), DIRECTION_FOCUS);
        let focus_reply = match receive_frame(&focus, &request, &mut gate) {
            Ok(FrameAction::Send(bytes)) => bytes,
            _ => panic!("expected focus reply"),
        };
        assert_eq!(focus_reply, if matches!(case, Case::CancelBeforeFocus) {
            DIRECTION_STOP
        } else {
            DIRECTION_GO
        });
        input.write_all(focus_reply).expect("write focus reply");
        input.flush().expect("flush focus reply");

        if !matches!(case, Case::CancelBeforeFocus) {
            let press = next().expect("press marker");
            assert_eq!(press.as_slice(), DIRECTION_PRESS);
            if matches!(case, Case::RevokeAfterFocus) {
                worker.cancel();
            }
            let press_reply = match receive_frame(&press, &request, &mut gate) {
                Ok(FrameAction::Send(bytes)) => bytes,
                _ => panic!("expected press reply"),
            };
            assert_eq!(press_reply, if matches!(case, Case::RevokeAfterFocus) {
                DIRECTION_STOP
            } else {
                DIRECTION_GO
            });
            if matches!(case, Case::Allow) {
                // A later cancellation cannot undo the committed pair.
                worker.cancel();
                assert_eq!(permit.load(Ordering::Acquire), DIRECTION_COMMITTED);
            }
            input.write_all(press_reply).expect("write press reply");
            input.flush().expect("flush press reply");
        }

        let receipt = next().expect("synthetic receipt");
        let expected = if matches!(case, Case::Allow) { "queued" } else { "rejected" };
        match receive_frame(&receipt, &request, &mut gate) {
            Ok(FrameAction::Complete(Ok(value))) => assert_eq!(value, serde_json::json!({"status": expected})),
            _ => panic!("invalid synthetic receipt"),
        }
        assert!(next().is_err(), "unexpected extra checkpoint output");
        drop(input);
        loop {
            match child.0.try_wait().expect("checkpoint child status") {
                Some(status) => {
                    assert!(status.success(), "checkpoint child failed");
                    break;
                }
                None => {
                    assert!(Instant::now() < deadline, "checkpoint child exit deadline");
                    thread::yield_now();
                }
            }
        }
        reader.join().expect("checkpoint reader");
    }

    #[test]
    fn hosted_direction_pipe_allows_both_stages() {
        exchange(Case::Allow);
    }

    #[test]
    fn hosted_direction_pipe_cancels_before_focus() {
        exchange(Case::CancelBeforeFocus);
    }

    #[test]
    fn hosted_direction_pipe_revokes_after_focus() {
        exchange(Case::RevokeAfterFocus);
    }
}
