//! Bounded, in-memory playback of a verified masked video preview.
//! OpenAI-Codex_PlayerCoreU
//!
//! The host must discard the buffer on cancellation or failure and call
//! finish only after VideoDecoder reports Finished and has joined.

use super::video_features::{MaskedPreview, PREVIEW_EDGE};
use std::time::Instant;

const MAX_DURATION_MS: u64 = 120_000;
const MAX_TIMELINE_MS: u64 = 3_600_000;
const MAX_FRAMES: usize = 1_801;
const MAX_RGB_BYTES: usize = 48 * 1024 * 1024;
const MAX_SOURCE_RGB: usize = (PREVIEW_EDGE as usize) * (PREVIEW_EDGE as usize) * 3;
// A 67 ms minimum separation keeps any one-second interval at or below 15 frames.
const MIN_INTERVAL_MS: u64 = 67;

struct Frame {
    at_ms: u64,
    image: MaskedPreview,
}

impl Drop for Frame {
    fn drop(&mut self) {
        self.image.rgb.fill(0);
    }
}

/// An opaque provisional buffer. No image can be read before finish.
pub(super) struct PreviewBuffer {
    start_ms: u64,
    end_ms: u64,
    max_frames: usize,
    frame_budget: usize,
    stored_bytes: usize,
    source_size: Option<(u32, u32)>,
    target_size: Option<(u32, u32)>,
    last_seen: Option<u64>,
    failed: bool,
    frames: Vec<Frame>,
}

impl PreviewBuffer {
    pub(super) fn new(start_ms: u64, end_ms: u64) -> Option<Self> {
        let duration = end_ms.checked_sub(start_ms)?;
        if duration == 0 || duration > MAX_DURATION_MS || end_ms > MAX_TIMELINE_MS {
            return None;
        }
        // Reserve for an initial frame and the current incoming masked RGB.
        let max_frames = ((duration * 15 + 999) / 1000 + 1) as usize;
        let max_frames = max_frames.min(MAX_FRAMES);
        let frame_budget = (MAX_RGB_BYTES - MAX_SOURCE_RGB) / max_frames;
        let mut frames = Vec::new();
        frames.try_reserve_exact(max_frames).ok()?;
        Some(Self { start_ms, end_ms, max_frames, frame_budget, stored_bytes: 0,
            source_size: None, target_size: None, last_seen: None, failed: false, frames })
    }

    /// Timestamps are source-relative milliseconds, not clip-relative.
    /// Any invalid input poisons the entire batch, even if it would be dropped.
    pub(super) fn push(&mut self, at_ms: u64, mut preview: MaskedPreview) -> Result<(), &'static str> {
        let result = if self.failed { Err("preview_failed") } else { self.push_inner(at_ms, &preview) };
        preview.rgb.fill(0);
        if result.is_err() {
            self.frames.clear();
            self.stored_bytes = 0;
            self.failed = true;
        }
        result
    }

    fn push_inner(&mut self, at_ms: u64, preview: &MaskedPreview) -> Result<(), &'static str> {
        let (width, height) = (preview.width, preview.height);
        if at_ms < self.start_ms || at_ms >= self.end_ms
            || self.last_seen.is_some_and(|last| at_ms <= last)
        {
            return Err("preview_timestamp");
        }
        if width == 0 || height == 0 || width > PREVIEW_EDGE || height > PREVIEW_EDGE
            || preview.rgb.len() != (u64::from(width) * u64::from(height) * 3) as usize
            || preview.rgb.capacity() > MAX_SOURCE_RGB
            || self.source_size.is_some_and(|size| size != (width, height))
        {
            return Err("preview_size");
        }
        self.last_seen = Some(at_ms);
        if self.frames.last().is_some_and(|last| at_ms - last.at_ms < MIN_INTERVAL_MS) {
            return Ok(());
        }
        if self.frames.len() >= self.max_frames {
            return Err("preview_limit");
        }
        let max_pixels = self.frame_budget / 3;
        let (out_width, out_height) = *self.target_size.get_or_insert_with(|| {
            target_size(width, height, max_pixels)
        });
        self.source_size = Some((width, height));
        let bytes = (u64::from(out_width) * u64::from(out_height) * 3) as usize;
        if bytes == 0 || bytes > self.frame_budget {
            return Err("preview_limit");
        }
        let mut rgb = Vec::new();
        rgb.try_reserve_exact(bytes).map_err(|_| "preview_limit")?;
        if rgb.capacity() > self.frame_budget
            || self.stored_bytes.checked_add(rgb.capacity())
                .and_then(|n| n.checked_add(preview.rgb.capacity()))
                .is_none_or(|n| n > MAX_RGB_BYTES)
        {
            return Err("preview_limit");
        }
        rgb.resize(bytes, 0);
        // Nearest-neighbor sampling never blends masked pixels with their neighbors.
        for y in 0..out_height {
            for x in 0..out_width {
                let sx = u64::from(x) * u64::from(width) / u64::from(out_width);
                let sy = u64::from(y) * u64::from(height) / u64::from(out_height);
                let from = ((sy * u64::from(width) + sx) * 3) as usize;
                let to = ((u64::from(y) * u64::from(out_width) + u64::from(x)) * 3) as usize;
                rgb[to..to + 3].copy_from_slice(&preview.rgb[from..from + 3]);
            }
        }
        self.stored_bytes += rgb.capacity();
        self.frames.push(Frame { at_ms, image: MaskedPreview { width: out_width, height: out_height, rgb } });
        Ok(())
    }

    /// The caller must first receive Finished from the decoder.
    pub(super) fn finish(self, now: Instant) -> Result<PreviewPlayer, &'static str> {
        if self.failed || self.frames.is_empty() {
            return Err("preview_incomplete");
        }
        Ok(PreviewPlayer { start_ms: self.start_ms, end_ms: self.end_ms,
            frames: self.frames, anchor: now, offset_ms: 0, paused: false })
    }
}

fn target_size(width: u32, height: u32, max_pixels: usize) -> (u32, u32) {
    let pixels = u64::from(width) * u64::from(height);
    if pixels <= max_pixels as u64 {
        return (width, height);
    }
    let w = ((max_pixels as f64 * f64::from(width) / f64::from(height)).sqrt().floor() as u32)
        .clamp(1, width);
    let h = (u64::from(w) * u64::from(height) / u64::from(width))
        .max(1).min(u64::from(height)).min(max_pixels as u64 / u64::from(w)) as u32;
    (w, h)
}

/// One borrowed, already masked frame. Position follows the playback clock.
pub(super) struct PlaybackSample<'a> {
    pub(super) at_ms: u64,
    pub(super) image: &'a MaskedPreview,
    pub(super) position: f32,
    pub(super) finished: bool,
}

pub(super) struct PreviewPlayer {
    start_ms: u64,
    end_ms: u64,
    frames: Vec<Frame>,
    anchor: Instant,
    offset_ms: u64,
    paused: bool,
}

impl PreviewPlayer {
    fn offset(&self, now: Instant) -> u64 {
        let duration = self.end_ms - self.start_ms;
        if self.paused {
            return self.offset_ms;
        }
        let elapsed = now.saturating_duration_since(self.anchor).as_millis().min(u128::from(duration)) as u64;
        self.offset_ms.saturating_add(elapsed).min(duration)
    }

    pub(super) fn pause(&mut self, now: Instant) {
        if !self.paused {
            self.offset_ms = self.offset(now);
            self.anchor = now.max(self.anchor);
            self.paused = true;
        }
    }

    pub(super) fn resume(&mut self, now: Instant) {
        if self.paused {
            self.anchor = now.max(self.anchor);
            self.paused = false;
        }
    }

    pub(super) fn play(&mut self, now: Instant) {
        self.resume(now);
    }

    pub(super) fn paused(&self) -> bool {
        self.paused
    }

    /// Seeking preserves the pause state. Invalid ratios leave all state unchanged.
    pub(super) fn seek(&mut self, ratio: f64, now: Instant) -> bool {
        if !ratio.is_finite() || !(0.0..=1.0).contains(&ratio) {
            return false;
        }
        let duration = self.end_ms - self.start_ms;
        self.offset_ms = if ratio == 1.0 { duration } else { (ratio * duration as f64).floor() as u64 };
        self.anchor = now.max(self.anchor);
        true
    }

    pub(super) fn sample(&self, now: Instant) -> PlaybackSample<'_> {
        let offset = self.offset(now);
        let duration = self.end_ms - self.start_ms;
        let at = self.start_ms + offset;
        let index = self.frames.partition_point(|frame| frame.at_ms <= at).saturating_sub(1);
        let frame = &self.frames[index];
        PlaybackSample { at_ms: frame.at_ms, image: &frame.image,
            position: (offset as f64 / duration as f64) as f32, finished: offset >= duration }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;

    fn image(width: u32, height: u32, value: u8) -> MaskedPreview {
        MaskedPreview { width, height, rgb: vec![value; (width * height * 3) as usize] }
    }

    #[test]
    fn source_timestamps_are_preserved_and_invalid_batches_cannot_finish() {
        let now = Instant::now();
        let mut buffer = PreviewBuffer::new(12_000, 13_000).unwrap();
        buffer.push(12_020, image(4, 2, 1)).unwrap();
        buffer.push(12_060, image(4, 2, 2)).unwrap();
        buffer.push(12_100, image(4, 2, 3)).unwrap();
        let player = buffer.finish(now).unwrap();
        assert_eq!(player.sample(now).at_ms, 12_020);
        assert_eq!(player.sample(now + Duration::from_millis(100)).at_ms, 12_100);
        assert_eq!(player.sample(now + Duration::from_millis(100)).image.rgb[0], 3);

        let mut invalid = PreviewBuffer::new(10, 1000).unwrap();
        invalid.push(20, image(4, 2, 1)).unwrap();
        invalid.push(30, image(4, 2, 1)).unwrap();
        assert!(invalid.push(25, image(4, 2, 1)).is_err());
        assert!(invalid.push(100, image(4, 2, 1)).is_err());
        assert!(invalid.finish(now).is_err());
    }

    #[test]
    fn playback_pause_seek_and_end_are_bounded() {
        let now = Instant::now();
        let mut buffer = PreviewBuffer::new(5000, 6000).unwrap();
        for at in [5000, 5100, 5500, 5900] {
            buffer.push(at, image(2, 2, 8)).unwrap();
        }
        let mut player = buffer.finish(now).unwrap();
        let t = now + Duration::from_millis(250);
        player.pause(t);
        assert!(player.paused());
        assert_eq!(player.sample(t + Duration::from_secs(10)).at_ms, 5100);
        assert_eq!(player.sample(t).position, 0.25);
        assert!(!player.seek(f64::NAN, t));
        assert!(!player.seek(-0.1, t));
        assert!(!player.seek(1.1, t));
        assert_eq!(player.sample(t).position, 0.25);
        assert!(player.seek(0.5, t));
        assert_eq!(player.sample(t).at_ms, 5500);
        player.resume(t);
        assert_eq!(player.sample(t + Duration::from_millis(450)).at_ms, 5900);
        assert!(player.sample(t + Duration::from_secs(1)).finished);
        assert!(player.seek(1.0, t + Duration::from_secs(1)));
        assert!(player.sample(t + Duration::from_secs(1)).finished);
        assert!(player.seek(0.0, t + Duration::from_secs(1)));
        assert_eq!(player.sample(t + Duration::from_secs(1)).at_ms, 5000);
    }

    #[test]
    fn limits_and_invalid_images_fail_closed() {
        assert!(PreviewBuffer::new(1, 1).is_none());
        assert!(PreviewBuffer::new(2, 1).is_none());
        assert!(PreviewBuffer::new(0, 120_001).is_none());
        assert!(PreviewBuffer::new(MAX_TIMELINE_MS, MAX_TIMELINE_MS + 1).is_none());
        assert!(PreviewBuffer::new(0, 1).unwrap().finish(Instant::now()).is_err());

        let mut buffer = PreviewBuffer::new(0, MAX_DURATION_MS).unwrap();
        for i in 0..1801u64 {
            let at = i * MIN_INTERVAL_MS;
            if at < MAX_DURATION_MS { buffer.push(at, image(4, 4, 1)).unwrap(); }
        }
        assert!(buffer.frames.len() <= MAX_FRAMES);
        assert!(buffer.stored_bytes + MAX_SOURCE_RGB <= MAX_RGB_BYTES);
        let mut large = PreviewBuffer::new(0, MAX_DURATION_MS).unwrap();
        large.push(0, image(PREVIEW_EDGE, PREVIEW_EDGE, 2)).unwrap();
        let size = large.target_size.unwrap();
        assert!(size.0 < PREVIEW_EDGE && size.1 < PREVIEW_EDGE);
        assert!(large.stored_bytes <= large.frame_budget);
        assert!(large.push(67, image(2, 2, 1)).is_err());
        assert!(large.finish(Instant::now()).is_err());

        let mut malformed = PreviewBuffer::new(0, 1000).unwrap();
        let mut bad = image(2, 2, 0);
        bad.rgb.pop();
        assert!(malformed.push(0, bad).is_err());
        assert!(malformed.finish(Instant::now()).is_err());
    }
}
