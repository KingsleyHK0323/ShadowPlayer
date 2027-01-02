//! Hosted-only acceptance for the production video decoder.
//! OpenAI-Codex_video_decoder_acceptance
//! OpenAI-Codex_DecoderReasonAE
//! OpenAI-Codex_SizeProbeU
//! OpenAI-Codex_SourceCode03
//! OpenAI-Codex_main_rules
//! OpenAI-Codex_CenterDecodeAN
//! OpenAI-Codex_ClipBoundAL
//! OpenAI-Codex_ClipBoundAL_Timebase
//! OpenAI-Codex_TimingProbeAP
//! OpenAI-Codex_TraceOriginAZ
//!
//! Build and run with the pinned tools and fixtures produced by build_video_tools.py.
//! Frames are provisional until Finished. No source pixels or paths are logged.

#[cfg(windows)]
#[path = "../src/windows_file_info.rs"]
mod windows_file_info;
#[path = "../src/video_features.rs"]
mod video_features;
#[path = "../src/video_decoder.rs"]
mod video_decoder;

use std::env;
use std::fs::File;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::thread;
use std::time::{Duration, Instant};
use video_decoder::{fingerprint_source, DecodeRequest, DecoderEvent, VerifiedTools, VideoDecoder, VideoDimensions, VideoProbe};
use video_features::{FeatureExtractor, FeatureFrame, FrameFeature, Rect, PREVIEW_EDGE};

type QaResult<T> = Result<T, &'static str>;
const TIMEOUT: Duration = Duration::from_secs(30);
const CROP: Rect = Rect { x: 8, y: 8, w: 48, h: 32 };
const MASK: Rect = Rect { x: 8, y: 8, w: 12, h: 32 };

#[derive(Clone, Copy)]
struct Hashes {
    ffmpeg: [u8; 32],
    ffprobe: [u8; 32],
}

fn parse_hash(text: &str) -> QaResult<[u8; 32]> {
    if text.len() != 64 || !text.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)) {
        return Err("environment");
    }
    let mut hash = [0; 32];
    for (i, pair) in text.as_bytes().chunks_exact(2).enumerate() {
        let pair = std::str::from_utf8(pair).map_err(|_| "environment")?;
        hash[i] = u8::from_str_radix(pair, 16).map_err(|_| "environment")?;
    }
    Ok(hash)
}

fn hosted_inputs() -> QaResult<(PathBuf, PathBuf, Hashes)> {
    if !cfg!(all(target_arch = "x86_64", any(windows, target_os = "linux")))
        || env::var("GITHUB_ACTIONS").as_deref() != Ok("true")
        || env::var("RUNNER_ENVIRONMENT").as_deref() != Ok("github-hosted")
        || env::var("GITHUB_REPOSITORY").as_deref() != Ok("KingsleyHK0323/ShadowPlayer")
    {
        return Err("environment");
    }
    let temp = PathBuf::from(env::var_os("RUNNER_TEMP").ok_or("environment")?);
    let tools = PathBuf::from(env::var_os("SHADOWPLAYER_VIDEO_TOOLS").ok_or("environment")?);
    if !temp.is_absolute() || tools != temp.join("shadowplayer-video-tools") {
        return Err("environment");
    }
    // Bind the binary built by Cargo to the same tool hashes at execution.
    let ffmpeg = env::var("SHADOWPLAYER_FFMPEG_SHA256").map_err(|_| "environment")?;
    let ffprobe = env::var("SHADOWPLAYER_FFPROBE_SHA256").map_err(|_| "environment")?;
    if option_env!("SHADOWPLAYER_FFMPEG_SHA256") != Some(ffmpeg.as_str())
        || option_env!("SHADOWPLAYER_FFPROBE_SHA256") != Some(ffprobe.as_str())
    {
        return Err("environment");
    }
    Ok((temp.join("shadowplayer-video-build"), tools, Hashes {
        ffmpeg: parse_hash(&ffmpeg)?,
        ffprobe: parse_hash(&ffprobe)?,
    }))
}

fn tools(root: &Path, hashes: Hashes) -> VerifiedTools {
    VerifiedTools {
        install_root: root.to_path_buf(),
        ffmpeg_sha256: hashes.ffmpeg,
        ffprobe_sha256: hashes.ffprobe,
    }
}

fn request(file: &Path, hash: [u8; 32], start: u64, end: u64, previews: bool,
    masks: Vec<Rect>) -> DecodeRequest
{
    DecodeRequest {
        file: file.to_path_buf(), expected_sha256: hash, start_ms: start, end_ms: end,
        rect: CROP, masks, previews, timeout: TIMEOUT,
    }
}

enum Outcome {
    Complete(Vec<FeatureFrame>),
    Failed(&'static str, usize),
}

// Nothing is committed on failure. A small bound also catches unexpected frames.
fn collect(mut decoder: VideoDecoder, cancel: bool) -> QaResult<Outcome> {
    let started = Instant::now();
    let mut provisional = Vec::new();
    if cancel { decoder.cancel(); }
    loop {
        if started.elapsed() > Duration::from_secs(35) {
            decoder.cancel();
            return Err("lifetime");
        }
        match decoder.poll() {
            Some(DecoderEvent::Frame(frame)) => {
                if provisional.len() >= 4 {
                    decoder.cancel();
                    return Err("frame_limit");
                }
                provisional.push(frame);
            }
            Some(DecoderEvent::Finished) => {
                if decoder.poll().is_some() { return Err("terminal"); }
                drop(decoder);
                if started.elapsed() > Duration::from_secs(40) { return Err("lifetime"); }
                return Ok(Outcome::Complete(provisional));
            }
            Some(DecoderEvent::Failed(code)) => {
                let count = provisional.len();
                provisional.clear();
                if decoder.poll().is_some() { return Err("terminal"); }
                drop(decoder);
                if started.elapsed() > Duration::from_secs(40) { return Err("lifetime"); }
                return Ok(Outcome::Failed(code, count));
            }
            None => thread::sleep(Duration::from_millis(5)),
        }
    }
}

fn run(root: &Path, hashes: Hashes, request: DecodeRequest, cancel: bool) -> QaResult<Outcome> {
    let decoder = VideoDecoder::start(tools(root, hashes), request).map_err(|_| "start")?;
    collect(decoder, cancel)
}

fn collect_probe(mut probe: VideoProbe, cancel: bool) -> QaResult<VideoDimensions> {
    let started = Instant::now();
    if cancel { probe.cancel(); }
    loop {
        if started.elapsed() > Duration::from_secs(35) {
            probe.cancel();
            return Err("probe_lifetime");
        }
        if let Some(result) = probe.poll() {
            if probe.poll().is_some() || started.elapsed() > Duration::from_secs(40) {
                return Err("probe_lifetime");
            }
            return result;
        }
        thread::sleep(Duration::from_millis(5));
    }
}

fn run_probe(file: &Path, root: &Path, hashes: Hashes, expected: [u8; 32],
    cancel: bool) -> QaResult<VideoDimensions>
{
    let probe = VideoProbe::start(tools(root, hashes), file.to_path_buf(), expected, TIMEOUT)?;
    collect_probe(probe, cancel)
}

fn check_probe(file: &Path, root: &Path, hashes: Hashes, expected: [u8; 32]) -> QaResult<()> {
    let dimensions = run_probe(file, root, hashes, expected, false)?;
    if dimensions != (VideoDimensions { width: 64, height: 48 }) { return Err("probe_dimensions"); }
    let mut wrong = expected;
    wrong[0] ^= 1;
    if !matches!(run_probe(file, root, hashes, wrong, false), Err("source_changed")) {
        return Err("probe_source");
    }
    let mut wrong_tool = hashes;
    wrong_tool.ffprobe[0] ^= 1;
    if !matches!(run_probe(file, root, wrong_tool, expected, false), Err("tool_hash")) {
        return Err("probe_tool");
    }
    if !matches!(run_probe(file, root, hashes, expected, true), Err("cancelled")) {
        return Err("probe_cancel");
    }
    if !matches!(VideoProbe::start(tools(root, hashes), file.to_path_buf(), expected, Duration::ZERO),
        Err("invalid_request"))
    {
        return Err("probe_timeout");
    }
    // FFmpeg is not needed for metadata-only probing.
    let mut no_ffmpeg = hashes;
    no_ffmpeg.ffmpeg[0] ^= 1;
    if run_probe(file, root, no_ffmpeg, expected, false)? != dimensions {
        return Err("probe_tools");
    }
    Ok(())
}

// Keep this list within the hosted wrapper's VIDEO_QA_STAGES allowlist.
// Unknown decoder errors never cross the QA output boundary.
fn decoder_stage(code: &'static str) -> &'static str {
    match code {
        known @ ("cancelled" | "container" | "container_limit" | "decode_failed"
        | "decode_limit" | "empty_clip" | "external_reference" | "hash_limit"
        | "hash_read" | "hash_unavailable" | "image_limit" | "input_limit" | "input_read"
        | "invalid_region" | "invalid_request" | "nonlocal_path" | "path_unavailable"
        | "probe_failed" | "probe_limit" | "probe_memory_limit" | "process_start"
        | "process_wait" | "source_changed" | "timeout" | "timestamp" | "tool_hash"
        | "unsafe_path" | "unsafe_tool" | "unsupported_media" | "unsupported_platform"
        | "windows_rust_version" | "worker_failed" | "worker_start") => known,
        _ => "decode",
    }
}

fn completed(outcome: Outcome) -> QaResult<Vec<FeatureFrame>> {
    match outcome {
        Outcome::Complete(frames) => Ok(frames),
        Outcome::Failed(code, _) => Err(decoder_stage(code)),
    }
}

fn expect_failure(outcome: Outcome, expected: &str) -> QaResult<()> {
    match outcome {
        Outcome::Failed(code, 0) if code == expected => Ok(()),
        _ => Err("failure_boundary"),
    }
}

// The generated MOV/MP4 must exercise seeking to a trailing moov atom.
fn trailing_moov(path: &Path) -> QaResult<()> {
    let file = File::open(path).map_err(|_| "container")?;
    let mut data = Vec::new();
    file.take(1_048_577).read_to_end(&mut data).map_err(|_| "container")?;
    if data.is_empty() || data.len() > 1_048_576 { return Err("container"); }
    let mut offset = 0usize;
    let mut mdat = None;
    let mut moov = None;
    while offset < data.len() {
        let header = data.get(offset..offset + 8).ok_or("container")?;
        let size = u32::from_be_bytes(header[..4].try_into().map_err(|_| "container")?) as usize;
        if size < 8 || size > data.len() - offset { return Err("container"); }
        match &header[4..8] {
            b"mdat" => { if mdat.replace(offset).is_some() { return Err("container"); } }
            b"moov" => { if moov.replace(offset).is_some() { return Err("container"); } }
            _ => {}
        }
        offset += size;
    }
    if !matches!((mdat, moov), (Some(a), Some(b)) if a < b) { return Err("container"); }
    Ok(())
}

fn check_feature(feature: &FrameFeature, expected_ms: u64) -> QaResult<()> {
    if !feature.valid() || feature.at_ms != expected_ms || feature.change_milli > 1000
        || feature.dx.is_some_and(|x| x.unsigned_abs() > CROP.w / 8)
        || feature.dy.is_some_and(|y| y.unsigned_abs() > CROP.h / 8)
    {
        return Err("feature");
    }
    let value = serde_json::to_value(feature).map_err(|_| "feature")?;
    let object = value.as_object().ok_or("feature")?;
    if object.len() != 5 || !["at_ms", "luma", "change_milli", "dx", "dy"].iter().all(|k| object.contains_key(*k))
        || value["luma"].as_array().is_none_or(|a| a.len() != 64 || a.iter().any(|v| v.as_u64().is_none_or(|n| n > 255)))
    {
        return Err("serialization");
    }
    let restored: FrameFeature = serde_json::from_value(value).map_err(|_| "serialization")?;
    if &restored != feature { return Err("serialization"); }
    Ok(())
}

// Compare actual decoded previews with and without the mask. Replacing every
// masked input pixel with a sentinel must produce exactly the same descriptor.
fn check_masked(plain: &[FeatureFrame], masked: &[FeatureFrame]) -> QaResult<()> {
    if plain.len() != 2 || masked.len() != 2 { return Err("frames"); }
    let mut extractor = FeatureExtractor::default();
    let mut saw_visible_input = false;
    for (index, (original, protected)) in plain.iter().zip(masked).enumerate() {
        let at_ms = (index as u64) * 500;
        check_feature(&original.feature, at_ms)?;
        check_feature(&protected.feature, at_ms)?;
        let a = original.preview.as_ref().ok_or("preview")?;
        let b = protected.preview.as_ref().ok_or("preview")?;
        if a.width != CROP.w || a.height != CROP.h || b.width != a.width || b.height != a.height
            || a.width > PREVIEW_EDGE || a.height > PREVIEW_EDGE
            || a.rgb.len() != (a.width * a.height * 3) as usize || b.rgb.len() != a.rgb.len()
        {
            return Err("preview");
        }
        let mut sentinel = a.rgb.clone();
        for y in 0..a.height {
            for x in 0..a.width {
                let i = ((y * a.width + x) * 3) as usize;
                let inside = CROP.x + x >= MASK.x && CROP.x + x < MASK.x + MASK.w
                    && CROP.y + y >= MASK.y && CROP.y + y < MASK.y + MASK.h;
                if inside {
                    saw_visible_input |= a.rgb[i..i + 3].iter().any(|v| *v != 0);
                    if b.rgb[i..i + 3] != [0, 0, 0] { return Err("mask"); }
                    sentinel[i..i + 3].copy_from_slice(&[231, 17, 193]);
                } else if a.rgb[i..i + 3] != b.rgb[i..i + 3] {
                    return Err("crop");
                }
            }
        }
        let expected = extractor.push(at_ms, sentinel, (64, 48), CROP, &[MASK], false)
            .map_err(|_| "feature")?;
        if expected.feature != protected.feature || protected.preview.is_none() {
            return Err("mask");
        }
    }
    if !saw_visible_input { return Err("fixture"); }
    Ok(())
}

fn check_crop(full: &[FeatureFrame], cropped: &[FeatureFrame]) -> QaResult<()> {
    if full.len() != 2 || cropped.len() != 2 { return Err("crop"); }
    for (source, crop) in full.iter().zip(cropped) {
        let a = source.preview.as_ref().ok_or("crop")?;
        let b = crop.preview.as_ref().ok_or("crop")?;
        if a.width != 64 || a.height != 48 || b.width != CROP.w || b.height != CROP.h
            || a.rgb.len() != 64 * 48 * 3 || b.rgb.len() != (CROP.w * CROP.h * 3) as usize
        {
            return Err("crop");
        }
        for y in 0..CROP.h {
            for x in 0..CROP.w {
                let src = (((y + CROP.y) * a.width + x + CROP.x) * 3) as usize;
                let dst = ((y * b.width + x) * 3) as usize;
                if a.rgb[src..src + 3] != b.rgb[dst..dst + 3] { return Err("crop"); }
            }
        }
    }
    Ok(())
}

/// Compare a completed clip against the same masked continuous sequence.
// OpenAI-Codex_AviProofAS: Keep preview pixels local and require exact agreement.
fn check_clip_reference(actual: &[FeatureFrame], reference: &[FeatureFrame], previews: bool) -> QaResult<()> {
    if reference.is_empty() || actual.len() != reference.len() { return Err("clip"); }
    for (frame, expected) in actual.iter().zip(reference) {
        if frame.feature != expected.feature || frame.candidate_change != expected.candidate_change {
            return Err("clip");
        }
        if previews {
            let a = frame.preview.as_ref().ok_or("clip")?;
            let b = expected.preview.as_ref().ok_or("clip")?;
            if a.width != b.width || a.height != b.height || a.rgb != b.rgb { return Err("clip"); }
        } else if frame.preview.is_some() {
            return Err("clip");
        }
    }
    Ok(())
}

fn verify_case(file: &Path, root: &Path, hashes: Hashes, mov: bool) -> QaResult<()> {
    let hash = fingerprint_source(file, TIMEOUT).map_err(|_| "fingerprint")?;
    check_probe(file, root, hashes, hash)?;
    if mov { trailing_moov(file)?; }
    let plain = completed(run(root, hashes, request(file, hash, 0, 1000, true, vec![]), false)?)?;
    let masked = completed(run(root, hashes, request(file, hash, 0, 1000, true, vec![MASK]), false)?)?;
    let mut full_request = request(file, hash, 0, 1000, true, vec![]);
    full_request.rect = Rect { x: 0, y: 0, w: 64, h: 48 };
    let full = completed(run(root, hashes, full_request, false)?)?;
    check_crop(&full, &plain)?;
    check_masked(&plain, &masked)?;
    // OpenAI-Codex_AviProofAS: The 2 fps fixture has frames at 0 and 500 ms.
    // The right endpoint is exclusive, but the final frame must cover it.
    let first = completed(run(root, hashes, request(file, hash, 0, 500, false, vec![MASK]), false)?)?;
    check_clip_reference(&first, &masked[..1], false)?;
    let both = completed(run(root, hashes, request(file, hash, 0, 501, false, vec![MASK]), false)?)?;
    check_clip_reference(&both, &masked, false)?;
    // Warm from the authorized origin; publish only the frame at 500 ms.
    let boundary = VideoDecoder::start_preview(tools(root, hashes),
        request(file, hash, 113, 501, true, vec![MASK]), 0).map_err(|_| "seek_start")?;
    let boundary = completed(collect(boundary, false)?)?;
    check_clip_reference(&boundary, &masked[1..], true)?;
    let clip = completed(run(root, hashes, request(file, hash, 500, 1000, false, vec![MASK]), false)?)?;
    // A non-frame-aligned end is valid when the last video frame covers it.
    let partial = completed(run(root, hashes, request(file, hash, 0, 750, false, vec![]), false)?)?;
    let tail = completed(run(root, hashes, request(file, hash, 500, 750, false, vec![]), false)?)?;
    if partial.len() != 2 || tail.len() != 1 { return Err("clip"); }
    check_feature(&tail[0].feature, 500)?;
    // Failure may follow provisional frames. Never treat them as completed.
    for (end, previews) in [(1001, false), (1500, true)] {
        if !matches!(run(root, hashes, request(file, hash, 0, end, previews, vec![]), false)?,
            Outcome::Failed("timestamp", _)) { return Err("clip"); }
    }
    let overrun_seek = VideoDecoder::start_preview(tools(root, hashes),
        request(file, hash, 500, 1001, true, vec![MASK]), 0).map_err(|_| "seek_start")?;
    if !matches!(collect(overrun_seek, false)?, Outcome::Failed("timestamp", _)) {
        return Err("seek_scope");
    }
    if clip.len() != 1 || clip[0].preview.is_some() { return Err("clip"); }
    check_feature(&clip[0].feature, 500)?;
    // The clip starts a new feature sequence, so its first change is unknown.
    if clip[0].feature.luma != masked[1].feature.luma
        || clip[0].feature.change_milli != 0 || clip[0].feature.dx.is_some()
        || clip[0].feature.dy.is_some()
    {
        return Err("clip");
    }
    // Half-open non-aligned boundaries must not publish the frame at 0 ms.
    let aligned = completed(run(root, hashes, request(file, hash, 113, 587, false, vec![MASK]), false)?)?;
    if aligned.len() != 1 || aligned[0].feature != clip[0].feature { return Err("clip"); }
    let empty = run(root, hashes, request(file, hash, 113, 390, false, vec![]), false)?;
    if !matches!(empty, Outcome::Failed("empty_clip", _)) { return Err("clip"); }
    let warm = VideoDecoder::start_preview(tools(root, hashes),
        request(file, hash, 113, 587, true, vec![MASK]), 0).map_err(|_| "seek_start")?;
    let warm = completed(collect(warm, false)?)?;
    if warm.len() != 1 || warm[0].feature != masked[1].feature { return Err("seek_feature"); }
    // A seek with authorized history must match the same continuous frame.
    let seek = VideoDecoder::start_preview(tools(root, hashes),
        request(file, hash, 500, 1000, true, vec![MASK]), 0).map_err(|_| "seek_start")?;
    let sought = completed(collect(seek, false)?)?;
    if sought.len() != 1 || sought[0].feature != masked[1].feature
        || sought[0].candidate_change != masked[1].candidate_change
    {
        return Err("seek_feature");
    }
    // With no frame inside the authorized left boundary, change is unknown.
    let bounded = VideoDecoder::start_preview(tools(root, hashes),
        request(file, hash, 500, 1000, true, vec![MASK]), 250).map_err(|_| "seek_start")?;
    let first = completed(collect(bounded, false)?)?;
    if first.len() != 1 || first[0].feature != clip[0].feature {
        return Err("seek_scope");
    }
    if !matches!(VideoDecoder::start_preview(tools(root, hashes),
        request(file, hash, 500, 1000, false, vec![MASK]), 0), Err("invalid_request"))
        || !matches!(VideoDecoder::start_preview(tools(root, hashes),
            request(file, hash, 500, 1000, true, vec![MASK]), 501), Err("invalid_request"))
    {
        return Err("seek_scope");
    }
    let mut bad_hash = hash;
    bad_hash[0] ^= 1;
    expect_failure(run(root, hashes, request(file, bad_hash, 0, 1000, false, vec![]), false)?, "source_changed")?;
    let mut bad_probe = hashes;
    bad_probe.ffprobe[0] ^= 1;
    expect_failure(run(root, bad_probe, request(file, hash, 0, 1000, false, vec![]), false)?, "tool_hash")?;
    let mut bad_ffmpeg = hashes;
    bad_ffmpeg.ffmpeg[0] ^= 1;
    expect_failure(run(root, bad_ffmpeg, request(file, hash, 0, 1000, false, vec![]), false)?, "tool_hash")?;
    let mut invalid = request(file, hash, 0, 1000, false, vec![]);
    invalid.rect = Rect { x: 60, y: 0, w: 8, h: 8 };
    expect_failure(run(root, hashes, invalid, false)?, "invalid_region")?;
    expect_failure(run(root, hashes, request(file, hash, 0, 1000, false, vec![]), true)?, "cancelled")?;
    Ok(())
}

// OpenAI-Codex_MotionDecodeAK
// Every frame remains provisional until the scoped decoder reports Finished.
const MOTION_RECT: Rect = Rect { x: 0, y: 0, w: 160, h: 160 };
const MOTION_MASKS: [Rect; 2] = [
    Rect { x: 20, y: 20, w: 50, h: 40 },
    Rect { x: 90, y: 80, w: 60, h: 40 },
];

fn motion_frames(file: &Path, root: &Path, hashes: Hashes, hash: [u8; 32],
    start: u64, end: u64, masks: Vec<Rect>) -> QaResult<Vec<FeatureFrame>>
{
    let mut req = request(file, hash, start, end, false, masks);
    req.rect = MOTION_RECT;
    let scope = video_features::RegionScope { session: 1, authorization: 2 };
    let decoder = VideoDecoder::start_scoped(tools(root, hashes), req, scope)
        .map_err(|_| "motion")?;
    completed(collect(decoder, false).map_err(|_| "motion")?).map_err(|_| "motion")
}

fn motion_times(frames: &[FeatureFrame], expected: &[u64]) -> bool {
    frames.len() == expected.len() && frames.iter().zip(expected).all(|(frame, at)| {
        frame.feature.valid() && frame.feature.at_ms == *at && frame.preview.is_none()
            && frame.patches.valid_for(MOTION_RECT)
    })
}

fn no_motion_history(frame: &FeatureFrame) -> bool {
    frame.feature.change_milli == 0 && frame.feature.dx.is_none() && frame.feature.dy.is_none()
        && frame.region_cue.is_none() && frame.patches == Default::default()
}

// The fixed hosted FFV1 fixture uses the same two textured patches as the
// region-cue tests. No raw pixels or local paths are emitted by this check.
fn verify_motion(fixtures: &Path, root: &Path, hashes: Hashes) -> QaResult<()> {
    let file = fixtures.join("synthetic-motion.mkv");
    let hash = fingerprint_source(&file, TIMEOUT).map_err(|_| "motion")?;
    let dimensions = run_probe(&file, root, hashes, hash, false).map_err(|_| "motion")?;
    if dimensions != (VideoDimensions { width: 160, height: 160 }) { return Err("motion"); }

    let plain = motion_frames(&file, root, hashes, hash, 0, 400, vec![])?;
    if !motion_times(&plain, &[0, 100, 200, 300]) || !no_motion_history(&plain[0]) {
        return Err("motion");
    }
    let patches = plain[1].patches.0;
    let [Some(a), Some(b)] = patches else { return Err("motion"); };
    let positive = |p: video_features::PatchCue| p.grid_x < 6 && p.grid_y < 6
        && p.motion.dx_px == 10 && p.motion.dy_px == 0 && p.motion.elapsed_ms == 100;
    let negative = |p: video_features::PatchCue| p.grid_x >= 8 && p.grid_y >= 6
        && p.motion.dx_px == -10 && p.motion.dy_px == 0 && p.motion.elapsed_ms == 100;
    if !((positive(a) && negative(b)) || (positive(b) && negative(a)))
        || plain[2].patches != Default::default()
    {
        return Err("motion");
    }

    // Both moving regions are fully masked before feature extraction.
    let masked = motion_frames(&file, root, hashes, hash, 0, 400, MOTION_MASKS.to_vec())?;
    if !motion_times(&masked, &[0, 100, 200, 300]) || !no_motion_history(&masked[0])
        || masked.iter().any(|frame| frame.patches != Default::default())
    {
        return Err("motion");
    }

    // The half-open clip starts a new history at 100 ms.
    let clip = motion_frames(&file, root, hashes, hash, 100, 300, vec![])?;
    if !motion_times(&clip, &[100, 200]) || !no_motion_history(&clip[0])
        || clip[0].feature.luma != plain[1].feature.luma
        || clip[1].feature.luma != plain[2].feature.luma
        || clip[1].patches != Default::default()
    {
        return Err("motion");
    }
    Ok(())
}

// OpenAI-Codex_TraceOriginAZ: The crop uses the original 160×160 fixture coordinates.
// Its 5×10 cells place origin 3 at source (60, 60), inside the moving texture.
const ANCHOR_RECT: Rect = Rect { x: 45, y: 0, w: 80, h: 160 };

fn anchor_frames(file: &Path, root: &Path, hashes: Hashes, hash: [u8; 32],
    start: u64, end: u64, masks: Vec<Rect>) -> QaResult<Vec<FeatureFrame>>
{
    let mut req = request(file, hash, start, end, false, masks);
    req.rect = ANCHOR_RECT;
    let scope = video_features::RegionScope { session: 1, authorization: 2 };
    let decoder = VideoDecoder::start_scoped_at(tools(root, hashes), req, scope, 3)
        .map_err(|_| "motion")?;
    completed(collect(decoder, false).map_err(|_| "motion")?).map_err(|_| "motion")
}

fn anchor_times(frames: &[FeatureFrame], expected: &[u64]) -> bool {
    frames.len() == expected.len() && frames.iter().zip(expected).all(|(frame, at)| {
        frame.feature.valid() && frame.feature.at_ms == *at && frame.preview.is_none()
            && frame.patches.valid_for(ANCHOR_RECT)
    })
}

fn verify_anchor(file: &Path, root: &Path, hashes: Hashes, hash: [u8; 32]) -> QaResult<()> {
    let frames = anchor_frames(file, root, hashes, hash, 0, 400, vec![])?;
    if !anchor_times(&frames, &[0, 100, 200, 300]) || !no_motion_history(&frames[0])
        || frames[0].center_trace.is_some() || frames[1].center_trace.is_some()
    { return Err("motion"); }
    for (index, at, count) in [(2, 200, 3), (3, 300, 4)] {
        let Some(trace) = frames[index].center_trace else { return Err("motion"); };
        if !trace.valid_for(ANCHOR_RECT, at, 0) || trace.anchor != 3 || trace.frames != count
            || trace.dx_px != 20 || trace.dy_px != 0
        { return Err("motion"); }
    }

    // Fully masked feature cells remain zero; no preview or trace is exposed.
    let mask = Rect { x: 60, y: 60, w: 20, h: 40 };
    let masked = anchor_frames(file, root, hashes, hash, 0, 400, vec![mask])?;
    if !anchor_times(&masked, &[0, 100, 200, 300]) || !no_motion_history(&masked[0])
        || masked.iter().any(|frame| frame.center_trace.is_some()
            || frame.feature.luma[3 * 8 + 2] != 0 || frame.feature.luma[4 * 8 + 2] != 0)
    { return Err("motion"); }

    let clip = anchor_frames(file, root, hashes, hash, 100, 300, vec![])?;
    if !anchor_times(&clip, &[100, 200]) || !no_motion_history(&clip[0])
        || clip.iter().any(|frame| frame.center_trace.is_some())
        || clip[0].feature.luma != frames[1].feature.luma
        || clip[1].feature.luma != frames[2].feature.luma
    { return Err("motion"); }
    Ok(())
}

// OpenAI-Codex_CenterDecodeAN: Verify the hosted center texture without retaining pixels.
fn verify_center(fixtures: &Path, root: &Path, hashes: Hashes) -> QaResult<()> {
    let file = fixtures.join("synthetic-center.mkv");
    let hash = fingerprint_source(&file, TIMEOUT).map_err(|_| "motion")?;
    let dimensions = run_probe(&file, root, hashes, hash, false).map_err(|_| "motion")?;
    if dimensions != (VideoDimensions { width: 160, height: 160 }) { return Err("motion"); }

    let frames = motion_frames(&file, root, hashes, hash, 0, 400, vec![])?;
    if !motion_times(&frames, &[0, 100, 200, 300]) || !no_motion_history(&frames[0])
        || frames[0].center_trace.is_some() || frames[1].center_trace.is_some()
    { return Err("motion"); }
    for (index, at, count) in [(2, 200, 3), (3, 300, 4)] {
        let Some(trace) = frames[index].center_trace else { return Err("motion"); };
        if !trace.valid_for(MOTION_RECT, at, 0) || trace.frames != count
            || trace.dx_px != 20 || trace.dy_px != 0
        { return Err("motion"); }
    }

    // The full initial center is masked before extraction.
    let center_mask = Rect { x: 60, y: 60, w: 40, h: 40 };
    let masked = motion_frames(&file, root, hashes, hash, 0, 400, vec![center_mask])?;
    if !motion_times(&masked, &[0, 100, 200, 300]) || !no_motion_history(&masked[0])
        || masked.iter().any(|frame| frame.center_trace.is_some())
    { return Err("motion"); }

    // A new half-open clip has only two frames and cannot inherit the earlier trace.
    let clip = motion_frames(&file, root, hashes, hash, 100, 300, vec![])?;
    if !motion_times(&clip, &[100, 200]) || !no_motion_history(&clip[0])
        || clip.iter().any(|frame| frame.center_trace.is_some())
        || clip[0].feature.luma != frames[1].feature.luma
        || clip[1].feature.luma != frames[2].feature.luma
    { return Err("motion"); }
    verify_anchor(&file, root, hashes, hash)
}

// OpenAI-Codex_TimingProbeAP: Verify actual presentation times in the hosted
// variable-timing fixture. Completion must prove the final frame's coverage.
fn verify_timing(fixtures: &Path, root: &Path, hashes: Hashes) -> QaResult<()> {
    let file = fixtures.join("synthetic-timing.mkv");
    let hash = fingerprint_source(&file, TIMEOUT)?;
    if run_probe(&file, root, hashes, hash, false)? != (VideoDimensions { width: 160, height: 160 }) {
        return Err("timing");
    }
    let full = completed(run(root, hashes, request(&file, hash, 0, 401, false, vec![]), false)?)?;
    if full.len() != 4 || !full.iter().zip([0, 100, 300, 400]).all(|(frame, at)| {
        frame.feature.valid() && frame.feature.at_ms == at && frame.preview.is_none()
    }) {
        return Err("timing");
    }

    // The half-open interval excludes the frames at 0 and 100 ms.
    let clip = completed(run(root, hashes, request(&file, hash, 101, 401, false, vec![]), false)?)?;
    if clip.len() != 2 || clip[0].feature.at_ms != 300 || clip[1].feature.at_ms != 400
        || clip.iter().any(|frame| !frame.feature.valid() || frame.preview.is_some())
        || !no_motion_history(&clip[0])
        || clip[0].feature.luma != full[2].feature.luma
        || clip[1].feature.luma != full[3].feature.luma
    {
        return Err("timing");
    }

    // The same four provisional frames cannot establish coverage at 900 ms.
    if !matches!(run(root, hashes, request(&file, hash, 0, 900, false, vec![]), false)?,
        Outcome::Failed("timestamp", 4))
    {
        return Err("timing");
    }
    Ok(())
}
fn acceptance() -> QaResult<()> {
    let (fixtures, root, hashes) = hosted_inputs()?;
    println!("VIDEO_DECODE_QA_ENV_OK");
    for (index, extension) in ["mp4", "mov", "mkv", "avi", "webm"].iter().enumerate() {
        let file = fixtures.join(format!("synthetic.{extension}"));
        println!("VIDEO_DECODE_QA_CASE_BEGIN case={}", index + 1);
        verify_case(&file, &root, hashes, index < 2)?;
        println!("VIDEO_DECODE_QA_CASE_OK case={} frames=2 clip_frames=1", index + 1);
    }
    verify_motion(&fixtures, &root, hashes).map_err(|_| "motion")?;
    verify_center(&fixtures, &root, hashes).map_err(|_| "motion")?;
    verify_timing(&fixtures, &root, hashes).map_err(|_| "timing")?;
    println!("VIDEO_TIMING_QA_OK frames=4 clip_frames=2");
    println!("VIDEO_CENTER_QA_OK frames=4 dx_px=20 dy_px=0 masked=0 clip_frames=2");
    println!("VIDEO_MOTION_QA_OK frames=4 patches=2 masked=0 clip_frames=2");
    Ok(())
}

fn main() -> ExitCode {
    match acceptance() {
        Ok(()) => {
            println!("VIDEO_DECODE_QA_OK cases=5 frames=10 clip_frames=5");
            ExitCode::SUCCESS
        }
        Err(stage) => {
            // Only fixed internal stage codes are printed.
            eprintln!("VIDEO_DECODE_QA_FAILED stage={stage}");
            ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod stage_tests {
    use super::*;

    #[test]
    fn clip_reference_rejects_mismatched_frames_and_previews() {
        // OpenAI-Codex_AviProofAS: Exercise comparison guards with synthetic values.
        let frame = |at_ms, preview| FeatureFrame {
            feature: FrameFeature { at_ms, luma: [0; 64], change_milli: 0, dx: None, dy: None },
            candidate_change: false, preview, region_cue: None, patches: Default::default(),
            center_trace: None,
        };
        let image = || Some(video_features::MaskedPreview { width: 1, height: 1, rgb: vec![1, 2, 3] });
        let reference = [frame(500, image())];
        assert!(check_clip_reference(&[frame(500, image())], &reference, true).is_ok());
        assert!(check_clip_reference(&[frame(500, None)], &reference, false).is_ok());
        assert!(check_clip_reference(&[], &[], false).is_err());
        assert!(check_clip_reference(&[], &reference, false).is_err());
        assert!(check_clip_reference(&[frame(0, None)], &reference, false).is_err());
        assert!(check_clip_reference(&[frame(500, None)], &reference, true).is_err());
        assert!(check_clip_reference(&[frame(500, image())], &reference, false).is_err());
        let wrong = Some(video_features::MaskedPreview { width: 1, height: 1, rgb: vec![3, 2, 1] });
        assert!(check_clip_reference(&[frame(500, wrong)], &reference, true).is_err());
    }

    #[test]
    fn completed_reports_only_fixed_decoder_stages() {
        assert!(completed(Outcome::Complete(Vec::new())).is_ok());
        for code in ["probe_failed", "decode_failed", "cancelled", "timeout", "timestamp"] {
            assert!(matches!(completed(Outcome::Failed(code, 0)), Err(stage) if stage == code));
        }
        assert!(matches!(completed(Outcome::Failed("probe_memory_limit", 0)), Err("probe_memory_limit")));
        assert!(matches!(completed(Outcome::Failed("private/path", 1)), Err("decode")));
    }
}
