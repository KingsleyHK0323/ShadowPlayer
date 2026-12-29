//! Local, explicitly requested video batches. No paths are opened by validation.
//! OpenAI-Codex_VideoBatchCore
//! OpenAI-Codex_BatchPath
//! The evidence service must recheck file identity and commit the whole batch.

use std::collections::HashSet;
use std::path::{Component, Path, PathBuf};
use std::sync::{atomic::{AtomicBool, Ordering}, Arc};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

const MAX_DRAFT: usize = 65_536;
const MAX_PATH: usize = 4096;
const MAX_CLIPS: usize = 256;
const MAX_INTERVAL_MS: u64 = 120_000;
const MAX_TIMELINE_MS: u64 = 3_600_000;
const FILE_TIMEOUT: Duration = Duration::from_secs(20);
const BATCH_TIMEOUT: Duration = Duration::from_secs(300);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum BatchError {
    Draft, Count, Path, DuplicatePath, Interval, Capacity,
    Cancelled, Timeout, Fingerprint, Unavailable,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub(super) struct BatchPlan {
    paths: Vec<PathBuf>,
    start_ms: u64,
    end_ms: u64,
}

impl BatchPlan {
    pub(super) fn paths(&self) -> &[PathBuf] { &self.paths }
    pub(super) fn start_ms(&self) -> u64 { self.start_ms }
    pub(super) fn end_ms(&self) -> u64 { self.end_ms }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub(super) struct BatchClip {
    pub(super) path: String,
    pub(super) clip_sha256: String,
}

#[derive(Debug)]
pub(super) struct BatchOutput {
    pub(super) clips: Vec<BatchClip>,
    pub(super) start_ms: u64,
    pub(super) end_ms: u64,
}

fn digits(s: &str) -> Option<u64> {
    if s.is_empty() || !s.bytes().all(|b| b.is_ascii_digit()) { return None; }
    s.parse().ok()
}

// Accept the same millisecond and hours:minutes:seconds forms as the video page.
fn milliseconds(s: &str) -> Option<u64> {
    if s.is_empty() || s.len() > 32 { return None; }
    if let Some(ms) = digits(s) { return Some(ms); }
    let mut parts = s.split(':');
    let hours = digits(parts.next()?)?;
    let minutes_text = parts.next()?;
    if minutes_text.len() != 2 { return None; }
    let minutes = digits(minutes_text)?;
    let seconds = parts.next()?;
    if parts.next().is_some() || minutes >= 60 { return None; }
    let (seconds, fraction) = match seconds.split_once('.') {
        Some((sec, frac)) if !frac.is_empty() && frac.len() <= 3 => (sec, frac),
        Some(_) => return None,
        None => (seconds, ""),
    };
    if seconds.len() != 2 { return None; }
    let seconds = digits(seconds)?;
    if seconds >= 60 || !fraction.bytes().all(|b| b.is_ascii_digit()) { return None; }
    let ms = if fraction.is_empty() { 0 } else {
        digits(fraction)?.checked_mul(10u64.pow(3 - fraction.len() as u32))?
    };
    hours.checked_mul(60)?.checked_add(minutes)?.checked_mul(60)?
        .checked_add(seconds)?.checked_mul(1000)?.checked_add(ms)
}

#[cfg(windows)]
fn windows_component_ok(s: &str) -> bool {
    if s.is_empty() || s.ends_with([' ', '.']) || s.contains(['<', '>', ':', '"', '|', '?', '*']) {
        return false;
    }
    let stem = s.split('.').next().unwrap_or("").trim_end_matches(' ').to_ascii_uppercase();
    if matches!(stem.as_str(), "CON" | "PRN" | "AUX" | "NUL" | "CONIN$" | "CONOUT$") {
        return false;
    }
    if let Some(n) = stem.strip_prefix("COM").or_else(|| stem.strip_prefix("LPT")) {
        if matches!(n, "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8" | "9" | "¹" | "²" | "³") {
            return false;
        }
    }
    true
}

// This is lexical validation only. No canonicalization, metadata or file I/O.
fn local_path(s: &str) -> Result<PathBuf, BatchError> {
    // Match the worker's video-only policy before any file is opened.
    crate::worker::batch_video_path_key(s).ok_or(BatchError::Path)?;
    if s.is_empty() || s.len() > MAX_PATH || s.chars().any(char::is_control)
        || s.contains(['*', '?', '[', ']', '"']) || s.contains("://") {
        return Err(BatchError::Path);
    }
    #[cfg(windows)]
    {
        let b = s.as_bytes();
        if b.len() < 4 || !b[0].is_ascii_alphabetic() || b[1] != b':'
            || !matches!(b[2], b'/' | b'\\') {
            return Err(BatchError::Path);
        }
        if s[3..].split(['/', '\\']).any(|p| p == "." || p == ".." || !windows_component_ok(p)) {
            return Err(BatchError::Path);
        }
    }
    #[cfg(target_os = "linux")]
    {
        if !s.starts_with('/') || s.starts_with("//") || s.contains(':')
            || s[1..].split('/').any(|p| p.is_empty() || p == "." || p == "..") {
            return Err(BatchError::Path);
        }
    }
    #[cfg(not(any(windows, target_os = "linux")))]
    { return Err(BatchError::Unavailable); }

    let path = Path::new(s);
    if !path.is_absolute() || path.components().any(|c| matches!(c, Component::ParentDir | Component::CurDir)) {
        return Err(BatchError::Path);
    }
    let ext = path.extension().and_then(|e| e.to_str()).ok_or(BatchError::Path)?;
    if !["mp4", "mkv", "mov", "avi", "webm"].iter().any(|e| ext.eq_ignore_ascii_case(e)) {
        return Err(BatchError::Path);
    }
    Ok(path.to_path_buf())
}

fn path_key(path: &Path) -> Result<String, BatchError> {
    let s = path.to_str().ok_or(BatchError::Path)?;
    crate::worker::batch_video_path_key(s).ok_or(BatchError::Path)
}

/// Parse text and the shared interval without opening any source. Existing
/// paths are used for an early lexical check only. The service must check actual
/// file identities, existing clips and capacity again during the transaction.
pub(super) fn validate_batch(
    draft: &str, start: &str, end: &str, existing: &[&str],
) -> Result<BatchPlan, BatchError> {
    if draft.len() > MAX_DRAFT || draft.chars().any(|c| c.is_control() && c != '\n' && c != '\r')
        || draft.as_bytes().iter().enumerate().any(|(i, b)|
            *b == b'\r' && draft.as_bytes().get(i + 1) != Some(&b'\n')) {
        return Err(BatchError::Draft);
    }
    let (Some(start_ms), Some(end_ms)) = (milliseconds(start), milliseconds(end)) else {
        return Err(BatchError::Interval);
    };
    if start_ms >= end_ms || end_ms > MAX_TIMELINE_MS || end_ms - start_ms > MAX_INTERVAL_MS {
        return Err(BatchError::Interval);
    }
    let lines: Vec<&str> = draft.split_terminator('\n').collect();
    if !(2..=16).contains(&lines.len()) { return Err(BatchError::Count); }
    if existing.len().checked_add(lines.len()).map_or(true, |n| n > MAX_CLIPS) {
        return Err(BatchError::Capacity);
    }
    let mut seen = HashSet::new();
    for old in existing {
        if let Ok(path) = local_path(old) { seen.insert(path_key(&path)?); }
    }
    let mut paths = Vec::with_capacity(lines.len());
    for line in lines {
        let line = line.strip_suffix('\r').unwrap_or(line).trim_matches(' ');
        let text = if line.starts_with('"') || line.ends_with('"') {
            if line.len() < 2 || !line.starts_with('"') || !line.ends_with('"') {
                return Err(BatchError::Path);
            }
            &line[1..line.len() - 1]
        } else { line };
        let path = local_path(text)?;
        if !seen.insert(path_key(&path)?) { return Err(BatchError::DuplicatePath); }
        paths.push(path);
    }
    Ok(BatchPlan { paths, start_ms, end_ms })
}

fn hex_digest(digest: [u8; 32]) -> String {
    digest.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn run_batch<F>(
    plan: BatchPlan, cancelled: &AtomicBool, mut fingerprint: F,
) -> Result<BatchOutput, BatchError>
where F: FnMut(&Path, Duration) -> Result<[u8; 32], &'static str> {
    // Revalidate the entire plan before the first fingerprint can open a file.
    if !(2..=16).contains(&plan.paths.len()) { return Err(BatchError::Count); }
    let mut seen = HashSet::new();
    for path in &plan.paths {
        let text = path.to_str().ok_or(BatchError::Path)?;
        let checked = local_path(text)?;
        if !seen.insert(path_key(&checked)?) { return Err(BatchError::DuplicatePath); }
    }
    let deadline = Instant::now() + BATCH_TIMEOUT;
    let mut clips = Vec::with_capacity(plan.paths.len());
    for path in &plan.paths {
        if cancelled.load(Ordering::Acquire) { return Err(BatchError::Cancelled); }
        let remaining = deadline.saturating_duration_since(Instant::now());
        if remaining < Duration::from_secs(1) { return Err(BatchError::Timeout); }
        let result = fingerprint(path, FILE_TIMEOUT.min(remaining));
        if cancelled.load(Ordering::Acquire) { return Err(BatchError::Cancelled); }
        if Instant::now() >= deadline { return Err(BatchError::Timeout); }
        let digest = result.map_err(|code| if code == "timeout" {
            BatchError::Timeout
        } else { BatchError::Fingerprint })?;
        clips.push(BatchClip {
            path: path.to_str().ok_or(BatchError::Path)?.to_owned(),
            clip_sha256: hex_digest(digest),
        });
    }
    if cancelled.load(Ordering::Acquire) { return Err(BatchError::Cancelled); }
    Ok(BatchOutput { clips, start_ms: plan.start_ms, end_ms: plan.end_ms })
}

/// Start only after an explicit add action. Retain the job and poll until it
/// finishes, including after cancellation. An in-flight VideoCore fingerprint
/// cannot be interrupted, but has its own timeout. A cancelled result is never
/// returned as a successful batch.
pub(super) struct BatchJob {
    cancelled: Arc<AtomicBool>,
    worker: Option<JoinHandle<Result<BatchOutput, BatchError>>>,
}

impl BatchJob {
    pub(super) fn start(plan: BatchPlan) -> Result<Self, BatchError> {
        Self::start_with(plan, super::video_decoder::fingerprint_source)
    }

    fn start_with<F>(plan: BatchPlan, fingerprint: F) -> Result<Self, BatchError>
    where F: FnMut(&Path, Duration) -> Result<[u8; 32], &'static str> + Send + 'static {
        let cancelled = Arc::new(AtomicBool::new(false));
        let signal = Arc::clone(&cancelled);
        let worker = thread::Builder::new().name("video-batch-fingerprint".into())
            .spawn(move || run_batch(plan, &signal, fingerprint))
            .map_err(|_| BatchError::Unavailable)?;
        Ok(Self { cancelled, worker: Some(worker) })
    }

    pub(super) fn cancel(&self) { self.cancelled.store(true, Ordering::Release); }

    /// Nonblocking. The result is consumed once; no partial list is exposed.
    pub(super) fn poll(&mut self) -> Option<Result<BatchOutput, BatchError>> {
        if !self.worker.as_ref()?.is_finished() { return None; }
        let result = self.worker.take()?.join().unwrap_or(Err(BatchError::Fingerprint));
        if self.cancelled.load(Ordering::Acquire) { Some(Err(BatchError::Cancelled)) }
        else { Some(result) }
    }
}

impl Drop for BatchJob {
    fn drop(&mut self) {
        // Dropping never blocks the UI. The current bounded fingerprint may
        // finish in the background, but cannot publish or commit anything.
        self.cancel();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(windows)]
    const A: &str = r"C:\clips\A.mp4";
    #[cfg(windows)]
    const B: &str = r"C:\clips\B.webm";
    #[cfg(target_os = "linux")]
    const A: &str = "/clips/A.mp4";
    #[cfg(target_os = "linux")]
    const B: &str = "/clips/B.webm";

    #[cfg(any(windows, target_os = "linux"))]
    fn plan() -> BatchPlan {
        validate_batch(&format!("\"{A}\"\r\n{B}\r\n"), "1000", "121000", &[]).unwrap()
    }

    #[test]
    #[cfg(any(windows, target_os = "linux"))]
    fn accepts_quoted_paths_and_shared_bounds_without_io() {
        let p = plan();
        assert_eq!(p.paths().len(), 2);
        assert_eq!((p.start_ms(), p.end_ms()), (1000, 121000));
        assert_eq!(milliseconds("01:02:03.4"), Some(3_723_400));
        assert_eq!(milliseconds("00:60:00"), None);
        assert_eq!(milliseconds("00:00:01.0001"), None);
        for bad in ["0:0:01", "0:00:1", "0:00:01.", "+0", "-1", "０"] {
            assert_eq!(milliseconds(bad), None);
        }
    }

    #[test]
    #[cfg(any(windows, target_os = "linux"))]
    fn rejects_invalid_batches_and_preserves_existing_capacity() {
        let draft = format!("{A}\n{B}");
        assert_eq!(validate_batch(&draft, "0", "120001", &[]), Err(BatchError::Interval));
        assert_eq!(validate_batch(&draft, "20", "20", &[]), Err(BatchError::Interval));
        assert_eq!(validate_batch(&draft, "0", "1", &vec![""; 255]), Err(BatchError::Capacity));
        assert_eq!(validate_batch(&format!("{A}\n{A}"), "0", "1", &[]), Err(BatchError::DuplicatePath));
        assert_eq!(validate_batch(&draft, "0", "1", &[A]), Err(BatchError::DuplicatePath));
        assert_eq!(validate_batch(&format!("{A}\n{B}\t"), "0", "1", &[]), Err(BatchError::Draft));
        assert_eq!(validate_batch(&format!("\"{A}\n{B}"), "0", "1", &[]), Err(BatchError::Path));
        assert_eq!(validate_batch(&"a".repeat(MAX_DRAFT + 1), "0", "1", &[]), Err(BatchError::Draft));
        assert_eq!(local_path("relative.mp4"), Err(BatchError::Path));
        assert_eq!(local_path("https://example.invalid/a.mp4"), Err(BatchError::Path));
        assert_eq!(local_path(r"\\server\share\a.mp4"), Err(BatchError::Path));
    }

    #[test]
    #[cfg(windows)]
    fn rejects_windows_devices_streams_and_case_aliases() {
        for s in [r"\\?\C:\a.mp4", r"C:\x\..\a.mp4", r"C:\NUL.mp4",
            r"C:\a.mp4:stream", r"C:\COM1.mov", r"C:\dir.\a.mp4"] {
            assert!(local_path(s).is_err());
        }
        assert_eq!(validate_batch(&format!("{A}\n{}", A.to_ascii_lowercase()), "0", "1", &[]),
            Err(BatchError::DuplicatePath));
    }

    #[test]
    #[cfg(target_os = "linux")]
    fn rejects_lexical_escapes_and_keeps_case_sensitive_paths() {
        for s in ["/a/../b.mp4", "/a/./b.mp4", "//server/a.mp4", "/a/list.m3u8", "/a/x.mp4:stream"] {
            assert!(local_path(s).is_err());
        }
        assert!(validate_batch("/a/A.mp4\n/a/a.mp4", "0", "1", &[]).is_ok());
    }

    #[test]
    #[cfg(any(windows, target_os = "linux"))]
    fn sensitive_and_invisible_paths_never_reach_fingerprinting() {
        let prefix = if cfg!(windows) { r"C:\clips\" } else { "/clips/" };
        for name in ["secret.mp4", "auth.mp4", ".env.mp4", "a\u{200b}.mp4", "a\u{202e}.mp4"] {
            let bad = format!("{prefix}{name}");
            assert_eq!(local_path(&bad), Err(BatchError::Path));
            assert_eq!(validate_batch(&format!("{A}\n{bad}"), "0", "1", &[]), Err(BatchError::Path));
            let mut mixed = plan();
            mixed.paths[1] = PathBuf::from(&bad);
            let mut calls = 0;
            let result = run_batch(mixed, &AtomicBool::new(false), |_, _| {
                calls += 1;
                Ok([0; 32])
            });
            assert_eq!(result.unwrap_err(), BatchError::Path);
            assert_eq!(calls, 0);
        }
        assert!(local_path(A).is_ok());
        assert!(validate_batch(&format!("{A}\n{B}"), "0", "1", &[]).is_ok());
    }

    #[test]
    #[cfg(any(windows, target_os = "linux"))]
    fn equal_content_is_not_file_identity_and_failure_is_atomic() {
        let output = run_batch(plan(), &AtomicBool::new(false), |_, _| Ok([7; 32])).unwrap();
        assert_eq!(output.clips.len(), 2);
        assert_ne!(output.clips[0].path, output.clips[1].path);
        assert_eq!(output.clips[0].clip_sha256, "07".repeat(32));
        let mut calls = 0;
        let result = run_batch(plan(), &AtomicBool::new(false), |_, _| {
            calls += 1;
            if calls == 2 { Err("bad") } else { Ok([0; 32]) }
        });
        assert_eq!(result.unwrap_err(), BatchError::Fingerprint);
        assert_eq!(calls, 2);
    }

    #[test]
    #[cfg(any(windows, target_os = "linux"))]
    fn cancelled_job_never_returns_a_partial_or_completed_batch() {
        let (entered_tx, entered_rx) = std::sync::mpsc::channel();
        let (resume_tx, resume_rx) = std::sync::mpsc::channel();
        let mut job = BatchJob::start_with(plan(), move |_, _| {
            entered_tx.send(()).unwrap();
            resume_rx.recv().unwrap();
            Ok([0; 32])
        }).unwrap();
        entered_rx.recv_timeout(Duration::from_secs(3)).unwrap();
        job.cancel();
        resume_tx.send(()).unwrap();
        let deadline = Instant::now() + Duration::from_secs(3);
        while !job.worker.as_ref().unwrap().is_finished() {
            assert!(Instant::now() < deadline);
            thread::yield_now();
        }
        assert_eq!(job.poll().unwrap().unwrap_err(), BatchError::Cancelled);
        assert!(job.poll().is_none());
    }
}
