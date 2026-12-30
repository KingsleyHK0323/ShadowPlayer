//! Bounded local video decoding. The host supplies trusted hashes for fixed tools.
//! OpenAI-Codex_VideoCore52
//! OpenAI-Codex_DecoderReasonAE
//! OpenAI-Codex_SizeProbeU
//! OpenAI-Codex_MovDimensionsAG
//! OpenAI-Codex_SourceCode03
//! OpenAI-Codex_SceneCueDecodeZ_QA_02
//! OpenAI-Codex_SceneCueDecodeZ
//! OpenAI-Codex_SceneCueDecodeZ
//! OpenAI-Codex_ClipBoundAL
//! OpenAI-Codex_ClipBoundAL_Timebase
//! OpenAI-Codex_TimestampAP
//! OpenAI-Codex_TraceOriginAZ
//!
//! Input is passed as an already-open, seekable stdin handle. Only the fd
//! input protocol and explicit demuxers are allowed. Output uses pipe:1.

use super::video_features::{trace_anchor_position, FeatureExtractor, FeatureFrame, Rect, RegionScope, MAX_PIXELS};
use std::fs::{self, File, OpenOptions};
use std::io::{BufRead, BufReader, Read, Seek, SeekFrom};
use std::path::{Component, Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{atomic::{AtomicBool, Ordering}, mpsc, Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

const MAX_DURATION_MS: u64 = 120_000;
const MAX_TIMELINE_MS: u64 = 3_600_000;
const MAX_FRAMES: u64 = 18_000;
// Bound total selected source pixels independently of per-frame memory.
const MAX_TOTAL_PIXELS: u64 = 8_294_400 * 60 * 120;
const MAX_PROBE: u64 = 64 * 1024;
const MAX_LOG: usize = 16 * 1024 * 1024;
const MAX_TOOL: u64 = 512 * 1024 * 1024;
const MAX_MEDIA_BYTES: u64 = 4 * 1024 * 1024 * 1024;

pub type VideoResult<T> = Result<T, &'static str>;

/// Hashes must come from the host's trusted installation manifest.
pub struct VerifiedTools {
    pub install_root: PathBuf,
    pub ffmpeg_sha256: [u8; 32],
    pub ffprobe_sha256: [u8; 32],
}

pub struct DecodeRequest {
    pub file: PathBuf,
    /// Digest captured when the host explicitly selected this source.
    pub expected_sha256: [u8; 32],
    pub start_ms: u64,
    pub end_ms: u64,
    pub rect: Rect,
    pub masks: Vec<Rect>,
    pub previews: bool,
    pub timeout: Duration,
}

pub enum DecoderEvent {
    /// Provisional only. The host must discard these frames unless Finished follows.
    Frame(FeatureFrame),
    Finished,
    Failed(&'static str),
}

struct Control {
    cancelled: AtomicBool,
    paused: AtomicBool,
    deadline: Instant,
}

impl Control {
    fn check(&self) -> VideoResult<()> {
        if self.cancelled.load(Ordering::Acquire) { return Err("cancelled"); }
        if Instant::now() >= self.deadline { return Err("timeout"); }
        Ok(())
    }

    fn ready(&self) -> VideoResult<()> {
        loop {
            self.check()?;
            if !self.paused.load(Ordering::Acquire) { return Ok(()); }
            thread::sleep(Duration::from_millis(10));
        }
    }
}

/// A preview may use at most one second of already authorized history.
fn preview_decode_start(request: &DecodeRequest, scope_start_ms: u64) -> VideoResult<u64> {
    if !request.previews || scope_start_ms > request.start_ms {
        return Err("invalid_request");
    }
    Ok(scope_start_ms.max(request.start_ms.saturating_sub(1000)))
}

/// Local cues require a distinct, currently authorized analysis session.
fn analysis_scope(request: &DecodeRequest, scope: RegionScope) -> VideoResult<RegionScope> {
    if request.previews || scope.session == 0 || scope.authorization == 0 {
        return Err("invalid_request");
    }
    Ok(scope)
}

// OpenAI-Codex_TraceOriginAZ: Validate the origin before starting any decoder.
fn analysis_origin(request: &DecodeRequest, scope: RegionScope, anchor: u8) -> VideoResult<(RegionScope, u8)> {
    let scope = analysis_scope(request, scope)?;
    trace_anchor_position(anchor).ok_or("invalid_request")?;
    Ok((scope, anchor))
}

/// Keep scoped analysis separate from the legacy and preview extraction paths.
fn extract_frame(extractor: &mut FeatureExtractor, request: &DecodeRequest, scope: Option<(RegionScope, u8)>,
    at_ms: u64, rgb: Vec<u8>, source: (u32, u32)) -> VideoResult<FeatureFrame>
{
    match scope {
        Some((scope, anchor)) => {
            let (scope, anchor) = analysis_origin(request, scope, anchor)?;
            extractor.push_scoped_at(at_ms, rgb, source, request.rect, &request.masks, false, scope, anchor)
        }
        None => extractor.push(at_ms, rgb, source, request.rect, &request.masks,
            request.previews && at_ms >= request.start_ms),
    }
}

/// Poll from the UI. Cancellation is asynchronous; dropping joins the bounded
/// supervisor and reaps its child. The wall deadline includes paused time.
pub struct VideoDecoder {
    control: Arc<Control>,
    frames: mpsc::Receiver<FeatureFrame>,
    worker: Option<JoinHandle<VideoResult<()>>>,
    terminal: bool,
}

impl VideoDecoder {
    pub fn start(tools: VerifiedTools, request: DecodeRequest) -> VideoResult<Self> {
        let decode_start_ms = request.start_ms;
        Self::start_inner(tools, request, decode_start_ms, None)
    }

    /// Warm the masked feature history without publishing frames before the target.
    /// The host supplies the verified left boundary of the authorized scope.
    pub fn start_preview(tools: VerifiedTools, request: DecodeRequest, scope_start_ms: u64) -> VideoResult<Self> {
        let decode_start_ms = preview_decode_start(&request, scope_start_ms)?;
        Self::start_inner(tools, request, decode_start_ms, None)
    }

    /// Analyze only the explicitly authorized clip; previews cannot carry cues.
    pub fn start_scoped(tools: VerifiedTools, request: DecodeRequest, scope: RegionScope) -> VideoResult<Self> {
        Self::start_scoped_at(tools, request, scope, 4)
    }

    /// Analyze from the selected row-major origin within the authorized crop.
    pub fn start_scoped_at(tools: VerifiedTools, request: DecodeRequest, scope: RegionScope, anchor: u8) -> VideoResult<Self> {
        let scope = analysis_origin(&request, scope, anchor)?;
        let decode_start_ms = request.start_ms;
        Self::start_inner(tools, request, decode_start_ms, Some(scope))
    }

    fn start_inner(tools: VerifiedTools, request: DecodeRequest, decode_start_ms: u64,
        scope: Option<(RegionScope, u8)>) -> VideoResult<Self> {
        if request.start_ms >= request.end_ms || request.end_ms > MAX_TIMELINE_MS
            || request.end_ms - request.start_ms > MAX_DURATION_MS
            || request.timeout < Duration::from_secs(1) || request.timeout > Duration::from_secs(300)
            || request.masks.len() > 64
        { return Err("invalid_request"); }
        require_process_limit()?;
        let control = Arc::new(Control { cancelled: AtomicBool::new(false),
            paused: AtomicBool::new(false), deadline: Instant::now() + request.timeout });
        let (send, frames) = mpsc::sync_channel(2);
        let active = Arc::clone(&control);
        let worker = thread::Builder::new().name("video-analysis".into())
            .spawn(move || decode(tools, request, decode_start_ms, scope, active, send)).map_err(|_| "worker_start")?;
        Ok(Self { control, frames, worker: Some(worker), terminal: false })
    }

    pub fn pause(&self) { self.control.paused.store(true, Ordering::Release); }
    pub fn resume(&self) { self.control.paused.store(false, Ordering::Release); }
    pub fn cancel(&self) { self.control.cancelled.store(true, Ordering::Release); }

    pub fn poll(&mut self) -> Option<DecoderEvent> {
        if self.terminal { return None; }
        let cancelled = self.control.cancelled.load(Ordering::Acquire);
        let expired = Instant::now() >= self.control.deadline;
        if cancelled || expired {
            while self.frames.try_recv().is_ok() {}
        } else if !self.control.paused.load(Ordering::Acquire) {
            if let Ok(frame) = self.frames.try_recv() { return Some(DecoderEvent::Frame(frame)); }
        }
        if self.worker.as_ref().is_some_and(|worker| worker.is_finished()) {
            if !cancelled && !expired {
                if self.control.paused.load(Ordering::Acquire) { return None; }
                if let Ok(frame) = self.frames.try_recv() { return Some(DecoderEvent::Frame(frame)); }
            }
            self.terminal = true;
            let result = self.worker.take().unwrap().join().unwrap_or(Err("worker_failed"));
            let result = if cancelled { Err("cancelled") } else if expired { Err("timeout") } else { result };
            return Some(match result { Ok(()) => DecoderEvent::Finished, Err(code) => DecoderEvent::Failed(code) });
        }
        None
    }
}

impl Drop for VideoDecoder {
    fn drop(&mut self) {
        self.cancel();
        if let Some(worker) = self.worker.take() { let _ = worker.join(); }
    }
}

/// Original dimensions only. No frame, path, or authorization is returned.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct VideoDimensions {
    pub width: u32,
    pub height: u32,
}

/// A cancellable metadata-only task. Poll until it joins before releasing
/// the host's source-use lease. Dropping it also cancels and joins.
pub struct VideoProbe {
    control: Arc<Control>,
    worker: Option<JoinHandle<VideoResult<VideoDimensions>>>,
}

impl VideoProbe {
    pub fn start(tools: VerifiedTools, file: PathBuf, expected_sha256: [u8; 32],
        timeout: Duration) -> VideoResult<Self>
    {
        if !local_absolute(&file) || timeout < Duration::from_secs(1)
            || timeout > Duration::from_secs(300)
        {
            return Err("invalid_request");
        }
        require_process_limit()?;
        let control = Arc::new(Control { cancelled: AtomicBool::new(false),
            paused: AtomicBool::new(false), deadline: Instant::now() + timeout });
        let active = Arc::clone(&control);
        let worker = thread::Builder::new().name("video-size-probe".into())
            .spawn(move || probe_source(tools, &file, expected_sha256, &active))
            .map_err(|_| "worker_start")?;
        Ok(Self { control, worker: Some(worker) })
    }

    pub fn cancel(&self) {
        self.control.cancelled.store(true, Ordering::Release);
    }

    pub fn poll(&mut self) -> Option<VideoResult<VideoDimensions>> {
        if !self.worker.as_ref().is_some_and(|worker| worker.is_finished()) {
            return None;
        }
        let result = self.worker.take().unwrap().join().unwrap_or(Err("worker_failed"));
        Some(self.control.check().and(result))
    }
}

impl Drop for VideoProbe {
    fn drop(&mut self) {
        self.cancel();
        if let Some(worker) = self.worker.take() { let _ = worker.join(); }
    }
}

fn local_absolute(path: &Path) -> bool {
    if !path.is_absolute() || path.components().any(|c| matches!(c, Component::ParentDir | Component::CurDir)) {
        return false;
    }
    let Some(text) = path.to_str() else { return false };
    if text.contains(['*', '?', '[', ']', '\0']) || text.starts_with("//") || text.starts_with("\\\\") {
        return false;
    }
    #[cfg(windows)]
    {
        use std::path::Prefix;
        if !matches!(path.components().next(), Some(Component::Prefix(p)) if matches!(p.kind(), Prefix::Disk(_))) {
            return false;
        }
        if text.get(2..).is_none_or(|rest| rest.contains(':')) { return false; }
    }
    #[cfg(not(any(windows, target_os = "linux")))]
    return false;
    true
}

fn plain_metadata(path: &Path, directory: bool) -> VideoResult<()> {
    let m = fs::symlink_metadata(path).map_err(|_| "path_unavailable")?;
    if m.file_type().is_symlink() || (directory && !m.is_dir()) || (!directory && !m.is_file()) {
        return Err("unsafe_path");
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if m.file_attributes() & 0x400 != 0 { return Err("unsafe_path"); }
    }
    Ok(())
}

fn checked_file(path: &Path) -> VideoResult<File> {
    if !local_absolute(path) { return Err("unsafe_path"); }
    for parent in path.ancestors().skip(1) { plain_metadata(parent, true)?; }
    plain_metadata(path, false)?;
    let mut options = OpenOptions::new();
    options.read(true);
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.custom_flags(0x20000 | 0x80000); // O_NOFOLLOW | O_CLOEXEC
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        options.custom_flags(0x00200000).share_mode(1); // Open reparse point; deny writes and deletion.
    }
    let file = options.open(path).map_err(|_| "path_unavailable")?;
    verify_local_handle(&file, path)?;
    for parent in path.ancestors().skip(1) { plain_metadata(parent, true)?; }
    plain_metadata(path, false)?;
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::MetadataExt;
        let opened = file.metadata().map_err(|_| "unsafe_path")?;
        let named = fs::symlink_metadata(path).map_err(|_| "unsafe_path")?;
        if opened.dev() != named.dev() || opened.ino() != named.ino() { return Err("unsafe_path"); }
    }
    Ok(file)
}

#[cfg(all(target_os = "linux", target_pointer_width = "64"))]
fn verify_local_handle(file: &File, _: &Path) -> VideoResult<()> {
    use std::os::fd::AsRawFd;
    use std::os::unix::fs::MetadataExt;
    use std::ffi::c_long;
    #[repr(C)]
    struct StatFs { kind: c_long, block: c_long, blocks: u64, free: u64, available: u64,
        files: u64, files_free: u64, fsid: [i32; 2], name_len: c_long, fragment: c_long,
        flags: c_long, spare: [c_long; 4] }
    unsafe extern "C" { fn fstatfs(fd: i32, buf: *mut StatFs) -> i32; }
    let mut info = std::mem::MaybeUninit::<StatFs>::uninit();
    if file.metadata().map_err(|_| "unsafe_path")?.nlink() != 1
        || unsafe { fstatfs(file.as_raw_fd(), info.as_mut_ptr()) } != 0 { return Err("unsafe_path"); }
    let kind = unsafe { info.assume_init() }.kind as u64;
    // Reject network and unknown filesystem types.
    if !matches!(kind, 0xEF53 | 0x58465342 | 0x9123683E | 0x01021994 | 0x794c7630 | 0x2fc12fc1) {
        return Err("nonlocal_path");
    }
    Ok(())
}

#[cfg(windows)]
fn verify_local_handle(file: &File, path: &Path) -> VideoResult<()> {
    use std::os::windows::io::AsRawHandle;
    #[repr(C)]
    struct Info { attrs: u32, creation: [u32; 2], access: [u32; 2], write: [u32; 2],
        volume: u32, size_hi: u32, size_lo: u32, links: u32, index_hi: u32, index_lo: u32 }
    #[link(name = "kernel32")]
    unsafe extern "system" { fn GetFileInformationByHandle(handle: *mut std::ffi::c_void, info: *mut Info) -> i32;
        fn GetFinalPathNameByHandleW(handle: *mut std::ffi::c_void, path: *mut u16, len: u32, flags: u32) -> u32;
        fn GetDriveTypeW(root: *const u16) -> u32; }
    let mut info = std::mem::MaybeUninit::<Info>::uninit();
    if unsafe { GetFileInformationByHandle(file.as_raw_handle(), info.as_mut_ptr()) } == 0 {
        return Err("unsafe_path");
    }
    let info = unsafe { info.assume_init() };
    if info.links != 1 || info.attrs & 0x400 != 0 { return Err("unsafe_path"); }
    let mut name = [0u16; 1024];
    let n = unsafe { GetFinalPathNameByHandleW(file.as_raw_handle(), name.as_mut_ptr(), 1024, 0) };
    if n == 0 || n >= 1024 || name[0..4] != [92, 92, 63, 92] || name[5] != 58 {
        return Err("nonlocal_path");
    }
    let resolved = String::from_utf16(&name[4..n as usize]).map_err(|_| "unsafe_path")?;
    let requested = path.to_str().ok_or("unsafe_path")?.replace('/', "\\");
    if !resolved.eq_ignore_ascii_case(&requested) { return Err("unsafe_path"); }
    let root = [name[4], 58, 92, 0];
    if !matches!(unsafe { GetDriveTypeW(root.as_ptr()) }, 2 | 3) { return Err("nonlocal_path"); }
    Ok(())
}

#[cfg(not(any(windows, all(target_os = "linux", target_pointer_width = "64"))))]
fn verify_local_handle(_: &File, _: &Path) -> VideoResult<()> { Err("unsupported_platform") }

fn demuxer(path: &Path) -> VideoResult<&'static str> {
    let ext = path.extension().and_then(|s| s.to_str()).ok_or("unsupported_media")?.to_ascii_lowercase();
    match ext.as_str() {
        "mp4" | "mov" => Ok("mov"),
        "mkv" | "webm" => Ok("matroska"),
        "avi" => Ok("avi"),
        _ => Err("unsupported_media"),
    }
}


// Inspect container references without reading media payloads. Unknown layouts
// fail closed; the decoder still forces the demuxer and disables external I/O.
fn read_at<R: Read + Seek, const N: usize>(reader: &mut R, offset: u64) -> VideoResult<[u8; N]> {
    reader.seek(SeekFrom::Start(offset)).map_err(|_| "container")?;
    let mut bytes = [0u8; N];
    reader.read_exact(&mut bytes).map_err(|_| "container")?;
    Ok(bytes)
}

#[derive(Clone, Copy)]
struct Atom {
    kind: [u8; 4],
    payload: u64,
    end: u64,
}

fn atom<R: Read + Seek>(reader: &mut R, offset: u64, end: u64) -> VideoResult<Atom> {
    if end.saturating_sub(offset) < 8 { return Err("container"); }
    let header = read_at::<_, 8>(reader, offset)?;
    let size = u32::from_be_bytes(header[..4].try_into().unwrap());
    let kind = header[4..].try_into().unwrap();
    let (size, header_len) = match size {
        0 if kind == *b"mdat" => (end - offset, 8),
        0 => return Err("container"),
        1 => {
            if end - offset < 16 { return Err("container"); }
            (u64::from_be_bytes(read_at::<_, 8>(reader, offset + 8)?), 16)
        }
        n => (u64::from(n), 8),
    };
    let next = offset.checked_add(size).filter(|n| *n <= end).ok_or("container")?;
    if size < header_len { return Err("container"); }
    Ok(Atom { kind, payload: offset + header_len, end: next })
}

fn local_dref<R: Read + Seek>(reader: &mut R, item: Atom) -> VideoResult<()> {
    if item.end.saturating_sub(item.payload) < 8 { return Err("container"); }
    let header = read_at::<_, 8>(reader, item.payload)?;
    let count = u32::from_be_bytes(header[4..].try_into().unwrap());
    if header[..4] != [0; 4] || count == 0 || count > 128 { return Err("external_reference"); }
    let mut cursor = item.payload + 8;
    for _ in 0..count {
        let entry = atom(reader, cursor, item.end)?;
        if entry.kind != *b"url " || entry.end - entry.payload != 4
            || read_at::<_, 4>(reader, entry.payload)? != [0, 0, 0, 1] {
            return Err("external_reference");
        }
        cursor = entry.end;
    }
    if cursor != item.end { return Err("container"); }
    Ok(())
}

fn walk_mov<R: Read + Seek>(reader: &mut R, start: u64, end: u64, level: u8,
    boxes: &mut u32, references: &mut u32) -> VideoResult<()>
{
    let mut cursor = start;
    let mut children = 0u32;
    while cursor < end {
        *boxes += 1;
        if *boxes > 65_536 { return Err("container_limit"); }
        let item = atom(reader, cursor, end)?;
        let kind = item.kind;
        if [*b"rmra", *b"rmda", *b"rdrf", *b"cmov", *b"meco", *b"meta"].contains(&kind) {
            return Err("external_reference");
        }
        let next_level = match level {
            0 if kind == *b"moov" => Some(1),
            1 if kind == *b"trak" => Some(2),
            2 if kind == *b"mdia" => Some(3),
            3 if kind == *b"minf" => Some(4),
            4 if kind == *b"dinf" => Some(5),
            _ => None,
        };
        if let Some(next) = next_level {
            children += 1;
            if level == 0 && children > 1 { return Err("container"); }
            let before = *references;
            walk_mov(reader, item.payload, item.end, next, boxes, references)?;
            if next == 2 && *references != before + 1 { return Err("external_reference"); }
        } else if kind == *b"dref" {
            if level != 5 { return Err("external_reference"); }
            local_dref(reader, item)?;
            *references += 1;
        }
        cursor = item.end;
    }
    if level == 0 && (children != 1 || *references == 0) { return Err("container"); }
    Ok(())
}

/// Bounded metadata reader for the non-fragmented, single-video mp4v case.
/// It never reads a sample payload or resolves a reference.
struct MovHeader<'a, R> {
    reader: &'a mut R,
    control: &'a Control,
    boxes: u32,
}

impl<R: Read + Seek> MovHeader<'_, R> {
    fn children(&mut self, start: u64, end: u64) -> VideoResult<Vec<Atom>> {
        let mut result = Vec::new();
        let mut cursor = start;
        while cursor < end {
            self.control.check()?;
            self.boxes = self.boxes.checked_add(1).ok_or("container_limit")?;
            if self.boxes > 65_536 { return Err("container_limit"); }
            let item = atom(self.reader, cursor, end)?;
            if [*b"rmra", *b"rmda", *b"rdrf", *b"cmov", *b"meco", *b"meta",
                *b"uuid", *b"moof", *b"mvex", *b"traf"].contains(&item.kind)
            {
                return Err("container");
            }
            cursor = item.end;
            result.push(item);
        }
        if cursor != end { return Err("container"); }
        Ok(result)
    }

    fn one(items: &[Atom], kind: &[u8; 4]) -> VideoResult<Atom> {
        let mut found = items.iter().filter(|item| item.kind == *kind);
        let item = *found.next().ok_or("container")?;
        if found.next().is_some() { return Err("container"); }
        Ok(item)
    }

    fn fullbox_count(&mut self, item: Atom, limit: u32) -> VideoResult<u32> {
        if item.end.saturating_sub(item.payload) < 8 { return Err("container"); }
        let head = read_at::<_, 8>(self.reader, item.payload)?;
        let count = u32::from_be_bytes(head[4..].try_into().unwrap());
        if head[..4] != [0; 4] || count == 0 || count > limit { return Err("container"); }
        Ok(count)
    }

    fn dimensions(&mut self, size: u64) -> VideoResult<VideoDimensions> {
        let top = self.children(0, size)?;
        let moov = Self::one(&top, b"moov")?;
        let mdat = Self::one(&top, b"mdat")?;
        let movie = self.children(moov.payload, moov.end)?;
        let tracks: Vec<_> = movie.iter().filter(|item| item.kind == *b"trak").copied().collect();
        if tracks.is_empty() || tracks.len() > 128 { return Err("container"); }
        let mut video = None;
        for track in tracks {
            let track = self.children(track.payload, track.end)?;
            let mdia = Self::one(&track, b"mdia")?;
            let media = self.children(mdia.payload, mdia.end)?;
            let hdlr = Self::one(&media, b"hdlr")?;
            if hdlr.end.saturating_sub(hdlr.payload) < 12 { return Err("container"); }
            let head = read_at::<_, 12>(self.reader, hdlr.payload)?;
            if head[..4] != [0; 4] { return Err("container"); }
            match &head[8..12] {
                b"vide" => {
                    if video.is_some() { return Err("unsupported_media"); }
                    video = Some(Self::one(&media, b"minf")?);
                }
                b"soun" | b"text" | b"subt" | b"sbtl" | b"clcp" | b"tmcd" => {}
                _ => return Err("unsupported_media"),
            }
        }
        let minf = video.ok_or("unsupported_media")?;
        let minf = self.children(minf.payload, minf.end)?;
        let dinf = Self::one(&minf, b"dinf")?;
        let dinf = self.children(dinf.payload, dinf.end)?;
        let dref = Self::one(&dinf, b"dref")?;
        local_dref(self.reader, dref)?;
        if self.fullbox_count(dref, 128)? != 1 { return Err("external_reference"); }
        let stbl = Self::one(&minf, b"stbl")?;
        let tables = self.children(stbl.payload, stbl.end)?;
        let stsd = Self::one(&tables, b"stsd")?;
        if self.fullbox_count(stsd, 128)? != 1 { return Err("unsupported_media"); }
        let entry = atom(self.reader, stsd.payload + 8, stsd.end)?;
        if entry.kind != *b"mp4v" || entry.end != stsd.end
            || entry.end.saturating_sub(entry.payload) < 78
        {
            return Err("unsupported_media");
        }
        let visual = read_at::<_, 78>(self.reader, entry.payload)?;
        if visual[..6] != [0; 6] || u16::from_be_bytes(visual[6..8].try_into().unwrap()) != 1 {
            return Err("external_reference");
        }
        // Reject unknown extensions, including clean-aperture overrides.
        let extensions = self.children(entry.payload + 78, entry.end)?;
        if extensions.iter().any(|item| ![*b"esds", *b"pasp", *b"btrt", *b"fiel", *b"colr"].contains(&item.kind))
            || Self::one(&extensions, b"esds").is_err()
        {
            return Err("container");
        }
        let width = u32::from(u16::from_be_bytes(visual[24..26].try_into().unwrap()));
        let height = u32::from(u16::from_be_bytes(visual[26..28].try_into().unwrap()));
        if width == 0 || height == 0 || width > 8192 || height > 8192
            || u64::from(width) * u64::from(height) > MAX_PIXELS
        {
            return Err("image_limit");
        }
        let stsc = Self::one(&tables, b"stsc")?;
        let runs = self.fullbox_count(stsc, 65_536)?;
        if stsc.end - stsc.payload != 8 + u64::from(runs) * 12 { return Err("container"); }
        let offsets = match (Self::one(&tables, b"stco"), Self::one(&tables, b"co64")) {
            (Ok(item), Err(_)) if item.kind == *b"stco" => (item, 4u64),
            (Err(_), Ok(item)) if item.kind == *b"co64" => (item, 8u64),
            _ => return Err("container"),
        };
        // A duplicate offset table must not be mistaken for an absent one.
        if tables.iter().filter(|t| t.kind == *b"stco" || t.kind == *b"co64").count() != 1 {
            return Err("container");
        }
        let chunks = self.fullbox_count(offsets.0, 65_536)?;
        if offsets.0.end - offsets.0.payload != 8 + u64::from(chunks) * offsets.1 {
            return Err("container");
        }
        let stsz = Self::one(&tables, b"stsz")?;
        if stsz.end.saturating_sub(stsz.payload) < 12 { return Err("container"); }
        let sizes = read_at::<_, 12>(self.reader, stsz.payload)?;
        let fixed = u32::from_be_bytes(sizes[4..8].try_into().unwrap());
        let samples = u32::from_be_bytes(sizes[8..12].try_into().unwrap());
        if sizes[..4] != [0; 4] || samples == 0 || samples > 1_000_000
            || stsz.end - stsz.payload != 12 + if fixed == 0 { u64::from(samples) * 4 } else { 0 }
        {
            return Err("container");
        }
        let mut mappings = Vec::new();
        let mut previous = 0u32;
        let mut previous_count = 0u32;
        let mut total = 0u64;
        for i in 0..runs {
            self.control.check()?;
            let row = read_at::<_, 12>(self.reader, stsc.payload + 8 + u64::from(i) * 12)?;
            let first = u32::from_be_bytes(row[..4].try_into().unwrap());
            let count = u32::from_be_bytes(row[4..8].try_into().unwrap());
            let index = u32::from_be_bytes(row[8..].try_into().unwrap());
            if first <= previous || first > chunks || (i == 0 && first != 1) || count == 0 || index != 1 {
                return Err("container");
            }
            if previous != 0 {
                total = total.checked_add(u64::from(first - previous) * u64::from(previous_count))
                    .ok_or("container")?;
            }
            mappings.push((first, count));
            previous = first;
            previous_count = count;
        }
        total = total.checked_add(u64::from(chunks - previous + 1) * u64::from(previous_count))
            .ok_or("container")?;
        if total != u64::from(samples) { return Err("container"); }
        // Read only the bounded size table, never the media payload.
        let mut sample_sizes = Vec::new();
        if fixed == 0 {
            sample_sizes.resize(samples as usize * 4, 0);
            self.reader.seek(SeekFrom::Start(stsz.payload + 12)).map_err(|_| "container")?;
            self.reader.read_exact(&mut sample_sizes).map_err(|_| "container")?;
            self.control.check()?;
        }
        let mut run = 0usize;
        let mut sample = 0u32;
        let mut last_end = mdat.payload;
        for i in 0..chunks {
            self.control.check()?;
            let at = offsets.0.payload + 8 + u64::from(i) * offsets.1;
            let offset = if offsets.1 == 4 {
                u64::from(u32::from_be_bytes(read_at::<_, 4>(self.reader, at)?))
            } else {
                u64::from_be_bytes(read_at::<_, 8>(self.reader, at)?)
            };
            if run + 1 < mappings.len() && mappings[run + 1].0 == i + 1 { run += 1; }
            let count = mappings[run].1;
            let next = sample.checked_add(count).filter(|n| *n <= samples).ok_or("container")?;
            let mut length = 0u64;
            if fixed != 0 {
                length = u64::from(fixed) * u64::from(count);
            } else {
                for index in sample..next {
                    if index % 1024 == 0 { self.control.check()?; }
                    let at = index as usize * 4;
                    let size = u32::from_be_bytes(sample_sizes[at..at + 4].try_into().unwrap());
                    if size == 0 { return Err("container"); }
                    length += u64::from(size);
                }
            }
            let end = offset.checked_add(length).filter(|n| *n <= mdat.end).ok_or("container")?;
            if offset < last_end || length == 0 { return Err("container"); }
            last_end = end;
            sample = next;
        }
        if sample != samples { return Err("container"); }
        self.control.check()?;
        Ok(VideoDimensions { width, height })
    }
}

fn mov_mp4v_dimensions<R: Read + Seek>(reader: &mut R, size: u64, control: &Control)
    -> VideoResult<VideoDimensions>
{
    MovHeader { reader, control, boxes: 0 }.dimensions(size)
}

// These bounded, process-local records only add a consistency check. They
// contain no paths or capabilities and are never evicted while the app runs.
fn fallback_records() -> &'static Mutex<std::collections::BTreeMap<[u8; 32], VideoDimensions>> {
    static RECORDS: std::sync::OnceLock<Mutex<std::collections::BTreeMap<[u8; 32], VideoDimensions>>> =
        std::sync::OnceLock::new();
    RECORDS.get_or_init(|| Mutex::new(std::collections::BTreeMap::new()))
}

fn record_fallback(digest: [u8; 32], dimensions: VideoDimensions) -> VideoResult<()> {
    let mut records = fallback_records().lock().map_err(|_| "probe_failed")?;
    if let Some(previous) = records.get(&digest) {
        return if *previous == dimensions { Ok(()) } else { Err("image_limit") };
    }
    // Refuse a new fallback instead of evicting evidence needed by a later decode.
    if records.len() >= 1024 { return Err("probe_limit"); }
    records.insert(digest, dimensions);
    Ok(())
}

fn recorded_fallback(digest: [u8; 32]) -> VideoResult<Option<VideoDimensions>> {
    let records = fallback_records().lock().map_err(|_| "probe_failed")?;
    Ok(records.get(&digest).copied())
}

// Full probing has already been authorized; compare only a previously
// validated fallback for this exact source digest.
fn verify_full_dimensions(bytes: &[u8], format: &str, result: (u32, u32, u32),
    fallback: Option<VideoDimensions>) -> VideoResult<()>
{
    if let Some(declared) = fallback {
        if format != "mov" || !is_mp4v_probe(bytes, result.0)? { return Err("probe_failed"); }
        if (declared.width, declared.height) != (result.1, result.2) { return Err("image_limit"); }
    }
    Ok(())
}
fn ebml<R: Read + Seek>(reader: &mut R, offset: u64, limit: u64)
    -> VideoResult<(u64, u64, Option<u64>)>
{
    if offset >= limit { return Err("container"); }
    let first = read_at::<_, 1>(reader, offset)?[0];
    let id_len = first.leading_zeros() as u64 + 1;
    if id_len > 4 || offset + id_len >= limit { return Err("container"); }
    let mut id = u64::from(first);
    for i in 1..id_len { id = (id << 8) | u64::from(read_at::<_, 1>(reader, offset + i)?[0]); }
    let pos = offset + id_len;
    let first = read_at::<_, 1>(reader, pos)?[0];
    let len = first.leading_zeros() as u64 + 1;
    if len > 8 || pos + len > limit { return Err("container"); }
    let marker = 0x80u8 >> (len - 1);
    let mut size = u64::from(first & !marker);
    for i in 1..len { size = (size << 8) | u64::from(read_at::<_, 1>(reader, pos + i)?[0]); }
    let payload = pos + len;
    let end = if size == (1u64 << (7 * len)) - 1 { None } else {
        Some(payload.checked_add(size).filter(|n| *n <= limit).ok_or("container")?)
    };
    Ok((id, payload, end))
}

fn inspect_matroska<R: Read + Seek>(reader: &mut R, size: u64) -> VideoResult<()> {
    let (header, _, header_end) = ebml(reader, 0, size)?;
    if header != 0x1A45DFA3 { return Err("container"); }
    let segment_at = header_end.ok_or("container")?;
    let (segment, mut cursor, end) = ebml(reader, segment_at, size)?;
    if segment != 0x18538067 || end.is_some_and(|n| n != size) { return Err("container"); }
    let mut count = 0u32;
    while cursor < size {
        count += 1;
        if count > 65_536 { return Err("container_limit"); }
        let (id, payload, end) = ebml(reader, cursor, size)?;
        let end = end.ok_or("container")?;
        // Linked segments, chapters/menus and attachments are not accepted.
        if id == 0x1043A770 || id == 0x1941A469 { return Err("external_reference"); }
        if id == 0x1549A966 {
            let mut child = payload;
            while child < end {
                count += 1;
                if count > 65_536 { return Err("container_limit"); }
                let (id, _, next) = ebml(reader, child, end)?;
                if [0x3CB923, 0x3EB923, 0x3C83AB, 0x3E83BB, 0x4444].contains(&id) {
                    return Err("external_reference");
                }
                child = next.ok_or("container")?;
            }
        }
        cursor = end;
    }
    Ok(())
}

fn inspect_container<R: Read + Seek>(reader: &mut R, format: &str, size: u64) -> VideoResult<()> {
    match format {
        "mov" => {
            let mut boxes = 0;
            let mut references = 0;
            walk_mov(reader, 0, size, 0, &mut boxes, &mut references)
        }
        "matroska" => inspect_matroska(reader, size),
        "avi" => {
            let header = read_at::<_, 12>(reader, 0)?;
            if &header[..4] != b"RIFF" || &header[8..] != b"AVI "
                || u64::from(u32::from_le_bytes(header[4..8].try_into().unwrap())) + 8 != size {
                return Err("container");
            }
            Ok(())
        }
        _ => Err("unsupported_media"),
    }
}

// Use the operating system's SHA-256 implementation. No executable, network
// endpoint, library search path or custom cryptographic algorithm is used.
#[cfg(all(target_os = "linux", target_pointer_width = "64"))]
mod platform_hash {
    use super::VideoResult;
    use std::ffi::c_void;
    use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};

    #[repr(C)]
    struct Address {
        family: u16,
        kind: [u8; 14],
        features: u32,
        mask: u32,
        name: [u8; 64],
    }

    unsafe extern "C" {
        fn socket(domain: i32, kind: i32, protocol: i32) -> i32;
        fn bind(fd: i32, address: *const c_void, len: u32) -> i32;
        fn accept4(fd: i32, address: *mut c_void, len: *mut u32, flags: i32) -> i32;
        fn send(fd: i32, data: *const c_void, len: usize, flags: i32) -> isize;
        fn recv(fd: i32, data: *mut c_void, len: usize, flags: i32) -> isize;
    }

    pub struct Hasher(OwnedFd);

    impl Hasher {
        pub fn new() -> VideoResult<Self> {
            // AF_ALG is a local kernel crypto interface, not an IP socket.
            let fd = unsafe { socket(38, 5 | 0x80000, 0) };
            if fd < 0 { return Err("hash_unavailable"); }
            let algorithm = unsafe { OwnedFd::from_raw_fd(fd) };
            let mut address = Address { family: 38, kind: [0; 14], features: 0, mask: 0, name: [0; 64] };
            address.kind[..4].copy_from_slice(b"hash");
            address.name[..6].copy_from_slice(b"sha256");
            if unsafe { bind(algorithm.as_raw_fd(), &address as *const _ as *const c_void,
                std::mem::size_of::<Address>() as u32) } != 0 { return Err("hash_unavailable"); }
            let operation = unsafe { accept4(algorithm.as_raw_fd(), std::ptr::null_mut(),
                std::ptr::null_mut(), 0x80000) };
            if operation < 0 { return Err("hash_unavailable"); }
            Ok(Self(unsafe { OwnedFd::from_raw_fd(operation) }))
        }

        pub fn update(&mut self, bytes: &[u8], more: bool) -> VideoResult<()> {
            let count = unsafe { send(self.0.as_raw_fd(), bytes.as_ptr() as *const c_void,
                bytes.len(), if more { 0x8000 } else { 0 }) };
            if count != bytes.len() as isize { return Err("hash_unavailable"); }
            Ok(())
        }

        pub fn finish(self) -> VideoResult<[u8; 32]> {
            let mut digest = [0u8; 32];
            let count = unsafe { recv(self.0.as_raw_fd(), digest.as_mut_ptr() as *mut c_void, 32, 0) };
            if count != 32 { return Err("hash_unavailable"); }
            Ok(digest)
        }
    }
}

#[cfg(windows)]
mod platform_hash {
    use super::VideoResult;
    use std::ffi::c_void;
    type Handle = *mut c_void;

    #[link(name = "bcrypt")]
    unsafe extern "system" {
        fn BCryptOpenAlgorithmProvider(algorithm: *mut Handle, name: *const u16, implementation: *const u16, flags: u32) -> i32;
        fn BCryptGetProperty(object: Handle, name: *const u16, output: *mut u8, size: u32, written: *mut u32, flags: u32) -> i32;
        fn BCryptCreateHash(algorithm: Handle, hash: *mut Handle, object: *mut u8, size: u32,
            secret: *const u8, secret_size: u32, flags: u32) -> i32;
        fn BCryptHashData(hash: Handle, input: *mut u8, size: u32, flags: u32) -> i32;
        fn BCryptFinishHash(hash: Handle, output: *mut u8, size: u32, flags: u32) -> i32;
        fn BCryptDestroyHash(hash: Handle) -> i32;
        fn BCryptCloseAlgorithmProvider(algorithm: Handle, flags: u32) -> i32;
    }

    fn wide(text: &str) -> Vec<u16> { text.encode_utf16().chain(std::iter::once(0)).collect() }

    pub struct Hasher {
        algorithm: Handle,
        hash: Handle,
        _object: Vec<u8>,
    }

    impl Hasher {
        pub fn new() -> VideoResult<Self> {
            let mut algorithm = std::ptr::null_mut();
            if unsafe { BCryptOpenAlgorithmProvider(&mut algorithm, wide("SHA256").as_ptr(),
                std::ptr::null(), 0) } < 0 { return Err("hash_unavailable"); }
            let mut length = [0u8; 4];
            let mut written = 0;
            let status = unsafe { BCryptGetProperty(algorithm, wide("ObjectLength").as_ptr(),
                length.as_mut_ptr(), 4, &mut written, 0) };
            let size = u32::from_le_bytes(length);
            if status < 0 || written != 4 || size == 0 || size > 1_048_576 {
                unsafe { BCryptCloseAlgorithmProvider(algorithm, 0); }
                return Err("hash_unavailable");
            }
            let mut object = vec![0u8; size as usize];
            let mut hash = std::ptr::null_mut();
            if unsafe { BCryptCreateHash(algorithm, &mut hash, object.as_mut_ptr(), size,
                std::ptr::null(), 0, 0) } < 0 {
                unsafe { BCryptCloseAlgorithmProvider(algorithm, 0); }
                return Err("hash_unavailable");
            }
            Ok(Self { algorithm, hash, _object: object })
        }

        pub fn update(&mut self, bytes: &[u8], _: bool) -> VideoResult<()> {
            // CNG's input pointer is non-const, but the API does not modify it.
            if unsafe { BCryptHashData(self.hash, bytes.as_ptr() as *mut u8, bytes.len() as u32, 0) } < 0 {
                return Err("hash_unavailable");
            }
            Ok(())
        }

        pub fn finish(self) -> VideoResult<[u8; 32]> {
            let mut digest = [0u8; 32];
            if unsafe { BCryptFinishHash(self.hash, digest.as_mut_ptr(), 32, 0) } < 0 {
                return Err("hash_unavailable");
            }
            Ok(digest)
        }
    }

    impl Drop for Hasher {
        fn drop(&mut self) {
            unsafe { BCryptDestroyHash(self.hash); BCryptCloseAlgorithmProvider(self.algorithm, 0); }
        }
    }
}

#[cfg(not(any(windows, all(target_os = "linux", target_pointer_width = "64"))))]
mod platform_hash {
    use super::VideoResult;
    pub struct Hasher;
    impl Hasher {
        pub fn new() -> VideoResult<Self> { Err("hash_unavailable") }
        pub fn update(&mut self, _: &[u8], _: bool) -> VideoResult<()> { Err("hash_unavailable") }
        pub fn finish(self) -> VideoResult<[u8; 32]> { Err("hash_unavailable") }
    }
}

fn digest_stream(mut input: impl Read, limit: u64, control: Option<&Control>) -> VideoResult<[u8; 32]> {
    let mut hash = platform_hash::Hasher::new()?;
    let mut current = [0u8; 65536];
    let mut next = [0u8; 65536];
    let mut count = input.read(&mut current).map_err(|_| "hash_read")?;
    let mut total = count as u64;
    loop {
        if let Some(control) = control { control.check()?; }
        if total > limit { return Err("hash_limit"); }
        let following = input.read(&mut next).map_err(|_| "hash_read")?;
        total = total.checked_add(following as u64).ok_or("hash_limit")?;
        if total > limit { return Err("hash_limit"); }
        hash.update(&current[..count], following != 0)?;
        if following == 0 { break; }
        std::mem::swap(&mut current, &mut next);
        count = following;
    }
    hash.finish()
}


#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct SourceIdentity([u64; 8]);

fn source_identity(file: &File, path: &Path) -> VideoResult<SourceIdentity> {
    for parent in path.ancestors().skip(1) { plain_metadata(parent, true)?; }
    plain_metadata(path, false)?;
    verify_local_handle(file, path)?;
    #[cfg(all(target_os = "linux", target_pointer_width = "64"))]
    {
        use std::os::unix::fs::MetadataExt;
        let opened = file.metadata().map_err(|_| "source_changed")?;
        let named = fs::symlink_metadata(path).map_err(|_| "source_changed")?;
        if opened.dev() != named.dev() || opened.ino() != named.ino() { return Err("source_changed"); }
        return Ok(SourceIdentity([opened.dev(), opened.ino(), opened.len(), opened.nlink(),
            opened.mtime() as u64, opened.mtime_nsec() as u64, opened.ctime() as u64, opened.ctime_nsec() as u64]));
    }
    #[cfg(windows)]
    {
        use std::os::windows::io::AsRawHandle;
        #[repr(C)]
        struct Info { attrs: u32, creation: [u32; 2], access: [u32; 2], write: [u32; 2],
            volume: u32, size_hi: u32, size_lo: u32, links: u32, index_hi: u32, index_lo: u32 }
        #[link(name = "kernel32")]
        unsafe extern "system" { fn GetFileInformationByHandle(handle: *mut std::ffi::c_void, info: *mut Info) -> i32; }
        let mut info = std::mem::MaybeUninit::<Info>::uninit();
        if unsafe { GetFileInformationByHandle(file.as_raw_handle(), info.as_mut_ptr()) } == 0 {
            return Err("source_changed");
        }
        let info = unsafe { info.assume_init() };
        let pair = |hi: u32, lo: u32| (u64::from(hi) << 32) | u64::from(lo);
        return Ok(SourceIdentity([u64::from(info.volume), pair(info.index_hi, info.index_lo),
            pair(info.size_hi, info.size_lo), u64::from(info.links), pair(info.write[1], info.write[0]),
            pair(info.creation[1], info.creation[0]), u64::from(info.attrs), 0]));
    }
    #[cfg(not(any(windows, all(target_os = "linux", target_pointer_width = "64"))))]
    Err("unsupported_platform")
}

/// Capture a selected local source's digest before constructing DecodeRequest.
/// Call off the UI thread. No decoder is started and no data is written.
pub fn fingerprint_source(path: &Path, timeout: Duration) -> VideoResult<[u8; 32]> {
    if timeout < Duration::from_secs(1) || timeout > Duration::from_secs(300) { return Err("invalid_request"); }
    let control = Control { cancelled: AtomicBool::new(false), paused: AtomicBool::new(false),
        deadline: Instant::now() + timeout };
    let format = demuxer(path)?;
    let mut file = checked_file(path)?;
    let size = file.metadata().map_err(|_| "input_read")?.len();
    if size == 0 || size > MAX_MEDIA_BYTES { return Err("input_limit"); }
    let identity = source_identity(&file, path)?;
    inspect_container(&mut file, format, size)?;
    file.seek(SeekFrom::Start(0)).map_err(|_| "input_read")?;
    let digest = digest_stream(&mut file, MAX_MEDIA_BYTES, Some(&control))?;
    if source_identity(&file, path)? != identity { return Err("source_changed"); }
    Ok(digest)
}

fn tool_path(root: &Path, name: &str, hash: [u8; 32], control: &Control) -> VideoResult<PathBuf> {
    if !local_absolute(root) { return Err("unsafe_tool"); }
    let suffix = if cfg!(windows) { ".exe" } else { "" };
    let path = root.join(format!("{name}{suffix}"));
    if digest_stream(checked_file(&path)?, MAX_TOOL, Some(control))? != hash { return Err("tool_hash"); }
    Ok(path)
}

// A watchdog retains the exact child and its limit until exit is observed.
// If the OS cannot terminate or reap it, ownership remains here.
fn reap_child(slot: &Mutex<Option<Child>>, memory: &ProbeMemory) {
    let mut killed = false;
    loop {
        let mut slot = slot.lock().unwrap_or_else(|e| e.into_inner());
        let Some(child) = slot.as_mut() else { return; };
        if matches!(child.try_wait(), Ok(Some(_))) { return; }
        if !killed {
            if child.kill().is_err() { memory.terminate_job(); }
            killed = true;
        }
        drop(slot);
        thread::sleep(Duration::from_millis(10));
    }
}

// The watchdog exists before launch and can terminate the child during pipe reads.
struct Process {
    child: Arc<Mutex<Option<Child>>>,
    done: Arc<AtomicBool>,
    watchdog: Option<JoinHandle<()>>,
    memory: Arc<ProbeMemory>,
}

impl Process {
    fn spawn(mut command: Command, control: Arc<Control>) -> VideoResult<(Self, std::process::ChildStdout, Option<std::process::ChildStderr>)> {
        control.check()?;
        let memory = Arc::new(ProbeMemory::prepare(&mut command)?);
        let child = Arc::new(Mutex::new(None::<Child>));
        let done = Arc::new(AtomicBool::new(false));
        let watch_child = Arc::clone(&child);
        let watch_done = Arc::clone(&done);
        let watch_control = Arc::clone(&control);
        let watch_memory = Arc::clone(&memory);
        let watchdog = thread::Builder::new().name("video-watchdog".into()).spawn(move || {
            loop {
                if watch_done.load(Ordering::Acquire) || watch_control.check().is_err() {
                    let launched = watch_child.lock().unwrap_or_else(|e| e.into_inner()).is_some();
                    if launched {
                        reap_child(&watch_child, &watch_memory);
                        break;
                    }
                    // Launch may still be inside the operating system.
                    if watch_done.load(Ordering::Acquire) { break; }
                }
                thread::sleep(Duration::from_millis(10));
            }
        }).map_err(|_| "worker_start")?;
        let process = Self { child, done, watchdog: Some(watchdog), memory };
        control.check()?;
        let child = match command.stdout(Stdio::piped()).spawn() {
            Ok(child) => child,
            Err(_) => { control.check()?; return Err("process_start"); }
        };
        let (stdout, stderr) = {
            let mut slot = process.child.lock().unwrap_or_else(|e| e.into_inner());
            *slot = Some(child);
            let child = slot.as_mut().ok_or("process_start")?;
            control.check()?;
            process.memory.activate(child, &control)?;
            control.check()?;
            let stdout = child.stdout.take().ok_or("process_start")?;
            (stdout, child.stderr.take())
        };
        Ok((process, stdout, stderr))
    }

    fn finish(&mut self, control: &Control) -> VideoResult<()> {
        loop {
            control.check()?;
            let status = self.child.lock().unwrap_or_else(|e| e.into_inner())
                .as_mut().ok_or("process_wait")?.try_wait().map_err(|_| "process_wait")?;
            if let Some(status) = status {
                return if status.success() { Ok(()) } else { Err("decode_failed") };
            }
            thread::sleep(Duration::from_millis(10));
        }
    }
}

impl Drop for Process {
    fn drop(&mut self) {
        self.done.store(true, Ordering::Release);
        // The lease must remain live until the child exits. An unresponsive OS
        // can delay this join; never detach the worker or report a completed exit.
        if let Some(watchdog) = self.watchdog.take() { let _ = watchdog.join(); }
        // Also cover a watchdog panic or a launch failure before activation.
        reap_child(&self.child, &self.memory);
    }
}

fn base_command(program: &Path, root: &Path) -> Command {
    let mut command = Command::new(program);
    // Fixed tools only. Never resolve a program or input through PATH or a shell.
    command.env_clear().current_dir(root).stdin(Stdio::null());
    command
}

fn input_options(command: &mut Command, format: &str) {
    // These are aliases of the forced demuxer, not additional input formats.
    let aliases = match format {
        "mov" => "mov,mp4,m4a,3gp,3g2,mj2",
        "matroska" => "matroska,webm",
        "avi" => "avi",
        _ => "",
    };
    command.args(["-max_alloc", "268435456", "-protocol_whitelist", "fd",
        "-format_whitelist", aliases, "-probesize", "8388608", "-analyzeduration", "5000000",
        "-f", format]);
    if format == "mov" {
        command.args(["-enable_drefs", "0", "-use_absolute_path", "0"]);
    }
}

fn require_process_limit() -> VideoResult<()> {
    if cfg!(all(windows, not(shadowplayer_suspended_child))) { return Err("windows_rust_version"); }
    if !cfg!(any(windows, all(target_os = "linux", target_pointer_width = "64"))) {
        return Err("unsupported_platform");
    }
    Ok(())
}

// Limit every probe and decode process independently of FFmpeg's allocation limit.
// Failure to establish the limit rejects startup without an unrestricted fallback.
#[cfg(all(windows, shadowplayer_suspended_child))]
struct ProbeMemory {
    handle: std::os::windows::io::OwnedHandle,
}

#[cfg(all(windows, shadowplayer_suspended_child))]
impl ProbeMemory {
    fn prepare(command: &mut Command) -> VideoResult<Self> {
        use std::ffi::c_void;
        use std::os::windows::process::CommandExt;
        #[repr(C)]
        struct Basic {
            process_time: i64, job_time: i64, flags: u32,
            min_working_set: usize, max_working_set: usize, active_processes: u32,
            affinity: usize, priority: u32, scheduling: u32,
        }
        #[repr(C)]
        struct Extended {
            basic: Basic, io: [u64; 6], process_memory: usize, job_memory: usize,
            peak_process_memory: usize, peak_job_memory: usize,
        }
        #[link(name = "kernel32")]
        unsafe extern "system" {
            fn CreateJobObjectW(attributes: *mut c_void, name: *const u16) -> *mut c_void;
            fn SetInformationJobObject(job: *mut c_void, class: i32, info: *const c_void, size: u32) -> i32;
        }
        let handle = unsafe { CreateJobObjectW(std::ptr::null_mut(), std::ptr::null()) };
        if handle.is_null() { return Err("probe_memory_limit"); }
        let guard = Self { handle: unsafe { std::os::windows::io::FromRawHandle::from_raw_handle(handle) } };
        // PROCESS_MEMORY | ACTIVE_PROCESS | KILL_ON_JOB_CLOSE.
        let mut info: Extended = unsafe { std::mem::zeroed() };
        info.basic.flags = 0x100 | 0x8 | 0x2000;
        info.basic.active_processes = 1;
        info.process_memory = 512 * 1024 * 1024;
        if unsafe { SetInformationJobObject(handle, 9, &info as *const _ as *const c_void,
            std::mem::size_of::<Extended>() as u32) } == 0
        {
            return Err("probe_memory_limit");
        }
        // CREATE_NO_WINDOW | CREATE_SUSPENDED. No child code runs before assignment.
        command.creation_flags(0x0800_0000 | 0x0000_0004);
        Ok(guard)
    }

    fn activate(&self, child: &Child, control: &Control) -> VideoResult<()> {
        use std::ffi::c_void;
        use std::os::windows::io::AsRawHandle;
        use std::os::windows::process::ChildExt;
        #[link(name = "kernel32")]
        unsafe extern "system" {
            fn AssignProcessToJobObject(job: *mut c_void, process: *mut c_void) -> i32;
            fn ResumeThread(thread: *mut c_void) -> u32;
        }
        control.check()?;
        if unsafe { AssignProcessToJobObject(self.handle.as_raw_handle(), child.as_raw_handle()) } == 0 {
            return Err("probe_memory_limit");
        }
        control.check()?;
        // The thread must have exactly the initial suspend count.
        if unsafe { ResumeThread(child.main_thread_handle().as_raw_handle()) } != 1 {
            return Err("process_start");
        }
        Ok(())
    }

    fn terminate_job(&self) {
        #[link(name = "kernel32")]
        unsafe extern "system" { fn TerminateJobObject(job: *mut std::ffi::c_void, code: u32) -> i32; }
        use std::os::windows::io::AsRawHandle;
        unsafe { TerminateJobObject(self.handle.as_raw_handle(), 1); }
    }
}



#[cfg(all(windows, not(shadowplayer_suspended_child)))]
struct ProbeMemory;

#[cfg(all(windows, not(shadowplayer_suspended_child)))]
impl ProbeMemory {
    fn prepare(_: &mut Command) -> VideoResult<Self> { Err("windows_rust_version") }
    fn activate(&self, _: &Child, _: &Control) -> VideoResult<()> { Err("windows_rust_version") }
    fn terminate_job(&self) {}
}

#[cfg(all(target_os = "linux", target_pointer_width = "64"))]
struct ProbeMemory;

#[cfg(all(target_os = "linux", target_pointer_width = "64"))]
impl ProbeMemory {
    fn prepare(command: &mut Command) -> VideoResult<Self> {
        use std::os::unix::process::CommandExt;
        #[repr(C)]
        struct Limit { current: u64, maximum: u64 }
        unsafe extern "C" { fn setrlimit(resource: i32, limit: *const Limit) -> i32; }
        // Set RLIMIT_AS in the child before exec. No allocation in the hook.
        unsafe {
            command.pre_exec(|| {
                let limit = Limit { current: 512 * 1024 * 1024, maximum: 512 * 1024 * 1024 };
                if setrlimit(9, &limit) != 0 { Err(std::io::Error::last_os_error()) } else { Ok(()) }
            });
        }
        Ok(Self)
    }

    fn activate(&self, _: &Child, control: &Control) -> VideoResult<()> { control.check() }
    fn terminate_job(&self) {}
}

#[cfg(not(any(windows, all(target_os = "linux", target_pointer_width = "64"))))]
struct ProbeMemory;

#[cfg(not(any(windows, all(target_os = "linux", target_pointer_width = "64"))))]
impl ProbeMemory {
    fn prepare(_: &mut Command) -> VideoResult<Self> { Err("unsupported_platform") }
    fn activate(&self, _: &Child, _: &Control) -> VideoResult<()> { Err("unsupported_platform") }
    fn terminate_job(&self) {}
}

// Only the probe process exit is translated. Cancellation and control errors remain intact.
fn probe_finish_error(code: &'static str) -> &'static str {
    if code == "decode_failed" { "probe_failed" } else { code }
}

/// FFprobe output is bounded before parsing. Reject duplicate keys in the
/// exceptional fallback rather than accepting the last conflicting value.
struct UniqueProbe(serde_json::Value);

impl<'de> serde::Deserialize<'de> for UniqueProbe {
    fn deserialize<D: serde::Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        struct ProbeVisitor;
        impl<'de> serde::de::Visitor<'de> for ProbeVisitor {
            type Value = UniqueProbe;
            fn expecting(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
                f.write_str("a JSON value with unique keys")
            }
            fn visit_unit<E: serde::de::Error>(self) -> Result<Self::Value, E> {
                Ok(UniqueProbe(serde_json::Value::Null))
            }
            fn visit_bool<E: serde::de::Error>(self, v: bool) -> Result<Self::Value, E> {
                Ok(UniqueProbe(v.into()))
            }
            fn visit_i64<E: serde::de::Error>(self, v: i64) -> Result<Self::Value, E> {
                Ok(UniqueProbe(v.into()))
            }
            fn visit_u64<E: serde::de::Error>(self, v: u64) -> Result<Self::Value, E> {
                Ok(UniqueProbe(v.into()))
            }
            fn visit_f64<E: serde::de::Error>(self, v: f64) -> Result<Self::Value, E> {
                serde_json::Number::from_f64(v).map(|n| UniqueProbe(n.into()))
                    .ok_or_else(|| E::custom("invalid number"))
            }
            fn visit_str<E: serde::de::Error>(self, v: &str) -> Result<Self::Value, E> {
                Ok(UniqueProbe(v.into()))
            }
            fn visit_seq<A: serde::de::SeqAccess<'de>>(self, mut seq: A) -> Result<Self::Value, A::Error> {
                let mut values = Vec::new();
                while let Some(value) = seq.next_element::<UniqueProbe>()? { values.push(value.0); }
                Ok(UniqueProbe(values.into()))
            }
            fn visit_map<A: serde::de::MapAccess<'de>>(self, mut map: A) -> Result<Self::Value, A::Error> {
                let mut values = serde_json::Map::new();
                while let Some((key, value)) = map.next_entry::<String, UniqueProbe>()? {
                    if values.insert(key, value.0).is_some() {
                        return Err(serde::de::Error::custom("duplicate key"));
                    }
                }
                Ok(UniqueProbe(values.into()))
            }
        }
        deserializer.deserialize_any(ProbeVisitor)
    }
}
/// Only an explicit zero/zero mp4v report may use the container fallback.
fn zero_mp4v_index(bytes: &[u8]) -> Option<u32> {
    if bytes.len() as u64 > MAX_PROBE { return None; }
    let value = serde_json::from_slice::<UniqueProbe>(bytes).ok()?.0;
    if value.as_object()?.keys().any(|key|
        !["streams", "format", "chapters", "programs", "stream_groups"].contains(&key.as_str()))
    {
        return None;
    }
    if let Some(format) = value.get("format") {
        let fields = format.as_object()?;
        if fields.len() != 1 || !fields.get("format_name")?.as_str()?.split(',').any(|s| s == "mov") {
            return None;
        }
    }
    if ["chapters", "programs", "stream_groups"].iter().any(|key|
        value.get(*key).is_some_and(|v| v.as_array().map_or(true, |a| !a.is_empty())))
    {
        return None;
    }
    let streams = value["streams"].as_array()?;
    if streams.is_empty() || streams.len() > 128 { return None; }
    let mut indices = std::collections::BTreeSet::new();
    let mut video = None;
    for stream in streams {
        if stream.as_object()?.keys().any(|key| !["index", "codec_type", "codec_name",
            "codec_tag_string", "width", "height", "disposition"].contains(&key.as_str()))
        {
            return None;
        }
        let index = stream["index"].as_u64().filter(|n| *n <= 65535)? as u32;
        if !indices.insert(index) { return None; }
        match stream["codec_type"].as_str()? {
            "video" => {
                if video.is_some() || stream["disposition"].as_object()?.len() != 1
                    || stream["disposition"]["attached_pic"].as_u64() != Some(0)
                    || stream["codec_name"].as_str() != Some("mpeg4")
                    || stream["codec_tag_string"].as_str() != Some("mp4v")
                    || stream["width"].as_u64() != Some(0) || stream["height"].as_u64() != Some(0)
                {
                    return None;
                }
                video = Some(index);
            }
            "audio" | "subtitle" => {}
            _ => return None,
        }
    }
    video
}

/// Identify the same stream in the already completed full probe.
fn is_mp4v_probe(bytes: &[u8], index: u32) -> VideoResult<bool> {
    let value: serde_json::Value = serde_json::from_slice(bytes).map_err(|_| "probe_failed")?;
    let streams = value["streams"].as_array().ok_or("probe_failed")?;
    let stream = streams.iter().find(|s| s["index"].as_u64() == Some(u64::from(index)))
        .ok_or("probe_failed")?;
    let codec = stream["codec_name"].as_str();
    let tag = stream["codec_tag_string"].as_str();
    if tag == Some("mp4v") && codec != Some("mpeg4") { return Err("probe_failed"); }
    if codec == Some("mpeg4") && tag.is_none() { return Err("probe_failed"); }
    Ok(codec == Some("mpeg4") && tag == Some("mp4v"))
}

fn header_dimensions<R: Read + Seek>(bytes: &[u8], format: &str, reader: &mut R,
    size: u64, control: &Control) -> VideoResult<(VideoDimensions, bool)>
{
    match parse_probe(bytes) {
        Ok((_, width, height)) => Ok((VideoDimensions { width, height }, false)),
        Err("image_limit") if format == "mov" && zero_mp4v_index(bytes).is_some() => {
            mov_mp4v_dimensions(reader, size, control).map(|dimensions| (dimensions, true))
        }
        Err(error) => Err(error),
    }
}
fn probe_dimensions(program: &Path, root: &Path, file: &mut File, format: &str,
    size: u64, control: &Arc<Control>) -> VideoResult<(VideoDimensions, bool)>
{
    control.check()?;
    let mut command = base_command(program, root);
    input_options(&mut command, format);
    // Do not call avformat_find_stream_info, request frames, or start FFmpeg.
    // Only explicit zero/zero mp4v dimensions may use the verified local header.
    command.args(["-v", "error", "-nofind_stream_info", "-show_entries",
        "stream=index,codec_type,codec_name,codec_tag_string,width,height:stream_disposition=attached_pic:format=format_name:chapter=id:program=program_id",
        "-of", "json", "-i", "fd:"]);
    command.stdin(Stdio::from(file.try_clone().map_err(|_| "input_read")?)).stderr(Stdio::null());
    let (mut process, output, _) = Process::spawn(command, Arc::clone(control))?;
    let mut bytes = Vec::new();
    output.take(MAX_PROBE + 1).read_to_end(&mut bytes).map_err(|_| "probe_failed")?;
    if bytes.len() as u64 > MAX_PROBE { return Err("probe_limit"); }
    process.finish(control).map_err(probe_finish_error)?;
    control.check()?;
    header_dimensions(&bytes, format, file, size, control)
}

fn probe_source(tools: VerifiedTools, path: &Path, expected: [u8; 32],
    control: &Arc<Control>) -> VideoResult<VideoDimensions>
{
    control.check()?;
    let format = demuxer(path)?;
    let mut file = checked_file(path)?;
    let size = file.metadata().map_err(|_| "input_read")?.len();
    if size == 0 || size > MAX_MEDIA_BYTES { return Err("input_limit"); }
    let identity = source_identity(&file, path)?;
    if digest_stream(&mut file, MAX_MEDIA_BYTES, Some(control))? != expected
        || source_identity(&file, path)? != identity
    {
        return Err("source_changed");
    }
    file.seek(SeekFrom::Start(0)).map_err(|_| "input_read")?;
    inspect_container(&mut file, format, size)?;
    file.seek(SeekFrom::Start(0)).map_err(|_| "input_read")?;
    let ffprobe = tool_path(&tools.install_root, "ffprobe", tools.ffprobe_sha256, control)?;
    let (dimensions, fallback) = probe_dimensions(&ffprobe, &tools.install_root, &mut file, format, size, control)?;
    if source_identity(&file, path)? != identity { return Err("source_changed"); }
    file.seek(SeekFrom::Start(0)).map_err(|_| "source_changed")?;
    if digest_stream(&mut file, MAX_MEDIA_BYTES, Some(control))? != expected
        || source_identity(&file, path)? != identity
    {
        return Err("source_changed");
    }
    control.check()?;
    if fallback { record_fallback(expected, dimensions)?; }
    Ok(dimensions)
}

fn probe(program: &Path, root: &Path, file: &mut File, format: &str,
    control: &Arc<Control>, fallback: Option<VideoDimensions>) -> VideoResult<(u32, u32, u32, (u32, u32))>
{
    let mut command = base_command(program, root);
    input_options(&mut command, format);
    command.args(["-v", "error", "-show_entries",
        "stream=index,codec_type,codec_name,codec_tag_string,width,height,time_base:stream_disposition=attached_pic:format=format_name:chapter=id:program=program_id",
        "-of", "json", "-i", "fd:"]);
    command.stdin(Stdio::from(file.try_clone().map_err(|_| "input_read")?)).stderr(Stdio::null());
    let (mut process, output, _) = Process::spawn(command, Arc::clone(control))?;
    let mut bytes = Vec::new();
    output.take(MAX_PROBE + 1).read_to_end(&mut bytes).map_err(|_| "probe_failed")?;
    if bytes.len() as u64 > MAX_PROBE { return Err("probe_limit"); }
    process.finish(control).map_err(probe_finish_error)?;
    let result = parse_probe(&bytes)?;
    verify_full_dimensions(&bytes, format, result, fallback)?;
    let timebase = probe_timebase(&bytes, result.0)?;
    Ok((result.0, result.1, result.2, timebase))
}

// OpenAI-Codex_ClipBoundAL_Timebase: Use only the selected video stream's clock.
fn probe_timebase(bytes: &[u8], index: u32) -> VideoResult<(u32, u32)> {
    if bytes.len() as u64 > MAX_PROBE { return Err("probe_limit"); }
    let value = serde_json::from_slice::<UniqueProbe>(bytes).map_err(|_| "timestamp")?.0;
    let streams = value["streams"].as_array().ok_or("timestamp")?;
    if streams.len() > 128 { return Err("timestamp"); }
    let mut selected = streams.iter().filter(|s| s["index"].as_u64() == Some(u64::from(index))
        && s["codec_type"].as_str() == Some("video"));
    let stream = selected.next().ok_or("timestamp")?;
    if selected.next().is_some() { return Err("timestamp"); }
    let (num, den) = stream["time_base"].as_str().and_then(|s| s.split_once('/')).ok_or("timestamp")?;
    let num = u32::try_from(show_decimal(num)?).map_err(|_| "timestamp")?;
    let den = u32::try_from(show_decimal(den)?).map_err(|_| "timestamp")?;
    if num == 0 || den == 0 || num > i32::MAX as u32 || den > i32::MAX as u32 {
        return Err("timestamp");
    }
    Ok((num, den))
}

fn parse_probe(bytes: &[u8]) -> VideoResult<(u32, u32, u32)> {
    let value: serde_json::Value = serde_json::from_slice(bytes).map_err(|_| "probe_failed")?;
    if ["chapters", "programs"].iter().any(|key| value[key].as_array().is_some_and(|a| !a.is_empty())) {
        return Err("external_reference");
    }
    let streams = value["streams"].as_array().ok_or("probe_failed")?;
    if streams.len() > 128 { return Err("probe_limit"); }
    let mut video = None;
    for stream in streams {
        match stream["codec_type"].as_str() {
            Some("video") => {
                if video.is_some() || stream["disposition"]["attached_pic"].as_u64() != Some(0) {
                    return Err("unsupported_media");
                }
                let index = stream["index"].as_u64().filter(|n| *n <= 65535).ok_or("probe_failed")? as u32;
                let width = stream["width"].as_u64().filter(|n| *n > 0 && *n <= 8192).ok_or("image_limit")? as u32;
                let height = stream["height"].as_u64().filter(|n| *n > 0 && *n <= 8192).ok_or("image_limit")? as u32;
                if u64::from(width) * u64::from(height) > MAX_PIXELS { return Err("image_limit"); }
                video = Some((index, width, height));
            }
            Some("audio" | "subtitle") => {}
            _ => return Err("unsupported_media"),
        }
    }
    video.ok_or("unsupported_media")
}

#[derive(Clone, Copy, Debug)]
struct Stamp {
    index: u64,
    pts: i64,
    duration: i64,
    numerator: u32,
    denominator: u32,
}

fn stamp_ms(stamp: Stamp) -> VideoResult<u64> {
    if stamp.pts < 0 || stamp.numerator == 0 || stamp.denominator == 0 { return Err("timestamp"); }
    let ms = i128::from(stamp.pts) * i128::from(stamp.numerator) * 1000 / i128::from(stamp.denominator);
    if ms > i128::from(MAX_TIMELINE_MS) { return Err("timestamp"); }
    Ok(ms as u64)
}

// OpenAI-Codex_ClipBoundAL: Match whole field names, including values that fill
// showinfo's minimum column width. The *_time fields are deliberately ignored.
fn show_field<'a>(words: &[&'a str], key: &str) -> VideoResult<Option<&'a str>> {
    let mut found = None;
    for (index, word) in words.iter().enumerate() {
        if let Some(value) = word.strip_prefix(key) {
            if found.is_some() { return Err("timestamp"); }
            found = Some(if value.is_empty() { *words.get(index + 1).ok_or("timestamp")? } else { value });
        }
    }
    Ok(found)
}

fn show_decimal(value: &str) -> VideoResult<i64> {
    if value.is_empty() || !value.bytes().all(|b| b.is_ascii_digit())
        || (value.len() > 1 && value.starts_with('0'))
    { return Err("timestamp"); }
    value.parse().map_err(|_| "timestamp")
}

// Compare rational video time without rounding a fractional frame to milliseconds.
fn stamp_covers_end(stamp: Stamp, end_ms: u64) -> VideoResult<bool> {
    if stamp.pts < 0 || stamp.duration <= 0 || stamp.numerator == 0 || stamp.denominator == 0
        || end_ms > MAX_TIMELINE_MS
    { return Err("timestamp"); }
    stamp_ms(stamp)?;
    let scale = i128::from(stamp.numerator).checked_mul(1000).ok_or("timestamp")?;
    let den = i128::from(stamp.denominator);
    let duration = i128::from(stamp.duration).checked_mul(scale).ok_or("timestamp")?;
    if duration > i128::from(MAX_TIMELINE_MS).checked_mul(den).ok_or("timestamp")? {
        return Err("timestamp");
    }
    let end_ticks = stamp.pts.checked_add(stamp.duration).ok_or("timestamp")?;
    let end = i128::from(end_ticks).checked_mul(scale).ok_or("timestamp")?;
    let required = i128::from(end_ms).checked_mul(den).ok_or("timestamp")?;
    Ok(end >= required)
}

// showinfo reports original PTS and duration after trim, before setpts. Never expose
// diagnostic lines, which can contain container metadata.
fn parse_raw_stamp(line: &str, timebase: &mut Option<(u32, u32)>) -> VideoResult<Option<Stamp>> {
    if !line.contains("Parsed_showinfo_") { return Ok(None); }
    if let Some((_, rest)) = line.split_once("config in time_base: ") {
        if rest.contains("config in time_base: ") { return Err("timestamp"); }
        let ratio = rest.split_whitespace().next().ok_or("timestamp")?.trim_end_matches(',');
        let (num, den) = ratio.split_once('/').ok_or("timestamp")?;
        let num = num.parse::<u32>().map_err(|_| "timestamp")?;
        let den = den.parse::<u32>().map_err(|_| "timestamp")?;
        if num == 0 || den == 0 || timebase.is_some_and(|old| old != (num, den)) { return Err("timestamp"); }
        *timebase = Some((num, den));
        return Ok(None);
    }
    let words: Vec<&str> = line.split_whitespace().collect();
    let index = show_field(&words, "n:")?;
    let pts = show_field(&words, "pts:")?;
    let duration = show_field(&words, "duration:")?;
    if index.is_none() && pts.is_none() && duration.is_none() { return Ok(None); }
    let index = show_decimal(index.ok_or("timestamp")?)? as u64;
    let pts = show_signed(pts.ok_or("timestamp")?)?;
    let duration = show_decimal(duration.ok_or("timestamp")?)?;
    let (numerator, denominator) = timebase.ok_or("timestamp")?;
    let stamp = Stamp { index, pts, duration, numerator, denominator };
    Ok(Some(stamp))
}

// OpenAI-Codex_TimestampAP: Preserve signed source PTS until the measured origin is known.
const MAX_EXACT_PTS: i64 = 9_007_199_254_740_991;

fn show_signed(value: &str) -> VideoResult<i64> {
    let (negative, digits) = match value.strip_prefix('-') {
        Some(digits) => (true, digits), None => (false, value),
    };
    let magnitude = show_decimal(digits)?;
    if magnitude > MAX_EXACT_PTS || (negative && magnitude == 0) { return Err("timestamp"); }
    Ok(if negative { -magnitude } else { magnitude })
}

fn normalize_stamp(mut stamp: Stamp, origin: i64) -> VideoResult<Stamp> {
    stamp.pts = stamp.pts.checked_sub(origin).ok_or("timestamp")?;
    stamp_ms(stamp)?;
    // A zero intermediate duration is provisional; the final frame must prove coverage.
    if stamp.duration > 0 { stamp_covers_end(stamp, 0)?; }
    Ok(stamp)
}

#[cfg(test)]
fn parse_stamp(line: &str, timebase: &mut Option<(u32, u32)>) -> VideoResult<Option<Stamp>> {
    parse_raw_stamp(line, timebase)?.map(|stamp| normalize_stamp(stamp, 0)).transpose()
}

fn read_stamps(stderr: std::process::ChildStderr, sender: mpsc::Sender<VideoResult<Stamp>>,
    limit: u64) -> VideoResult<()>
{
    let mut reader = BufReader::new(stderr);
    let mut timebase = None;
    let mut total = 0usize;
    let mut count = 0u64;
    loop {
        let mut line = Vec::new();
        let n = (&mut reader).take(8193).read_until(b'\n', &mut line).map_err(|_| "decode_failed")?;
        if n == 0 { break; }
        total = total.checked_add(n).ok_or("decode_limit")?;
        if n > 8192 || total > MAX_LOG { return Err("decode_limit"); }
        let line = String::from_utf8_lossy(&line);
        if let Some(stamp) = parse_raw_stamp(&line, &mut timebase)? {
            count += 1;
            if count > limit + 2 { return Err("decode_limit"); }
            if sender.send(Ok(stamp)).is_err() { break; }
        }
    }
    Ok(())
}

fn next_stamp(receiver: &mpsc::Receiver<VideoResult<Stamp>>, control: &Control) -> VideoResult<Stamp> {
    loop {
        control.ready()?;
        match receiver.recv_timeout(Duration::from_millis(10)) {
            Ok(result) => return result,
            Err(mpsc::RecvTimeoutError::Timeout) => {}
            Err(mpsc::RecvTimeoutError::Disconnected) => return Err("timestamp"),
        }
    }
}

fn frame_limit(width: u32, height: u32) -> VideoResult<u64> {
    let pixels = u64::from(width) * u64::from(height);
    if pixels == 0 || pixels > MAX_PIXELS { return Err("image_limit"); }
    let limit = MAX_FRAMES.min(MAX_TOTAL_PIXELS / pixels);
    if limit == 0 { return Err("decode_limit"); }
    Ok(limit)
}

// Convert half-open millisecond boundaries to the first video tick at or
// after each boundary. Time-valued trim options round on coarse clocks.
fn trim_ticks(start_ms: u64, end_ms: u64, base: (u32, u32)) -> VideoResult<(i64, i64)> {
    let (num, den) = base;
    if start_ms >= end_ms || end_ms > MAX_TIMELINE_MS || num == 0 || den == 0
        || num > i32::MAX as u32 || den > i32::MAX as u32 { return Err("timestamp"); }
    let divisor = u128::from(num).checked_mul(1000).ok_or("timestamp")?;
    let ceil_tick = |ms: u64| -> VideoResult<i64> {
        let scaled = u128::from(ms).checked_mul(u128::from(den)).ok_or("timestamp")?;
        let rounded = scaled.checked_add(divisor - 1).ok_or("timestamp")? / divisor;
        i64::try_from(rounded).map_err(|_| "timestamp")
    };
    Ok((ceil_tick(start_ms)?, ceil_tick(end_ms)?))
}

fn same_timebase(a: (u32, u32), b: (u32, u32)) -> bool {
    a.0 != 0 && a.1 != 0 && b.0 != 0 && b.1 != 0
        && u64::from(a.0) * u64::from(b.1) == u64::from(b.0) * u64::from(a.1)
}

// OpenAI-Codex_TimestampAP: Trim in the original clock. showinfo must precede
// setpts because setpts clears frame duration in the pinned FFmpeg version.
fn time_filter(start_ms: u64, end_ms: u64, rect: Rect, base: (u32, u32), origin: i64) -> VideoResult<String> {
    let (start, end) = trim_ticks(start_ms, end_ms, base)?;
    if start == end { return Err("empty_clip"); }
    let absolute = |tick: i64| -> VideoResult<i64> {
        let pts = origin.checked_add(tick).ok_or("timestamp")?;
        if !(-MAX_EXACT_PTS..=MAX_EXACT_PTS).contains(&pts) { return Err("timestamp"); }
        Ok(pts)
    };
    if !(-MAX_EXACT_PTS..=MAX_EXACT_PTS).contains(&origin) { return Err("timestamp"); }
    let start = absolute(start)?;
    let end = absolute(end)?;
    Ok(format!("trim=start_pts={start}:end_pts={end},format=rgb24,crop={}:{}:{}:{}:exact=1,showinfo=checksum=0,setpts='PTS-({origin})'",
        rect.w, rect.h, rect.x, rect.y))
}

// OpenAI-Codex_TimestampAP: Both passes use the same pinned decoder options and open file.
fn video_command(program: &Path, root: &Path, file: &File, format: &str, stream: u32) -> VideoResult<Command> {
    let mut command = base_command(program, root);
    command.args(["-hide_banner", "-nostdin", "-nostats", "-loglevel", "info", "-threads", "1", "-filter_threads", "1"]);
    input_options(&mut command, format);
    command.args(["-noautorotate", "-i", "fd:", "-map", &format!("0:{stream}"),
        "-an", "-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1"]);
    command.stdin(Stdio::from(file.try_clone().map_err(|_| "input_read")?)).stderr(Stdio::piped());
    Ok(command)
}

// OpenAI-Codex_AviClockAS: The absolute source-clock trim owns the output boundary.
// A second relative -t can round to zero/one ticks on coarse clocks and drop
// an authorized frame. Keep the frame cap and the worker deadline instead.
fn decode_output_options(command: &mut Command, filter: &str, limit: u64) -> VideoResult<()> {
    let cap = limit.checked_add(1).ok_or("decode_limit")?.to_string();
    command.args(["-vf", filter, "-fps_mode", "passthrough", "-threads", "1",
        "-frames:v", &cap, "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]);
    Ok(())
}

// Measure the first decoded presentation timestamp without retaining source pixels.
// The sole output pixel is overwritten before it crosses the process boundary.
fn video_origin(program: &Path, root: &Path, file: &File, format: &str, stream: u32,
    base: (u32, u32), rect: Rect, control: &Arc<Control>) -> VideoResult<i64>
{
    let mut command = video_command(program, root, file, format, stream)?;
    let filter = format!("trim=end_frame=1,showinfo=checksum=0,format=rgb24,crop=1:1:{}:{}:exact=1,drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill", rect.x, rect.y);
    command.args(["-vf", &filter, "-fps_mode", "passthrough", "-threads", "1",
        "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]);
    let (mut process, output, stderr) = Process::spawn(command, Arc::clone(control))?;
    let stderr = stderr.ok_or("process_start")?;
    let (send, receive) = mpsc::channel();
    let logger = thread::Builder::new().name("video-origin".into()).spawn(move || {
        let result = read_stamps(stderr, send.clone(), 1);
        if let Err(code) = result { let _ = send.send(Err(code)); }
        result
    }).map_err(|_| "worker_start")?;
    let result = (|| {
        let mut pixel = Vec::new();
        output.take(4).read_to_end(&mut pixel).map_err(|_| "decode_failed")?;
        if pixel.len() != 3 { return Err("timestamp"); }
        let stamp = next_stamp(&receive, control)?;
        process.finish(control)?;
        if stamp.index != 0 || !same_timebase((stamp.numerator, stamp.denominator), base) {
            return Err("timestamp");
        }
        normalize_stamp(stamp, stamp.pts)?;
        Ok(stamp.pts)
    })();
    drop(process);
    let logged = logger.join().unwrap_or(Err("worker_failed"));
    let origin = result?;
    logged?;
    if receive.try_recv().is_ok() { return Err("timestamp"); }
    control.check()?;
    Ok(origin)
}

fn decode(tools: VerifiedTools, request: DecodeRequest, decode_start_ms: u64, scope: Option<(RegionScope, u8)>, control: Arc<Control>,
    sender: mpsc::SyncSender<FeatureFrame>) -> VideoResult<()>
{
    control.ready()?;
    let format = demuxer(&request.file)?;
    let mut file = checked_file(&request.file)?;
    let size = file.metadata().map_err(|_| "input_read")?.len();
    if size == 0 || size > MAX_MEDIA_BYTES { return Err("input_limit"); }
    let identity = source_identity(&file, &request.file)?;
    let digest = digest_stream(&mut file, MAX_MEDIA_BYTES, Some(&control))?;
    if digest != request.expected_sha256 || source_identity(&file, &request.file)? != identity {
        return Err("source_changed");
    }
    file.seek(SeekFrom::Start(0)).map_err(|_| "input_read")?;
    inspect_container(&mut file, format, size)?;
    file.seek(SeekFrom::Start(0)).map_err(|_| "input_read")?;
    let ffprobe = tool_path(&tools.install_root, "ffprobe", tools.ffprobe_sha256, &control)?;
    control.check()?;
    let fallback = if format == "mov" { recorded_fallback(request.expected_sha256)? } else { None };
    let (stream, width, height, timebase) = probe(&ffprobe, &tools.install_root, &mut file, format, &control, fallback)?;
    if !request.rect.valid_for(width, height) || request.masks.iter().any(|m| !m.valid_for(width, height)) {
        return Err("invalid_region");
    }
    let frame_bytes = u64::from(request.rect.w) * u64::from(request.rect.h) * 3;
    let limit = frame_limit(width, height)?;
    file.seek(SeekFrom::Start(0)).map_err(|_| "input_read")?;
    let ffmpeg = tool_path(&tools.install_root, "ffmpeg", tools.ffmpeg_sha256, &control)?;
    control.ready()?;
    let origin = video_origin(&ffmpeg, &tools.install_root, &file, format, stream, timebase, request.rect, &control)?;
    if source_identity(&file, &request.file)? != identity { return Err("source_changed"); }
    file.seek(SeekFrom::Start(0)).map_err(|_| "input_read")?;
    let ffmpeg = tool_path(&tools.install_root, "ffmpeg", tools.ffmpeg_sha256, &control)?;
    control.ready()?;
    let mut command = video_command(&ffmpeg, &tools.install_root, &file, format, stream)?;
    let r = request.rect;
    let filter = time_filter(decode_start_ms, request.end_ms, r, timebase, origin)?;
    decode_output_options(&mut command, &filter, limit)?;
    let (mut process, mut output, stderr) = Process::spawn(command, Arc::clone(&control))?;
    let stderr = stderr.ok_or("process_start")?;
    let (stamp_send, stamp_receive) = mpsc::channel();
    let logger = thread::Builder::new().name("video-timestamps".into())
        .spawn(move || {
            let result = read_stamps(stderr, stamp_send.clone(), limit);
            if let Err(code) = result { let _ = stamp_send.send(Err(code)); }
            result
        }).map_err(|_| "worker_start")?;
    let result = (|| {
        let mut extractor = FeatureExtractor::default();
        let mut index = 0u64;
        let mut last_pts = None;
        let mut last_stamp = None;
        let mut emitted = false;
        loop {
            control.ready()?;
            let mut rgb = vec![0u8; frame_bytes as usize];
            let n = output.read(&mut rgb[..1]).map_err(|_| "decode_failed")?;
            if n == 0 { break; }
            if index >= limit { return Err("decode_limit"); }
            output.read_exact(&mut rgb[1..]).map_err(|_| "decode_failed")?;
            let stamp = normalize_stamp(next_stamp(&stamp_receive, &control)?, origin)?;
            if !same_timebase((stamp.numerator, stamp.denominator), timebase)
                || stamp.index != index || last_pts.is_some_and(|pts| stamp.pts <= pts) {
                return Err("timestamp");
            }
            last_pts = Some(stamp.pts);
            last_stamp = Some(stamp);
            index += 1;
            let at_ms = stamp_ms(stamp)?;
            if at_ms < decode_start_ms || at_ms >= request.end_ms { return Err("timestamp"); }
            // Warm-up uses the identical masking and extraction path. Its
            // pixels and features never cross the decoder boundary.
            let publish = at_ms >= request.start_ms;
            let mut frame = extract_frame(&mut extractor, &request, scope, at_ms, rgb, (width, height))?;
            if !publish { continue; }
            loop {
                control.ready()?;
                match sender.try_send(frame) {
                    Ok(()) => { emitted = true; break; }
                    Err(mpsc::TrySendError::Full(value)) => { frame = value; thread::sleep(Duration::from_millis(5)); }
                    Err(mpsc::TrySendError::Disconnected(_)) => return Err("cancelled"),
                }
            }
        }
        process.finish(&control)?;
        if !emitted { return Err("empty_clip"); }
        // EOF may precede the requested video boundary. Only the
        // last frame actually read can prove coverage of the half-open end.
        if !stamp_covers_end(last_stamp.ok_or("timestamp")?, request.end_ms)? {
            return Err("timestamp");
        }
        Ok(())
    })();
    // Kill/reap before joining the log reader on every error path.
    drop(process);
    let log_result = logger.join().unwrap_or(Err("worker_failed"));
    // A logged frame without a matching output frame cannot establish coverage.
    // Preserve cancellation and resource errors on interrupted paths.
    if result.is_ok() || result == Err("empty_clip") {
        log_result?;
        if stamp_receive.try_recv().is_ok() { return Err("timestamp"); }
    }
    result?;
    log_result?;
    // Recheck the same open handle and its name before any result is final.
    if source_identity(&file, &request.file).map_err(|_| "source_changed")? != identity {
        return Err("source_changed");
    }
    file.seek(SeekFrom::Start(0)).map_err(|_| "source_changed")?;
    let final_digest = digest_stream(&mut file, MAX_MEDIA_BYTES, Some(&control))?;
    if final_digest != request.expected_sha256
        || source_identity(&file, &request.file).map_err(|_| "source_changed")? != identity {
        return Err("source_changed");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn probe_exit_preserves_control_failures() {
        assert_eq!(probe_finish_error("decode_failed"), "probe_failed");
        for code in ["cancelled", "timeout", "process_wait", "process_start"] {
            assert_eq!(probe_finish_error(code), code);
        }
    }

    #[test]
    fn cancelled_and_expired_processes_are_rejected_before_launch() {
        fn control(cancelled: bool, deadline: Instant) -> Arc<Control> {
            Arc::new(Control { cancelled: AtomicBool::new(cancelled), paused: AtomicBool::new(false), deadline })
        }
        let cancelled = control(true, Instant::now() + Duration::from_secs(30));
        assert!(matches!(Process::spawn(Command::new("unused"), cancelled), Err("cancelled")));
        let expired = control(false, Instant::now());
        assert!(matches!(Process::spawn(Command::new("unused"), expired), Err("timeout")));
    }

    #[cfg(all(windows, not(shadowplayer_suspended_child)))]
    #[test]
    fn old_windows_compiler_rejects_video_start() {
        let control = Arc::new(Control { cancelled: AtomicBool::new(false), paused: AtomicBool::new(false),
            deadline: Instant::now() + Duration::from_secs(30) });
        assert!(matches!(Process::spawn(Command::new("unused"), control), Err("windows_rust_version")));
    }

    #[cfg(any(all(windows, shadowplayer_suspended_child), all(target_os = "linux", target_pointer_width = "64")))]
    #[test]
    fn synthetic_probe_memory_child() {
        if std::env::var_os("SHADOWPLAYER_TEST_PROBE_MEMORY_CHILD").is_none() { return; }
        #[cfg(windows)]
        {
            #[link(name = "kernel32")]
            unsafe extern "system" {
                fn GetCurrentProcess() -> *mut std::ffi::c_void;
                fn IsProcessInJob(process: *mut std::ffi::c_void, job: *mut std::ffi::c_void, result: *mut i32) -> i32;
            }
            let mut in_job = 0;
            assert_ne!(unsafe { IsProcessInJob(GetCurrentProcess(), std::ptr::null_mut(), &mut in_job) }, 0);
            assert_ne!(in_job, 0);
        }
        #[cfg(all(target_os = "linux", target_pointer_width = "64"))]
        {
            #[repr(C)]
            struct Limit { current: u64, maximum: u64 }
            unsafe extern "C" { fn getrlimit(resource: i32, limit: *mut Limit) -> i32; }
            let mut limit = Limit { current: 0, maximum: 0 };
            assert_eq!(unsafe { getrlimit(9, &mut limit) }, 0);
            assert_eq!((limit.current, limit.maximum), (512 * 1024 * 1024, 512 * 1024 * 1024));
        }
        // Only the synthetic test child waits on stdin. Production media handles are unchanged.
        let mut ack = [0u8; 1];
        std::io::Read::read_exact(&mut std::io::stdin().lock(), &mut ack).unwrap();
        assert_eq!(ack, [b'G']);
        println!("PROBE_MEMORY_CHILD_OK");
    }

    #[cfg(any(all(windows, shadowplayer_suspended_child), all(target_os = "linux", target_pointer_width = "64")))]
    fn synthetic_command() -> Command {
        let exe = std::env::current_exe().unwrap();
        let module = module_path!().split_once("::").unwrap().1;
        let name = format!("{module}::synthetic_probe_memory_child");
        let mut command = Command::new(exe);
        command.args(["--exact", &name, "--nocapture", "--test-threads=1"])
            .env("SHADOWPLAYER_TEST_PROBE_MEMORY_CHILD", "1")
            .stdin(Stdio::piped()).stderr(Stdio::null());
        command
    }

    #[cfg(any(all(windows, shadowplayer_suspended_child), all(target_os = "linux", target_pointer_width = "64")))]
    #[test]
    fn synthetic_child_runs_with_memory_guard() {
        let command = synthetic_command();
        let control = Arc::new(Control { cancelled: AtomicBool::new(false), paused: AtomicBool::new(false),
            deadline: Instant::now() + Duration::from_secs(30) });
        let (mut process, output, _) = Process::spawn(command, Arc::clone(&control)).unwrap();
        #[cfg(windows)]
        {
            use std::os::windows::io::AsRawHandle;
            #[repr(C)]
            struct Basic {
                process_time: i64, job_time: i64, flags: u32,
                min_working_set: usize, max_working_set: usize, active_processes: u32,
                affinity: usize, priority: u32, scheduling: u32,
            }
            #[repr(C)]
            struct Extended {
                basic: Basic, io: [u64; 6], process_memory: usize, job_memory: usize,
                peak_process_memory: usize, peak_job_memory: usize,
            }
            #[link(name = "kernel32")]
            unsafe extern "system" {
                fn IsProcessInJob(process: *mut std::ffi::c_void, job: *mut std::ffi::c_void, result: *mut i32) -> i32;
                fn QueryInformationJobObject(job: *mut std::ffi::c_void, class: i32,
                    info: *mut std::ffi::c_void, size: u32, returned: *mut u32) -> i32;
            }
            let slot = process.child.lock().unwrap();
            let mut in_job = 0;
            assert_ne!(unsafe { IsProcessInJob(slot.as_ref().unwrap().as_raw_handle(), process.memory.handle.as_raw_handle(), &mut in_job) }, 0);
            assert_ne!(in_job, 0);
            let mut info: Extended = unsafe { std::mem::zeroed() };
            assert_ne!(unsafe { QueryInformationJobObject(process.memory.handle.as_raw_handle(), 9,
                &mut info as *mut _ as *mut std::ffi::c_void, std::mem::size_of::<Extended>() as u32,
                std::ptr::null_mut()) }, 0);
            assert_eq!(info.basic.flags & (0x100 | 0x8 | 0x2000), 0x100 | 0x8 | 0x2000);
            assert_eq!(info.process_memory, 512 * 1024 * 1024);
            assert_eq!(info.basic.active_processes, 1);
        }
        // Release the child only after the parent has checked its exact job.
        let mut input = process.child.lock().unwrap().as_mut().unwrap().stdin.take().unwrap();
        std::io::Write::write_all(&mut input, b"G").unwrap();
        drop(input);
        let mut bytes = Vec::new();
        output.take(8193).read_to_end(&mut bytes).unwrap();
        process.finish(&control).unwrap();
        assert!(bytes.len() <= 8192 && String::from_utf8_lossy(&bytes).contains("PROBE_MEMORY_CHILD_OK"));
    }

    #[cfg(any(all(windows, shadowplayer_suspended_child), all(target_os = "linux", target_pointer_width = "64")))]
    #[test]
    fn synthetic_child_is_reaped_on_deadline_or_cancel() {
        for cancel in [false, true] {
            let control = Arc::new(Control { cancelled: AtomicBool::new(false), paused: AtomicBool::new(false),
                deadline: Instant::now() + Duration::from_secs(if cancel { 30 } else { 5 }) });
            let (mut process, _output, _) = Process::spawn(synthetic_command(), Arc::clone(&control)).unwrap();
            assert!(process.child.lock().unwrap().as_mut().unwrap().try_wait().unwrap().is_none());
            // Keep the test-only pipe open without sending the release byte.
            if cancel { control.cancelled.store(true, Ordering::Release); }
            assert_eq!(process.finish(&control), Err(if cancel { "cancelled" } else { "timeout" }));
            let until = Instant::now() + Duration::from_secs(5);
            let status = loop {
                if let Some(status) = process.child.lock().unwrap().as_mut().unwrap().try_wait().unwrap() {
                    break status;
                }
                assert!(Instant::now() < until, "synthetic child did not exit");
                thread::sleep(Duration::from_millis(10));
            };
            assert!(!status.success());
        }
    }

    #[test]
    fn scoped_analysis_requires_nonzero_epochs_and_never_previews() {
        let mut request = DecodeRequest {
            file: PathBuf::from("synthetic.mp4"), expected_sha256: [0; 32],
            start_ms: 0, end_ms: 1000, rect: Rect { x: 0, y: 0, w: 160, h: 160 },
            masks: vec![], previews: false, timeout: Duration::from_secs(30),
        };
        let scope = RegionScope { session: 1, authorization: 2 };
        assert_eq!(analysis_scope(&request, scope), Ok(scope));
        assert_eq!(analysis_scope(&request, RegionScope { session: 0, ..scope }), Err("invalid_request"));
        assert_eq!(analysis_scope(&request, RegionScope { authorization: 0, ..scope }), Err("invalid_request"));
        // OpenAI-Codex_TraceOriginAZ: Reject invalid origins before decoding.
        for anchor in 0..=8 { assert_eq!(analysis_origin(&request, scope, anchor), Ok((scope, anchor))); }
        for anchor in [9, u8::MAX] { assert_eq!(analysis_origin(&request, scope, anchor), Err("invalid_request")); }
        fn local(dx: i32) -> Vec<u8> {
            fn shade(x: i32, y: i32, salt: u32) -> u8 {
                let mut n = (x as u32).wrapping_add((y as u32).wrapping_mul(16))
                    .wrapping_add(salt).wrapping_mul(0x9e37_79b9);
                n ^= n >> 16;
                n = n.wrapping_mul(0x85eb_ca6b);
                n ^= n >> 13;
                (30 + n % 190) as u8
            }
            let mut rgb = Vec::with_capacity(160 * 160 * 3);
            for py in 0..160 {
                for px in 0..160 {
                    let (x, y) = (px / 10, py / 10);
                    let v = if (6 + dx..10 + dx).contains(&x) && (6..10).contains(&y) {
                        shade(x - dx, y, 337)
                    } else { shade(x, y, 17) };
                    rgb.extend_from_slice(&[v, v, v]);
                }
            }
            rgb
        }
        let mut scoped = FeatureExtractor::default();
        let mut legacy = FeatureExtractor::default();
        for (at, dx) in [(10, 0), (110, 1)] {
            let a = extract_frame(&mut scoped, &request, Some((scope, 4)), at, local(dx), (160, 160)).unwrap();
            let b = extract_frame(&mut legacy, &request, None, at, local(dx), (160, 160)).unwrap();
            assert_eq!(a.feature, b.feature);
            assert!(a.preview.is_none() && b.preview.is_none() && b.region_cue.is_none());
            if at == 10 { assert!(a.region_cue.is_none()); }
            else {
                let cue = a.region_cue.unwrap();
                assert_eq!((cue.dx_px, cue.dy_px, cue.elapsed_ms), (10, 0, 100));
            }
        }
        request.previews = true;
        assert_eq!(analysis_scope(&request, scope), Err("invalid_request"));
        assert!(extract_frame(&mut scoped, &request, Some((scope, 4)), 120, local(0), (160, 160)).is_err());
        let mut preview = FeatureExtractor::default();
        let frame = extract_frame(&mut preview, &request, None, 10, local(0), (160, 160)).unwrap();
        assert!(frame.preview.is_some() && frame.region_cue.is_none());
    }

    #[test]
    fn preview_history_stays_inside_the_authorized_scope() {
        let mut request = DecodeRequest {
            file: PathBuf::from("clip.mp4"), expected_sha256: [0; 32],
            start_ms: 2500, end_ms: 3000, rect: Rect { x: 0, y: 0, w: 8, h: 8 },
            masks: vec![], previews: true, timeout: Duration::from_secs(30),
        };
        assert_eq!(preview_decode_start(&request, 0), Ok(1500));
        assert_eq!(preview_decode_start(&request, 2200), Ok(2200));
        assert_eq!(preview_decode_start(&request, 2500), Ok(2500));
        assert_eq!(preview_decode_start(&request, 2501), Err("invalid_request"));
        request.start_ms = 300;
        assert_eq!(preview_decode_start(&request, 0), Ok(0));
        request.previews = false;
        assert_eq!(preview_decode_start(&request, 0), Err("invalid_request"));
    }

    #[test]
    fn metadata_probe_rejects_ambiguous_or_oversized_streams() {
        let valid = br#"{"streams":[{"index":0,"codec_type":"video","width":64,"height":48,"disposition":{"attached_pic":0}}]}"#;
        assert_eq!(parse_probe(valid), Ok((0, 64, 48)));
        let attached = br#"{"streams":[{"index":0,"codec_type":"video","width":64,"height":48,"disposition":{"attached_pic":1}}]}"#;
        let oversized = br#"{"streams":[{"index":0,"codec_type":"video","width":8192,"height":8192,"disposition":{"attached_pic":0}}]}"#;
        let duplicate = br#"{"streams":[{"index":0,"codec_type":"video","width":64,"height":48,"disposition":{"attached_pic":0}},{"index":1,"codec_type":"video","width":64,"height":48,"disposition":{"attached_pic":0}}]}"#;
        assert_eq!(parse_probe(attached), Err("unsupported_media"));
        assert_eq!(parse_probe(oversized), Err("image_limit"));
        assert_eq!(parse_probe(duplicate), Err("unsupported_media"));
        assert!(parse_probe(b"not json").is_err());
    }

    #[test]
    fn metadata_probe_control_rejects_cancel_and_expiry() {
        let control = Control { cancelled: AtomicBool::new(true), paused: AtomicBool::new(false),
            deadline: Instant::now() + Duration::from_secs(1) };
        assert_eq!(control.check(), Err("cancelled"));
        let expired = Control { cancelled: AtomicBool::new(false), paused: AtomicBool::new(false),
            deadline: Instant::now() };
        assert_eq!(expired.check(), Err("timeout"));
    }


    fn synthetic_mp4v(width: u16, height: u16, reference: u16, description: u32,
        offset: u32, duplicate_video: bool, external: bool, sizes: Option<[u32; 2]>) -> Vec<u8>
    {
        let mut visual = vec![0u8; 78];
        visual[6..8].copy_from_slice(&reference.to_be_bytes());
        visual[24..26].copy_from_slice(&width.to_be_bytes());
        visual[26..28].copy_from_slice(&height.to_be_bytes());
        visual.extend(mov_atom(b"esds", &[]));
        let mut stsd = vec![0, 0, 0, 0, 0, 0, 0, 1];
        stsd.extend(mov_atom(b"mp4v", &visual));
        let mut stsc = vec![0, 0, 0, 0, 0, 0, 0, 1];
        for value in [1u32, 2, description] { stsc.extend(value.to_be_bytes()); }
        let mut stco = vec![0, 0, 0, 0, 0, 0, 0, 1];
        stco.extend(offset.to_be_bytes());
        let mut stsz = vec![0, 0, 0, 0];
        let fixed = if sizes.is_some() { 0u32 } else { 1u32 };
        stsz.extend(fixed.to_be_bytes());
        stsz.extend(2u32.to_be_bytes());
        if let Some(sizes) = sizes {
            for size in sizes { stsz.extend(size.to_be_bytes()); }
        }
        let mut stbl = mov_atom(b"stsd", &stsd);
        stbl.extend(mov_atom(b"stsc", &stsc));
        stbl.extend(mov_atom(b"stco", &stco));
        stbl.extend(mov_atom(b"stsz", &stsz));
        let mut dref = vec![0, 0, 0, 0, 0, 0, 0, 1];
        dref.extend(mov_atom(b"url ", &[0, 0, 0, if external { 0 } else { 1 }]));
        let dinf = mov_atom(b"dinf", &mov_atom(b"dref", &dref));
        let mut minf = dinf;
        minf.extend(mov_atom(b"stbl", &stbl));
        let mut hdlr = vec![0; 12];
        hdlr[8..12].copy_from_slice(b"vide");
        let mut mdia = mov_atom(b"hdlr", &hdlr);
        mdia.extend(mov_atom(b"minf", &minf));
        let track = mov_atom(b"trak", &mov_atom(b"mdia", &mdia));
        let mut movie = track.clone();
        if duplicate_video { movie.extend(track); }
        let mut file = mov_atom(b"mdat", &[0, 0]);
        file.extend(mov_atom(b"moov", &movie));
        file
    }

    #[test]
    fn fallback_records_only_add_checks_for_the_verified_digest() {
        let digest = [0xa7; 32];
        let other = [0xa8; 32];
        let declared = VideoDimensions { width: 64, height: 48 };
        assert_eq!(recorded_fallback(digest), Ok(None));
        assert_eq!(record_fallback(digest, declared), Ok(()));
        assert_eq!(record_fallback(digest, declared), Ok(()));
        assert_eq!(recorded_fallback(digest), Ok(Some(declared)));
        assert_eq!(recorded_fallback(other), Ok(None));
        assert_eq!(record_fallback(digest, VideoDimensions { width: 64, height: 49 }), Err("image_limit"));
        assert_eq!(recorded_fallback(digest), Ok(Some(declared)));
    }
    #[test]
    fn zero_mp4v_uses_only_verified_local_sample_dimensions() {
        use std::io::Cursor;
        let control = Control { cancelled: AtomicBool::new(false), paused: AtomicBool::new(false),
            deadline: Instant::now() + Duration::from_secs(30) };
        let zero = br#"{"streams":[{"index":0,"codec_type":"video","codec_name":"mpeg4","codec_tag_string":"mp4v","width":0,"height":0,"disposition":{"attached_pic":0}}]}"#;
        let valid = synthetic_mp4v(64, 48, 1, 1, 8, false, false, None);
        assert_eq!(zero_mp4v_index(zero), Some(0));
        let declared = VideoDimensions { width: 64, height: 48 };
        assert_eq!(header_dimensions(zero, "mov", &mut Cursor::new(&valid), valid.len() as u64, &control),
            Ok((declared, true)));
        assert!(header_dimensions(zero, "avi", &mut Cursor::new(&valid), valid.len() as u64, &control).is_err());
        let positive = std::str::from_utf8(zero).unwrap()
            .replace("\"width\":0", "\"width\":64").replace("\"height\":0", "\"height\":48");
        // A positive probe must not require the strict non-fragmented parser.
        let mut fragmented = valid.clone();
        fragmented.extend(mov_atom(b"moof", &[]));
        assert!(mov_mp4v_dimensions(&mut Cursor::new(&fragmented), fragmented.len() as u64, &control).is_err());
        assert_eq!(header_dimensions(positive.as_bytes(), "mov", &mut Cursor::new(&fragmented),
            fragmented.len() as u64, &control), Ok((declared, false)));
        let result = (0, 64, 48);
        assert_eq!(verify_full_dimensions(positive.as_bytes(), "mov", result, None), Ok(()));
        assert_eq!(verify_full_dimensions(positive.as_bytes(), "mov", result, Some(declared)), Ok(()));
        assert_eq!(verify_full_dimensions(positive.as_bytes(), "mov", (0, 64, 49), Some(declared)),
            Err("image_limit"));
        let other = positive.replace("mp4v", "avc1");
        assert_eq!(verify_full_dimensions(other.as_bytes(), "mov", result, None), Ok(()));
        assert_eq!(verify_full_dimensions(other.as_bytes(), "mov", result, Some(declared)), Err("probe_failed"));
        for (width, height, reference, description, offset, duplicate, external) in [
            (0, 48, 1, 1, 8, false, false), (8193, 48, 1, 1, 8, false, false),
            (8192, 8192, 1, 1, 8, false, false), (64, 48, 2, 1, 8, false, false),
            (64, 48, 1, 2, 8, false, false), (64, 48, 1, 1, 7, false, false),
            (64, 48, 1, 1, 10, false, false), (64, 48, 1, 1, 8, true, false),
            (64, 48, 1, 1, 8, false, true),
        ] {
            let data = synthetic_mp4v(width, height, reference, description, offset, duplicate, external, None);
            assert!(mov_mp4v_dimensions(&mut Cursor::new(&data), data.len() as u64, &control).is_err());
        }
        for sizes in [[1, 1], [0, 1], [1, 2]] {
            let data = synthetic_mp4v(64, 48, 1, 1, 8, false, false, Some(sizes));
            let result = mov_mp4v_dimensions(&mut Cursor::new(&data), data.len() as u64, &control);
            assert_eq!(result.is_ok(), sizes == [1, 1]);
        }
        let beyond = synthetic_mp4v(64, 48, 1, 1, 9, false, false, None);
        assert!(mov_mp4v_dimensions(&mut Cursor::new(&beyond), beyond.len() as u64, &control).is_err());
        for end in 0..valid.len() {
            assert!(mov_mp4v_dimensions(&mut Cursor::new(&valid[..end]), end as u64, &control).is_err());
        }
        let cancelled = Control { cancelled: AtomicBool::new(true), paused: AtomicBool::new(false),
            deadline: Instant::now() + Duration::from_secs(30) };
        assert_eq!(mov_mp4v_dimensions(&mut Cursor::new(&valid), valid.len() as u64, &cancelled), Err("cancelled"));
    }

    #[test]
    fn mp4v_fallback_rejects_incomplete_or_ambiguous_probe_reports() {
        let zero = r#"{"streams":[{"index":0,"codec_type":"video","codec_name":"mpeg4","codec_tag_string":"mp4v","width":0,"height":0,"disposition":{"attached_pic":0}}]}"#;
        for bad in [
            zero.replace("\"height\":0", "\"height\":1"),
            zero.replace("\"height\":0,", ""),
            zero.replace("\"width\":0", "\"width\":\"0\""),
            zero.replace("\"width\":0", "\"width\":1,\"width\":0"),
            zero.replace("\"streams\":[", "\"unknown\":true,\"streams\":["),
            zero.replace("\"attached_pic\":0", "\"attached_pic\":0,\"extra\":0"),
            zero.replace("\"streams\":[", "\"format\":{\"format_name\":\"avi\"},\"streams\":["),
            zero.replace("\"codec_name\":\"mpeg4\"", "\"codec_name\":\"h264\""),
            zero.replace("\"codec_tag_string\":\"mp4v\"", "\"codec_tag_string\":\"avc1\""),
            zero.replace("\"attached_pic\":0", "\"attached_pic\":1"),
            zero.replace("\"index\":0", "\"index\":-1"),
            zero.replace("\"streams\":[", "\"chapters\":[{}],\"streams\":["),
            zero.replace("}]}", "},{\"index\":1,\"codec_type\":\"video\",\"width\":0,\"height\":0,\"disposition\":{\"attached_pic\":0}}]}"),
        ] {
            assert_eq!(zero_mp4v_index(bad.as_bytes()), None);
        }
        assert_eq!(is_mp4v_probe(zero.as_bytes(), 0), Ok(true));
        assert_eq!(is_mp4v_probe(zero.replace("mp4v", "avc1").as_bytes(), 0), Ok(false));
        assert_eq!(is_mp4v_probe(zero.replace("mpeg4", "h264").as_bytes(), 0), Err("probe_failed"));
    }
    fn mov_atom(kind: &[u8; 4], payload: &[u8]) -> Vec<u8> {
        let mut result = Vec::new();
        result.extend_from_slice(&((payload.len() + 8) as u32).to_be_bytes());
        result.extend_from_slice(kind);
        result.extend_from_slice(payload);
        result
    }

    #[test]
    fn rejects_external_container_references_before_tools() {
        use std::io::Cursor;
        fn movie(flags: u8) -> Vec<u8> {
            let entry = mov_atom(b"url ", &[0, 0, 0, flags]);
            let mut dref = vec![0, 0, 0, 0, 0, 0, 0, 1];
            dref.extend(entry);
            let mut nested = mov_atom(b"dref", &dref);
            for kind in [b"dinf", b"minf", b"mdia", b"trak", b"moov"] {
                nested = mov_atom(kind, &nested);
            }
            nested
        }
        let local = movie(1);
        assert!(inspect_container(&mut Cursor::new(&local), "mov", local.len() as u64).is_ok());
        let external = movie(0);
        assert!(inspect_container(&mut Cursor::new(&external), "mov", external.len() as u64).is_err());
        let linked = [0x1a,0x45,0xdf,0xa3,0x80, 0x18,0x53,0x80,0x67,0x89,
            0x15,0x49,0xa9,0x66,0x84, 0x3c,0xb9,0x23,0x80];
        assert!(inspect_container(&mut Cursor::new(linked), "matroska", linked.len() as u64).is_err());
    }

    #[test]
    fn selected_time_precedes_rgb_and_keeps_source_timestamps() {
        let rect = Rect { x: 12, y: 24, w: 800, h: 600 };
        let filter = time_filter(12_345, 42_500, rect, (1, 1000), 700).unwrap();
        assert!(filter.starts_with("trim=start_pts=13045:end_pts=43200,format=rgb24,crop=800:600:12:24:exact=1,showinfo=checksum=0,setpts="));
        assert!(filter.ends_with("setpts='PTS-(700)'"));
        assert_eq!(stamp_ms(Stamp { index: 0, pts: 12_345, duration: 42, numerator: 1, denominator: 1000 }), Ok(12_345));
        assert_eq!(stamp_ms(Stamp { index: 1, pts: 12_387, duration: 42, numerator: 1, denominator: 1000 }), Ok(12_387));
        assert!(frame_limit(1920, 1080).unwrap() >= 120 * 60);
        assert!(frame_limit(3840, 2160).unwrap() >= 30 * 60);
        assert!(frame_limit(8192, 8192).is_err());
    }

    #[test]
    fn source_origin_preserves_variable_frame_durations() {
        let rect = Rect { x: 0, y: 0, w: 8, h: 8 };
        for origin in [-900, 0, 12_000] {
            let mut base = None;
            let line = format!("[Parsed_showinfo_0 @ x] n: 0 pts: {origin} duration: 37");
            // A negative source timestamp is valid only after measured-origin normalization.
            let first = parse_raw_stamp("[Parsed_showinfo_0 @ x] config in time_base: 1/1000, frame_rate: 0/1", &mut base);
            assert!(matches!(first, Ok(None)));
            let raw = parse_raw_stamp(&line, &mut base).unwrap().unwrap();
            let first = normalize_stamp(raw, origin).unwrap();
            assert_eq!(first.pts, 0);
            assert_eq!(first.duration, 37);
            let next = normalize_stamp(Stamp { index: 1, pts: origin + 37, duration: 63,
                numerator: 1, denominator: 1000 }, origin).unwrap();
            assert_eq!(stamp_ms(next), Ok(37));
            assert_eq!(stamp_covers_end(next, 100), Ok(true));
            assert_eq!(stamp_covers_end(next, 101), Ok(false));
            assert!(time_filter(37, 100, rect, (1, 1000), origin).is_ok());
        }
        assert!(time_filter(0, 100, rect, (1, 1000), MAX_EXACT_PTS).is_err());
        assert!(time_filter(0, 100, rect, (1, 1000), i64::MIN).is_err());
        assert!(show_signed("-0").is_err());
        assert!(show_signed("+1").is_err());
        assert!(show_signed("9007199254740992").is_err());
    }

    #[test]
    fn coarse_clock_uses_only_the_absolute_trim_boundary() {
        let rect = Rect { x: 0, y: 0, w: 8, h: 8 };
        for (start, end, first, last) in [(113, 587, 1, 2), (0, 501, 0, 2), (0, 500, 0, 1)] {
            let filter = time_filter(start, end, rect, (1, 2), 120).unwrap();
            assert!(filter.starts_with(&format!("trim=start_pts={}:end_pts={},", 120 + first, 120 + last)));
            let mut command = Command::new("unused");
            decode_output_options(&mut command, &filter, 6).unwrap();
            let args = command.get_args().map(|arg| arg.to_str().unwrap()).collect::<Vec<_>>();
            assert_eq!(args, ["-vf", filter.as_str(), "-fps_mode", "passthrough", "-threads", "1",
                "-frames:v", "7", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]);
            assert!(!args.contains(&"-t"));
        }
        assert_eq!(time_filter(113, 390, rect, (1, 2), 120), Err("empty_clip"));
        let first = Stamp { index: 0, pts: 0, duration: 1, numerator: 1, denominator: 2 };
        assert_eq!(stamp_covers_end(first, 500), Ok(true));
        assert_eq!(stamp_covers_end(first, 501), Ok(false));
        let second = Stamp { pts: 1, ..first };
        assert_eq!(stamp_covers_end(second, 587), Ok(true));
        assert_eq!(stamp_covers_end(second, 1001), Ok(false));
        assert_eq!(decode_output_options(&mut Command::new("unused"), "", u64::MAX), Err("decode_limit"));
    }

    #[test]
    fn trim_ticks_respect_half_open_video_time() {
        assert_eq!(trim_ticks(0, 1000, (1, 2)), Ok((0, 2)));
        assert_eq!(trim_ticks(113, 587, (1, 2)), Ok((1, 2)));
        assert_eq!(trim_ticks(113, 390, (1, 2)), Ok((1, 1)));
        assert_eq!(trim_ticks(500, 1000, (1, 2)), Ok((1, 2)));
        assert_eq!(trim_ticks(33, 67, (1001, 30000)), Ok((1, 3)));
        assert_eq!(trim_ticks(1001, 1035, (1001, 30000)), Ok((30, 32)));
        assert!(trim_ticks(0, 1, (0, 2)).is_err());
        assert!(trim_ticks(0, 1, (1, 0)).is_err());
        assert!(trim_ticks(1, 1, (1, 2)).is_err());
        assert!(trim_ticks(0, MAX_TIMELINE_MS + 1, (1, 2)).is_err());
        assert!(same_timebase((1, 2), (2, 4)));
        assert!(!same_timebase((1, 2), (1, 1000)));
        assert!(!same_timebase((0, 2), (0, 2)));
        // Normalized timestamps retain the original spacing after a nonzero origin.
        let origin = 120;
        let pts = [120, 121, 124].map(|p| p - origin);
        assert_eq!(pts, [0, 1, 4]);
        assert_eq!(pts.into_iter().filter(|&p| p >= 1 && p < 4).collect::<Vec<_>>(), [1]);
    }

    #[test]
    fn probe_clock_and_intermediate_durations_are_conservative() {
        let probe = br#"{"streams":[{"index":2,"codec_type":"audio","time_base":"1/1"},
            {"index":3,"codec_type":"video","time_base":"1/2"}]}"#;
        assert_eq!(probe_timebase(probe, 3), Ok((1, 2)));
        assert!(probe_timebase(probe, 2).is_err());
        for bad in [
            br#"{"streams":[{"index":3,"codec_type":"video","time_base":"1/0"}]}"#.as_slice(),
            br#"{"streams":[{"index":3,"codec_type":"video","time_base":"-1/2"}]}"#.as_slice(),
            br#"{"streams":[{"index":3,"codec_type":"video","time_base":"1/2","time_base":"1/3"}]}"#.as_slice(),
            br#"{"streams":[{"index":3,"codec_type":"video"}]}"#.as_slice(),
        ] { assert!(probe_timebase(bad, 3).is_err()); }
        let mut base = Some((1, 1000));
        let first = parse_stamp("[Parsed_showinfo_3 @ x] n:0 pts:100 duration:0", &mut base).unwrap().unwrap();
        let next = parse_stamp("[Parsed_showinfo_3 @ x] n:1 pts:137 duration:63", &mut base).unwrap().unwrap();
        assert!(first.pts < next.pts);
        assert!(stamp_covers_end(first, 137).is_err());
        assert_eq!(stamp_covers_end(next, 200), Ok(true));
        assert_eq!(stamp_covers_end(next, 201), Ok(false));
    }

    #[test]
    fn showinfo_fields_and_video_end_are_exact() {
        let mut base = None;
        assert!(parse_stamp("[Parsed_showinfo_3 @ x] config in time_base: 1/1000, frame_rate: 25/1",
            &mut base).unwrap().is_none());
        for (line, index, pts) in [
            ("n: 999 pts: 1234567 pts_time:1234.567 duration: 33 duration_time:0.033", 999, 1_234_567),
            ("n:1000 pts:1234567 pts_time:1234.567 duration:33 duration_time:0.033", 1000, 1_234_567),
            ("n:   0 pts:      0 pts_time:0 duration:      1 duration_time:0.001", 0, 0),
        ] {
            let line = format!("[Parsed_showinfo_3 @ x] {line}");
            let stamp = parse_stamp(&line, &mut base).unwrap().unwrap();
            assert_eq!((stamp.index, stamp.pts), (index, pts));
        }
        for fields in [
            "n:0 pts:0", "n:0 pts:0 duration:-1",
            "n:0 pts:-1 duration:1", "n:-1 pts:0 duration:1",
            "n:0 pts:0 duration_time:1", "n:0 pts:0 pts:1 duration:1",
            "n:0 n:1 pts:0 duration:1", "n:0 pts:0 duration:1 duration:2",
            "n:0 pts:0 duration:9223372036854775808", "n:0 pts:+1 duration:1",
            "n:0 pts:0 duration:N/A",
        ] {
            let line = format!("[Parsed_showinfo_3 @ x] {fields}");
            assert!(parse_stamp(&line, &mut base).is_err(), "{fields}");
        }
        let zero = parse_stamp("[Parsed_showinfo_3 @ x] n:0 pts:0 duration:0", &mut base).unwrap().unwrap();
        assert!(stamp_covers_end(zero, 1).is_err());
        let stamp = Stamp { index: 0, pts: 29, duration: 1, numerator: 1001, denominator: 30000 };
        assert_eq!(stamp_covers_end(stamp, 1000), Ok(true));
        assert_eq!(stamp_covers_end(stamp, 1001), Ok(true));
        assert_eq!(stamp_covers_end(stamp, 1002), Ok(false));
        let short = Stamp { pts: 500, duration: 500, numerator: 1, denominator: 1000, ..stamp };
        assert_eq!(stamp_covers_end(short, 1000), Ok(true));
        assert_eq!(stamp_covers_end(short, 1001), Ok(false));
        assert!(stamp_covers_end(Stamp { pts: i64::MAX, duration: 1, ..stamp }, 1).is_err());
        assert!(stamp_covers_end(Stamp { duration: 0, ..stamp }, 1).is_err());
        assert!(stamp_covers_end(Stamp { denominator: 0, ..stamp }, 1).is_err());
        assert!(stamp_covers_end(Stamp { numerator: u32::MAX, ..stamp }, 1).is_err());
    }

    #[test]
    fn formats_and_timestamps_are_explicit() {
        assert_eq!(demuxer(Path::new("clip.MP4")), Ok("mov"));
        assert_eq!(demuxer(Path::new("clip.webm")), Ok("matroska"));
        assert_eq!(demuxer(Path::new("list.m3u8")), Err("unsupported_media"));
        let mut base = None;
        assert!(parse_stamp("[Parsed_showinfo_3 @ x] config in time_base: 1/1000, frame_rate: 25/1", &mut base).unwrap().is_none());
        let first = parse_stamp("[Parsed_showinfo_3 @ x] n: 0 pts: 0 pts_time:0 duration: 73 duration_time:0.073", &mut base).unwrap().unwrap();
        let next = parse_stamp("[Parsed_showinfo_3 @ x] n: 1 pts: 73 pts_time:0.073 duration: 27 duration_time:0.027", &mut base).unwrap().unwrap();
        assert_eq!(stamp_ms(first), Ok(0));
        assert_eq!(stamp_ms(next), Ok(73));
        assert!(stamp_ms(Stamp { pts: -1, ..next }).is_err());
        assert!(parse_stamp("[Parsed_showinfo_3 @ x] n: 2 pts: NOPTS duration: 1", &mut base).is_err());
    }

    #[test]
    fn tool_digest_is_sha256_and_paths_are_not_patterns() {
        let digest = digest_stream(&b"abc"[..], 3, None).unwrap();
        assert_eq!(digest, [0xba,0x78,0x16,0xbf,0x8f,0x01,0xcf,0xea,0x41,0x41,0x40,0xde,0x5d,0xae,0x22,0x23,
            0xb0,0x03,0x61,0xa3,0x96,0x17,0x7a,0x9c,0xb4,0x10,0xff,0x61,0xf2,0x00,0x15,0xad]);
        assert!(!local_absolute(Path::new("relative.mp4")));
        assert!(!local_absolute(Path::new("//server/share/clip.mp4")));
        #[cfg(windows)]
        assert!(!local_absolute(Path::new("C:\\clips\\*.mp4")));
        #[cfg(target_os = "linux")]
        assert!(!local_absolute(Path::new("/clips/*.mp4")));
    }
}
// OpenAI-Codex_AviClockAS
