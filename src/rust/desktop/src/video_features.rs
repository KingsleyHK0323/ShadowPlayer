//! Masked, bounded video features. No source pixels are serialized.
//! OpenAI-Codex_VideoCore52

use serde::{Deserialize, Serialize};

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

pub struct MaskedPreview {
    pub width: u32,
    pub height: u32,
    pub rgb: Vec<u8>,
}

pub struct FeatureFrame {
    pub feature: FrameFeature,
    pub candidate_change: bool,
    pub preview: Option<MaskedPreview>,
}

#[derive(Default)]
pub struct FeatureExtractor {
    previous: Option<[u8; 64]>,
    last_ms: Option<u64>,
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
    /// Consume a cropped RGB frame. Masks use source coordinates. The buffer is
    /// masked before any reduction or preview is produced and never returned.
    pub fn push(&mut self, at_ms: u64, mut rgb: Vec<u8>, source: (u32, u32),
        rect: Rect, masks: &[Rect], preview: bool) -> Result<FeatureFrame, &'static str>
    {
        if source.0 == 0 || source.1 == 0 || u64::from(source.0) * u64::from(source.1) > MAX_PIXELS
            || !rect.valid_for(source.0, source.1) || masks.len() > 64
            || masks.iter().any(|m| !m.valid_for(source.0, source.1))
            || self.last_ms.is_some_and(|last| at_ms < last)
        { return Err("invalid_frame"); }
        let expected = u64::from(rect.w) * u64::from(rect.h) * 3;
        if expected != rgb.len() as u64 { return Err("invalid_frame"); }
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
                sums[cell] += (u64::from(rgb[i]) * 77 + u64::from(rgb[i + 1]) * 150
                    + u64::from(rgb[i + 2]) * 29) >> 8;
                counts[cell] += 1;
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
        self.previous = Some(luma);
        self.last_ms = Some(at_ms);
        Ok(FeatureFrame { feature: FrameFeature { at_ms, luma, change_milli, dx, dy },
            candidate_change: change_milli >= CHANGE_THRESHOLD, preview })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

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
