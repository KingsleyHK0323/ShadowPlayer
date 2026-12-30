//! Masked, bounded video features. No source pixels are serialized.
//! OpenAI-Codex_VideoCore52
//! OpenAI-Codex_SceneCueZ
//! OpenAI-Codex_FrameMonotonicAB
//! OpenAI-Codex_SceneCueTestAA
//! OpenAI-Codex_AreaCueAI
//! OpenAI-Codex_PreviewTypeAO
//! OpenAI-Codex_TraceOriginAZ

use serde::{Deserialize, Serialize};

#[path = "video_region_cue.rs"]
mod region_cue;

pub const MAX_PIXELS: u64 = 8_294_400;
pub const PREVIEW_EDGE: u32 = 320;
pub const CHANGE_THRESHOLD: u16 = 40;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Rect {
    pub x: u32,
    pub y: u32,
    pub w: u32,
    pub h: u32,
}

impl Rect {
    pub fn valid_for(self, width: u32, height: u32) -> bool {
        self.w > 0 && self.h > 0 && self.x.checked_add(self.w).is_some_and(|v| v <= width)
            && self.y.checked_add(self.h).is_some_and(|v| v <= height)
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields, try_from = "WireFeature")]
pub struct FrameFeature {
    pub at_ms: u64,
    #[serde(with = "luma_array")]
    pub luma: [u8; 64],
    pub change_milli: u16,
    pub dx: Option<i32>,
    pub dy: Option<i32>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WireFeature {
    at_ms: u64,
    #[serde(with = "luma_array")]
    luma: [u8; 64],
    change_milli: u16,
    dx: Option<i32>,
    dy: Option<i32>,
}

impl TryFrom<WireFeature> for FrameFeature {
    type Error = &'static str;

    fn try_from(value: WireFeature) -> Result<Self, Self::Error> {
        let feature = Self { at_ms: value.at_ms, luma: value.luma,
            change_milli: value.change_milli, dx: value.dx, dy: value.dy };
        if !feature.valid() { return Err("invalid_feature"); }
        Ok(feature)
    }
}

mod luma_array {
    use serde::de::{Error, SeqAccess, Visitor};
    use serde::{Deserializer, Serializer};
    use std::fmt;

    pub fn serialize<S: Serializer>(value: &[u8; 64], serializer: S) -> Result<S::Ok, S::Error> {
        serializer.collect_seq(value)
    }

    pub fn deserialize<'de, D: Deserializer<'de>>(deserializer: D) -> Result<[u8; 64], D::Error> {
        struct Cells;
        impl<'de> Visitor<'de> for Cells {
            type Value = [u8; 64];
            fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result { f.write_str("64 luma bytes") }
            fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> Result<Self::Value, A::Error> {
                let mut cells = [0; 64];
                for (i, cell) in cells.iter_mut().enumerate() {
                    *cell = seq.next_element()?.ok_or_else(|| A::Error::invalid_length(i, &self))?;
                }
                if seq.next_element::<u8>()?.is_some() { return Err(A::Error::invalid_length(65, &self)); }
                Ok(cells)
            }
        }
        deserializer.deserialize_seq(Cells)
    }
}

impl FrameFeature {
    pub fn valid(&self) -> bool {
        self.change_milli <= 1000 && self.dx.is_some() == self.dy.is_some()
    }
}

/// A local estimate in crop pixels, available only for a verified pair.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RegionCue {
    pub dx_px: i32,
    pub dy_px: i32,
    pub change_milli: u16,
    pub elapsed_ms: u64,
}

impl RegionCue {
    /// Validate a local cue before presenting it for the same crop geometry.
    pub fn valid_for(self, rect: Rect) -> bool {
        let cw = rect.w / 16;
        let ch = rect.h / 16;
        rect.w >= 64 && rect.h >= 64
            && (self.dx_px != 0 || self.dy_px != 0)
            && self.dx_px.unsigned_abs() <= cw * 2 && self.dy_px.unsigned_abs() <= ch * 2
            && self.dx_px.unsigned_abs() % cw == 0 && self.dy_px.unsigned_abs() % ch == 0
            && (1..=1000).contains(&self.change_milli) && (1..=250).contains(&self.elapsed_ms)
    }
}

/// A local estimate for a fixed 4-by-4 patch of the 16-by-16 grid.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PatchCue {
    pub grid_x: u8,
    pub grid_y: u8,
    pub motion: RegionCue,
}

impl PatchCue {
    fn end_for(self, rect: Rect) -> Option<(i32, i32)> {
        if self.grid_x > 12 || self.grid_y > 12 || !self.motion.valid_for(rect) {
            return None;
        }
        let x = i32::from(self.grid_x) + self.motion.dx_px / (rect.w / 16) as i32;
        let y = i32::from(self.grid_y) + self.motion.dy_px / (rect.h / 16) as i32;
        ((0..=12).contains(&x) && (0..=12).contains(&y)).then_some((x, y))
    }

    pub fn valid_for(self, rect: Rect) -> bool { self.end_for(rect).is_some() }
}

/// Local review evidence only; never part of the serialized frame feature.
#[derive(Default, Clone, Copy, Debug, PartialEq, Eq)]
pub struct PatchCues(pub [Option<PatchCue>; 2]);

impl PatchCues {
    pub fn valid_for(self, rect: Rect) -> bool {
        let Some(first) = self.0[0] else { return self.0[1].is_none(); };
        let Some(first_end) = first.end_for(rect) else { return false; };
        let Some(second) = self.0[1] else { return true; };
        let Some(second_end) = second.end_for(rect) else { return false; };
        let overlap = |a: (i32, i32), b: (i32, i32)| {
            (a.0 - b.0).abs() < 4 && (a.1 - b.1).abs() < 4
        };
        first.motion.elapsed_ms == second.motion.elapsed_ms
            && !overlap((i32::from(first.grid_x), i32::from(first.grid_y)),
                (i32::from(second.grid_x), i32::from(second.grid_y)))
            && !overlap(first_end, second_end)
    }
}
/// Caller-owned, nonzero epochs unique to a session and its current authorization.
/// Never reuse an epoch after revocation or across clips.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RegionScope {
    pub session: u64,
    pub authorization: u64,
}

pub struct MaskedPreview {
    pub width: u32,
    pub height: u32,
    pub rgb: Vec<u8>,
}

/// Local texture displacement from the first authorized frame. Never serialized.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct CenterTrace {
    /// Row-major origin in the authorized crop, from 0 through 8.
    pub anchor: u8,
    pub first_ms: u64, pub at_ms: u64, pub frames: u32, pub dx_px: i32, pub dy_px: i32,
}

// OpenAI-Codex_TraceOriginAZ: The 4×4 texture starts at one of nine grid positions.
pub(super) fn trace_anchor_position(anchor: u8) -> Option<(i32, i32)> {
    (anchor < 9).then(|| (3 + i32::from(anchor % 3) * 3, 3 + i32::from(anchor / 3) * 3))
}

impl CenterTrace {
    pub fn valid_for(self, rect: Rect, at_ms: u64, first_ms: u64) -> bool {
        let (cw, ch) = (i64::from(rect.w / 16), i64::from(rect.h / 16));
        if rect.w < 64 || rect.h < 64 || self.at_ms != at_ms || self.first_ms != first_ms
            || !(3..=18000).contains(&self.frames) || cw == 0 || ch == 0 { return false; }
        let Some(elapsed) = self.at_ms.checked_sub(self.first_ms) else { return false; };
        let Some((origin_x, origin_y)) = trace_anchor_position(self.anchor) else { return false; };
        let steps = u64::from(self.frames - 1);
        if elapsed < steps || elapsed > steps * 250 { return false; }
        let (dx, dy) = (i64::from(self.dx_px), i64::from(self.dy_px));
        if dx % cw != 0 || dy % ch != 0 { return false; }
        let (x, y) = (dx / cw, dy / ch);
        (2..=10).contains(&(i64::from(origin_x) + x)) && (2..=10).contains(&(i64::from(origin_y) + y))
            && x.unsigned_abs() <= steps * 2 && y.unsigned_abs() <= steps * 2
    }
}

pub struct FeatureFrame {
    pub feature: FrameFeature,
    pub candidate_change: bool,
    pub preview: Option<MaskedPreview>,
    /// Local review only. This is deliberately outside the serialized FrameFeature.
    pub region_cue: Option<RegionCue>,
    /// Local multi-region estimates, separate from the wire feature.
    pub patches: PatchCues,
    /// Local continuous texture estimate, outside the wire feature.
    pub center_trace: Option<CenterTrace>,
}

// The legacy grid and the local cue share the same observation boundary.
struct ScopedObservation {
    scope: RegionScope,
    source: (u32, u32),
    rect: Rect,
    masks: Vec<Rect>,
}

impl ScopedObservation {
    fn matches(&self, scope: RegionScope, source: (u32, u32), rect: Rect, masks: &[Rect]) -> bool {
        self.scope == scope && self.source == source && self.rect == rect && self.masks.as_slice() == masks
    }
}

#[derive(Default)]
pub struct FeatureExtractor {
    previous: Option<[u8; 64]>,
    last_ms: Option<u64>,
    scoped: Option<ScopedObservation>,
    region: region_cue::RegionState,
    // OpenAI-Codex_CenterTraceAN: Once revoked, tracing requires a new extractor.
    trace_blocked: bool,
}

fn displacement(previous: &[u8; 64], current: &[u8; 64], rect: Rect) -> (Option<i32>, Option<i32>) {
    // Compare overlapping grid cells. Flat or ambiguous matches remain unknown.
    let mut best = u32::MAX;
    let mut second = u32::MAX;
    let mut offset = (0i32, 0i32);
    for dy in -1i32..=1 {
        for dx in -1i32..=1 {
            let mut sum = 0u32;
            let mut count = 0u32;
            for y in 0i32..8 {
                for x in 0i32..8 {
                    let px = x - dx;
                    let py = y - dy;
                    if (0..8).contains(&px) && (0..8).contains(&py) {
                        sum += u32::from(current[(y * 8 + x) as usize]
                            .abs_diff(previous[(py * 8 + px) as usize]));
                        count += 1;
                    }
                }
            }
            let score = sum * 100 / count;
            if score < best {
                second = best;
                best = score;
                offset = (dx, dy);
            } else if score < second {
                second = score;
            }
        }
    }
    if second.saturating_sub(best) < 100 || best > 3000 {
        return (None, None);
    }
    let dx = offset.0 * (rect.w / 8) as i32;
    let dy = offset.1 * (rect.h / 8) as i32;
    (Some(dx), Some(dy))
}

impl FeatureExtractor {
    fn clear_observations(&mut self) {
        self.previous = None;
        self.last_ms = None;
        self.scoped = None;
        self.region.clear();
    }

    /// Drop observations and permanently disable tracing for this extractor on revocation.
    pub fn reset_region_cue(&mut self) { self.clear_observations(); self.trace_blocked = true; }

    /// Consume a cropped RGB frame. Masks use source coordinates. Unscoped frames
    /// never produce a region cue. The buffer is masked and never returned.
    pub fn push(&mut self, at_ms: u64, rgb: Vec<u8>, source: (u32, u32),
        rect: Rect, masks: &[Rect], preview: bool) -> Result<FeatureFrame, &'static str>
    {
        self.push_inner(at_ms, rgb, source, rect, masks, preview, None, 4)
    }

    /// The host must supply fresh epochs for the currently authorized clip and
    /// call reset_region_cue on revocation. No scope is inferred from geometry.
    pub fn push_scoped(&mut self, at_ms: u64, rgb: Vec<u8>, source: (u32, u32),
        rect: Rect, masks: &[Rect], preview: bool, scope: RegionScope) -> Result<FeatureFrame, &'static str>
    {
        self.push_scoped_at(at_ms, rgb, source, rect, masks, preview, scope, 4)
    }

    /// Select the initial texture only within the authorized crop. A change ends tracing.
    pub fn push_scoped_at(&mut self, at_ms: u64, rgb: Vec<u8>, source: (u32, u32),
        rect: Rect, masks: &[Rect], preview: bool, scope: RegionScope, anchor: u8) -> Result<FeatureFrame, &'static str>
    {
        if trace_anchor_position(anchor).is_none() {
            self.trace_blocked = true;
            self.clear_observations();
            return Err("invalid_frame");
        }
        self.push_inner(at_ms, rgb, source, rect, masks, preview, Some(scope), anchor)
    }

    fn push_inner(&mut self, at_ms: u64, mut rgb: Vec<u8>, source: (u32, u32),
        rect: Rect, masks: &[Rect], preview: bool, scope: Option<RegionScope>, anchor: u8) -> Result<FeatureFrame, &'static str>
    {
        if preview || scope.is_none() { self.trace_blocked = true; }
        if scope.is_some_and(|s| s.session == 0 || s.authorization == 0) {
            self.trace_blocked = true;
            self.clear_observations();
            return Err("invalid_frame");
        }
        // A boundary also invalidates observations when the new frame is invalid.
        // Never retain or compare an unbounded mask list.
        let same_scope = match (self.scoped.as_ref(), scope) {
            (None, None) => true,
            (Some(old), Some(scope)) => masks.len() <= 64 && old.matches(scope, source, rect, masks),
            _ => false,
        };
        if !same_scope {
            if self.scoped.is_some() { self.trace_blocked = true; }
            self.clear_observations();
        }
        // Bound and validate masks before retaining any of them.
        if source.0 == 0 || source.1 == 0 || u64::from(source.0) * u64::from(source.1) > MAX_PIXELS
            || !rect.valid_for(source.0, source.1) || masks.len() > 64
            || masks.iter().any(|m| !m.valid_for(source.0, source.1))
        {
            self.trace_blocked = true;
            self.region.clear();
            return Err("invalid_frame");
        }
        let expected = u64::from(rect.w) * u64::from(rect.h) * 3;
        if expected != rgb.len() as u64 {
            self.trace_blocked = true;
            self.region.clear();
            return Err("invalid_frame");
        }
        // Save the new scope only after all frame and mask validation succeeds.
        if !same_scope {
            if let Some(scope) = scope {
                self.scoped = Some(ScopedObservation { scope, source, rect, masks: masks.to_vec() });
            }
        }
        if self.last_ms.is_some_and(|last| at_ms < last) {
            self.trace_blocked = true;
            self.region.clear();
            return Err("invalid_frame");
        }
        let mut region_grid = scope.and_then(|s| region_cue::GridBuilder::new(rect, s));
        for mask in masks {
            let left = rect.x.max(mask.x);
            let top = rect.y.max(mask.y);
            let right = (rect.x + rect.w).min(mask.x + mask.w);
            let bottom = (rect.y + rect.h).min(mask.y + mask.h);
            if left >= right || top >= bottom { continue; }
            for y in top..bottom {
                let start = (((y - rect.y) as usize * rect.w as usize) + (left - rect.x) as usize) * 3;
                let end = start + (right - left) as usize * 3;
                rgb[start..end].fill(0);
            }
        }
        let mut sums = [0u64; 64];
        let mut counts = [0u64; 64];
        for y in 0..rect.h {
            for x in 0..rect.w {
                let i = ((y as usize * rect.w as usize) + x as usize) * 3;
                let cell = ((u64::from(y) * 8 / u64::from(rect.h)) * 8
                    + u64::from(x) * 8 / u64::from(rect.w)) as usize;
                let pixel_luma = (u64::from(rgb[i]) * 77 + u64::from(rgb[i + 1]) * 150
                    + u64::from(rgb[i + 2]) * 29) >> 8;
                sums[cell] += pixel_luma;
                counts[cell] += 1;
                if let Some(grid) = region_grid.as_mut() { grid.add(x, y, pixel_luma as u8); }
            }
        }
        let mut luma = [0u8; 64];
        for i in 0..64 {
            if counts[i] != 0 { luma[i] = (sums[i] / counts[i]) as u8; }
        }
        let (change_milli, dx, dy) = if let Some(previous) = self.previous.as_ref() {
            let sum: u32 = luma.iter().zip(previous).map(|(a, b)| u32::from(a.abs_diff(*b))).sum();
            let change = (u64::from(sum) * 1000 / (64 * 255)) as u16;
            let (dx, dy) = displacement(previous, &luma, rect);
            (change, dx, dy)
        } else { (0, None, None) };
        let preview = if preview {
            let scale = rect.w.max(rect.h).max(PREVIEW_EDGE);
            let width = (u64::from(rect.w) * u64::from(PREVIEW_EDGE) / u64::from(scale)).max(1) as u32;
            let height = (u64::from(rect.h) * u64::from(PREVIEW_EDGE) / u64::from(scale)).max(1) as u32;
            let mut pixels = Vec::with_capacity((width * height * 3) as usize);
            for y in 0..height {
                for x in 0..width {
                    let sx = u64::from(x) * u64::from(rect.w) / u64::from(width);
                    let sy = u64::from(y) * u64::from(rect.h) / u64::from(height);
                    let i = ((sy * u64::from(rect.w) + sx) * 3) as usize;
                    pixels.extend_from_slice(&rgb[i..i + 3]);
                }
            }
            Some(MaskedPreview { width, height, rgb: pixels })
        } else { None };
        let (region_cue, patches, center_trace) = match (region_grid, scope) {
            (Some(grid), Some(scope)) => self.region.push(grid, at_ms, source, rect, masks, scope, preview.is_none() && !self.trace_blocked, anchor),
            _ => { self.region.clear(); (None, PatchCues::default(), None) }
        };
        self.previous = Some(luma);
        self.last_ms = Some(at_ms);
        Ok(FeatureFrame { feature: FrameFeature { at_ms, luma, change_milli, dx, dy },
            candidate_change: change_milli >= CHANGE_THRESHOLD, preview, region_cue, patches, center_trace })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn observation_boundaries_reset_legacy_grid_and_time() {
        let rect = Rect { x: 0, y: 0, w: 8, h: 8 };
        let scope = RegionScope { session: 1, authorization: 2 };
        let mask = [Rect { x: 0, y: 0, w: 4, h: 8 }];
        let rgb = |v| vec![v; 8 * 8 * 3];
        let initial = |frame: FeatureFrame| {
            assert_eq!((frame.feature.change_milli, frame.feature.dx, frame.feature.dy), (0, None, None));
            assert!(frame.region_cue.is_none());
        };
        let mut e = FeatureExtractor::default();
        initial(e.push(800, rgb(255), (8, 8), rect, &[], false).unwrap());
        assert_eq!(e.push(850, rgb(0), (8, 8), rect, &[], false).unwrap().feature.change_milli, 1000);
        initial(e.push_scoped(20, rgb(255), (8, 8), rect, &[], false, scope).unwrap());
        assert_eq!(e.push_scoped(30, rgb(0), (8, 8), rect, &[], false, scope).unwrap().feature.change_milli, 1000);
        assert!(e.push_scoped(29, rgb(255), (8, 8), rect, &[], false, scope).is_err());
        initial(e.push_scoped(10, rgb(255), (8, 8), rect, &mask, false, scope).unwrap());
        initial(e.push_scoped(9, rgb(255), (9, 8), rect, &mask, false, scope).unwrap());
        let shifted = Rect { x: 1, w: 7, ..rect };
        initial(e.push_scoped(8, vec![255; 7 * 8 * 3], (9, 8), shifted, &mask, false, scope).unwrap());
        initial(e.push(7, rgb(255), (8, 8), rect, &[], false).unwrap());
        assert_eq!(e.push(8, rgb(0), (8, 8), rect, &[], false).unwrap().feature.change_milli, 1000);
        assert!(e.push(7, rgb(255), (8, 8), rect, &[], false).is_err());
        e.reset_region_cue();
        initial(e.push(1, rgb(255), (8, 8), rect, &[], false).unwrap());
        initial(e.push_scoped(0, rgb(255), (8, 8), rect, &[], false, scope).unwrap());
        let invalid = RegionScope { authorization: 0, ..scope };
        assert!(e.push_scoped(1, rgb(0), (8, 8), rect, &[], false, invalid).is_err());
        initial(e.push_scoped(0, rgb(255), (8, 8), rect, &[], false, scope).unwrap());
        assert_eq!(e.push_scoped(50, rgb(0), (8, 8), rect, &[], false, scope).unwrap().feature.change_milli, 1000);
        assert!(e.push_scoped(60, vec![255; 1], (8, 8), rect, &[], false, scope).is_err());
        assert!(e.push_scoped(49, rgb(0), (8, 8), rect, &[], false, scope).is_err());
        // A rejected frame must not advance time or replace the last valid grid.
        assert_eq!(e.push_scoped(51, rgb(255), (8, 8), rect, &[], false, scope).unwrap().feature.change_milli, 1000);
        let too_many = vec![rect; 65];
        assert!(e.push_scoped(51, rgb(0), (8, 8), rect, &too_many, false, scope).is_err());
        initial(e.push_scoped(0, rgb(0), (8, 8), rect, &[], false, scope).unwrap());
        let other = RegionScope { session: 2, ..scope };
        assert!(e.push_scoped(100, vec![0; 1], (8, 8), rect, &[], false, other).is_err());
        initial(e.push_scoped(0, rgb(255), (8, 8), rect, &[], false, scope).unwrap());
    }


    #[test]
    fn masks_precede_features_and_preview() {
        let rect = Rect { x: 4, y: 4, w: 8, h: 8 };
        let mask = Rect { x: 4, y: 4, w: 4, h: 8 };
        let mut extractor = FeatureExtractor::default();
        let frame = extractor.push(10, vec![255; 8 * 8 * 3], (16, 16), rect, &[mask], true).unwrap();
        assert_eq!(frame.feature.luma[0], 0);
        assert_eq!(frame.feature.luma[7], 255);
        let preview = frame.preview.unwrap();
        assert_eq!(&preview.rgb[..3], &[0, 0, 0]);
        assert_eq!(&preview.rgb[21..24], &[255, 255, 255]);
        assert_eq!((frame.feature.dx, frame.feature.dy), (None, None));
        let next = extractor.push(20, vec![0; 8 * 8 * 3], (16, 16), rect, &[mask], false).unwrap();
        assert!(next.candidate_change && next.feature.change_milli <= 1000);
    }

    #[test]
    fn rejects_invalid_inputs_without_advancing() {
        let rect = Rect { x: 0, y: 0, w: 8, h: 8 };
        let mut extractor = FeatureExtractor::default();
        assert!(extractor.push(20, vec![0; 1], (8, 8), rect, &[], false).is_err());
        assert!(extractor.push(10, vec![0; 192], (8, 8), rect, &[], false).is_ok());
        assert!(extractor.push(9, vec![0; 192], (8, 8), rect, &[], false).is_err());
        let bad = Rect { x: u32::MAX, y: 0, w: 2, h: 1 };
        assert!(extractor.push(11, vec![0; 192], (8, 8), rect, &[bad], false).is_err());
    }

    #[test]
    fn stored_shape_contains_only_numeric_features() {
        let frame = FrameFeature { at_ms: 12, luma: [7; 64], change_milli: 5, dx: None, dy: None };
        let json = serde_json::to_value(&frame).unwrap();
        assert_eq!(json.as_object().unwrap().len(), 5);
        assert_eq!(json["luma"].as_array().unwrap().len(), 64);
        assert!(frame.valid());
        assert!(!FrameFeature { dx: Some(1), ..frame }.valid());
        let mut invalid = json;
        invalid["change_milli"] = serde_json::json!(1001);
        assert!(serde_json::from_value::<FrameFeature>(invalid).is_err());
    }
}
