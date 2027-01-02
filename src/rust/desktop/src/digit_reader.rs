//! Bounded, explicitly taught fixed-width digit strips for an authorized RGB preview.
//! OpenAI-Codex_DigitReader
//! OpenAI-Codex_main_regression
//!
//! Rectangles are [x, y, width, height], with half-open right and bottom edges.
//! Pixels are borrowed only during the call. This module performs no I/O and
//! never guesses an unreadable cell. Frame IDs must increase after each teach.

const MAX_WIDTH: u32 = 960;
const MAX_HEIGHT: u32 = 540;
const MAX_MASKS: usize = 64;
const MAX_FRAMES: usize = 128;
const MAX_FEATURES: usize = MAX_FRAMES * 8;
const MAX_REGION_PIXELS: u32 = 131_072;
const MIN_CONTRAST: u8 = 32;
const MAX_MATCH_DISTANCE: u32 = 8;
const MIN_CONFLICT_MARGIN: u32 = 6;
const MAX_SAME_FRAME_VARIATION: u32 = 48;
const FEATURE_WIDTH: usize = 16;
const FEATURE_HEIGHT: usize = 24;

#[derive(Clone, PartialEq, Eq)]
struct Settings {
    width: u32,
    height: u32,
    rect: [u32; 4],
    masks: Vec<[u32; 4]>,
    count: usize,
}

#[derive(Clone)]
struct Feature {
    bits: [u8; FEATURE_WIDTH * FEATURE_HEIGHT / 8],
    aspect_milli: u32,
}

struct Sample {
    feature: Feature,
    frame_id: u64,
}

/// In-memory, bounded shapes and confirmed labels for one fixed strip.
/// Reset before changing the frame dimensions, selection, or masks.
#[derive(Default)]
pub struct DigitReader {
    settings: Option<Settings>,
    last_frame_id: u64,
    confirmed_frames: usize,
    feature_count: usize,
    samples: [Vec<Sample>; 10],
}

impl DigitReader {
    /// Teach only an explicitly confirmed, complete left-to-right label.
    /// Each confirmation must have a new positive frame ID.
    pub fn teach(
        &mut self,
        rgb: &[u8],
        width: u32,
        height: u32,
        rect: [u32; 4],
        masks: &[[u32; 4]],
        digits: &str,
        confirmed: bool,
        frame_id: u64,
    ) -> Result<(), &'static str> {
        if !confirmed {
            return Err("confirmation");
        }
        if !(1..=8).contains(&digits.len()) || !digits.bytes().all(|b| b.is_ascii_digit()) {
            return Err("digits");
        }
        let settings = validate(rgb, width, height, rect, masks, digits.len())?;
        self.check_current(&settings, frame_id)?;
        if self.confirmed_frames >= MAX_FRAMES {
            return Err("limit");
        }

        // Prepare every feature before changing state. Repeated labels in one
        // frame contribute only one sample and cannot provide two-frame support.
        let mut labels: [Option<Feature>; 10] = std::array::from_fn(|_| None);
        for (cell, label) in digits.bytes().enumerate() {
            let feature = cell_feature(rgb, &settings, cell)?.ok_or("image")?;
            let slot = &mut labels[(label - b'0') as usize];
            if let Some(previous) = slot {
                if distance(previous, &feature) > MAX_SAME_FRAME_VARIATION {
                    return Err("digits");
                }
            } else {
                *slot = Some(feature);
            }
        }
        let added = labels.iter().filter(|item| item.is_some()).count();
        if self.feature_count + added > MAX_FEATURES {
            return Err("limit");
        }
        for (index, feature) in labels.into_iter().enumerate() {
            if let Some(feature) = feature {
                self.samples[index].push(Sample { feature, frame_id });
            }
        }
        self.settings = Some(settings);
        self.last_frame_id = frame_id;
        self.confirmed_frames += 1;
        self.feature_count += added;
        Ok(())
    }

    /// Read a newer frame using the taught geometry. Unknown or conflicting
    /// cells refuse the entire reading. Valid reads advance the frame high-water
    /// mark without adding samples.
    pub fn read(
        &mut self,
        rgb: &[u8],
        width: u32,
        height: u32,
        masks: &[[u32; 4]],
        frame_id: u64,
    ) -> Result<String, &'static str> {
        let taught = self.settings.as_ref().ok_or("unknown")?;
        let settings = validate(rgb, width, height, taught.rect, masks, taught.count)?;
        self.check_current(&settings, frame_id)?;
        let mut result = String::with_capacity(settings.count);
        let mut unknown = false;
        let mut conflict = false;
        for cell in 0..settings.count {
            match cell_feature(rgb, &settings, cell)? {
                Some(feature) => match self.classify(&feature) {
                    Ok(digit) => result.push(digit),
                    Err("conflict") => conflict = true,
                    Err(_) => unknown = true,
                },
                None => unknown = true,
            }
        }
        self.last_frame_id = frame_id;
        if conflict {
            Err("conflict")
        } else if unknown {
            Err("unknown")
        } else {
            Ok(result)
        }
    }

    /// Discard the confirmed shapes and all associated geometry and IDs.
    pub fn reset(&mut self) {
        *self = Self::default();
    }

    fn check_current(&self, settings: &Settings, frame_id: u64) -> Result<(), &'static str> {
        if frame_id == 0 || frame_id <= self.last_frame_id {
            return Err("frame");
        }
        if self.settings.as_ref().is_some_and(|old| old != settings) {
            return Err("settings");
        }
        Ok(())
    }

    fn classify(&self, feature: &Feature) -> Result<char, &'static str> {
        let mut candidates: Vec<(u32, usize, usize)> = Vec::with_capacity(10);
        for (digit, samples) in self.samples.iter().enumerate() {
            if samples.is_empty() {
                continue;
            }
            let best = samples.iter().map(|s| distance(feature, &s.feature)).min().unwrap();
            // One sample per digit per confirmed frame.
            let support = samples.iter().filter(|s| distance(feature, &s.feature) <= MAX_MATCH_DISTANCE).count();
            candidates.push((best, digit, support));
        }
        candidates.sort_unstable();
        let Some(&(best, digit, support)) = candidates.first() else {
            return Err("unknown");
        };
        if best > MAX_MATCH_DISTANCE {
            return Err("unknown");
        }
        if candidates.get(1).is_some_and(|&(next, _, _)| {
            next <= MAX_MATCH_DISTANCE && next <= best + MIN_CONFLICT_MARGIN
        }) {
            return Err("conflict");
        }
        if support < 2 {
            return Err("unknown");
        }
        Ok((b'0' + digit as u8) as char)
    }
}

fn bounds(rect: [u32; 4], width: u32, height: u32) -> Option<(u32, u32)> {
    let [x, y, w, h] = rect;
    let right = x.checked_add(w)?;
    let bottom = y.checked_add(h)?;
    (w > 0 && h > 0 && right <= width && bottom <= height).then_some((right, bottom))
}

fn validate(
    rgb: &[u8], width: u32, height: u32, rect: [u32; 4], masks: &[[u32; 4]], count: usize,
) -> Result<Settings, &'static str> {
    if !(1..=MAX_WIDTH).contains(&width) || !(1..=MAX_HEIGHT).contains(&height)
        || rgb.len() != width as usize * height as usize * 3
    {
        return Err("image");
    }
    let (right, bottom) = bounds(rect, width, height).ok_or("region")?;
    let [x, y, w, h] = rect;
    if !(1..=8).contains(&count) || w as usize % count != 0
        || !(8..=128).contains(&(w as usize / count)) || !(8..=128).contains(&h)
        || w * h > MAX_REGION_PIXELS
    {
        return Err("region");
    }
    if masks.len() > MAX_MASKS {
        return Err("masked");
    }
    for &mask in masks {
        let (mr, mb) = bounds(mask, width, height).ok_or("masked")?;
        if x < mr && mask[0] < right && y < mb && mask[1] < bottom {
            return Err("masked");
        }
    }
    let mut checked_masks = masks.to_vec();
    checked_masks.sort_unstable();
    checked_masks.dedup();
    Ok(Settings { width, height, rect, masks: checked_masks, count })
}

fn cell_feature(rgb: &[u8], settings: &Settings, cell: usize) -> Result<Option<Feature>, &'static str> {
    let [x, y, w, h] = settings.rect;
    let cw = w as usize / settings.count;
    let h = h as usize;
    let x = x as usize + cell * cw;
    let y = y as usize;
    let mut gray = Vec::with_capacity(cw * h);
    for row in y..y + h {
        for col in x..x + cw {
            let i = (row * settings.width as usize + col) * 3;
            // Integer RGB-to-luminance conversion, matching the legacy weights.
            let value = (19595 * rgb[i] as u32 + 38470 * rgb[i + 1] as u32
                + 7471 * rgb[i + 2] as u32 + 32768) >> 16;
            gray.push(value as u8);
        }
    }
    let low = *gray.iter().min().ok_or("image")?;
    let high = *gray.iter().max().ok_or("image")?;
    let span = high - low;
    if span < MIN_CONTRAST {
        return Ok(None);
    }
    let dark = |v: u8| ((v - low) as u32 * 255 / span as u32) < 128;
    let dark_count = gray.iter().filter(|&&v| dark(v)).count();
    let total = gray.len();
    if dark_count * 2 == total {
        return Ok(None);
    }
    let dark_foreground = dark_count < total - dark_count;
    let foreground_count = if dark_foreground { dark_count } else { total - dark_count };
    if foreground_count * 100 < total * 2 || foreground_count * 100 > total * 72 {
        return Ok(None);
    }
    let mut left = cw;
    let mut top = h;
    let mut right = 0;
    let mut bottom = 0;
    let foreground = |v: u8| dark(v) == dark_foreground;
    for (i, &value) in gray.iter().enumerate() {
        if foreground(value) {
            let col = i % cw;
            let row = i / cw;
            left = left.min(col);
            top = top.min(row);
            right = right.max(col + 1);
            bottom = bottom.max(row + 1);
        }
    }
    if left >= right || top >= bottom {
        return Ok(None);
    }
    let bw = right - left;
    let bh = bottom - top;
    let scale = (12.0 / bw as f64).min(20.0 / bh as f64);
    let out_w = ((bw as f64 * scale).round_ties_even() as usize).clamp(1, 12);
    let out_h = ((bh as f64 * scale).round_ties_even() as usize).clamp(1, 20);
    let mut horizontal = vec![0u8; out_w * bh];
    for row in 0..bh {
        for col in 0..out_w {
            horizontal[row * out_w + col] = lanczos(bw, out_w, col, |i| {
                if foreground(gray[(top + row) * cw + left + i]) { 255 } else { 0 }
            });
        }
    }
    let mut bits = [0u8; FEATURE_WIDTH * FEATURE_HEIGHT / 8];
    let ox = (FEATURE_WIDTH - out_w) / 2;
    let oy = (FEATURE_HEIGHT - out_h) / 2;
    for row in 0..out_h {
        for col in 0..out_w {
            if lanczos(bh, out_h, row, |i| horizontal[i * out_w + col]) >= 128 {
                let i = (oy + row) * FEATURE_WIDTH + ox + col;
                bits[i / 8] |= 1 << (7 - i % 8);
            }
        }
    }
    Ok(Some(Feature { bits, aspect_milli: (bw as f64 * 1000.0 / bh as f64).round_ties_even() as u32 }))
}

// Separable, bounded Lanczos-3 resampling of the cropped binary foreground.
fn lanczos(input: usize, output: usize, position: usize, sample: impl Fn(usize) -> u8) -> u8 {
    if input == output {
        return sample(position);
    }
    let ratio = input as f64 / output as f64;
    let filter_scale = ratio.max(1.0);
    let center = (position as f64 + 0.5) * ratio;
    let mut value = 0.0;
    let mut weight = 0.0;
    let first = ((center - 3.0 * filter_scale).floor() as isize).max(0) as usize;
    let end = ((center + 3.0 * filter_scale).ceil() as usize).min(input);
    for i in first..end {
        let x = (i as f64 + 0.5 - center) / filter_scale;
        let w = if x == 0.0 { 1.0 } else if x.abs() >= 3.0 { 0.0 } else {
            let p = std::f64::consts::PI * x;
            (p.sin() / p) * ((p / 3.0).sin() / (p / 3.0))
        };
        value += w * sample(i) as f64;
        weight += w;
    }
    if weight.abs() < f64::EPSILON { 0 } else { (value / weight).round().clamp(0.0, 255.0) as u8 }
}

fn distance(a: &Feature, b: &Feature) -> u32 {
    let pixels: u32 = a.bits.iter().zip(b.bits.iter()).map(|(x, y)| (x ^ y).count_ones()).sum();
    pixels + (a.aspect_milli.abs_diff(b.aspect_milli) / 40).min(32)
}

#[cfg(test)]
mod tests {
    use super::*;

    // Synthetic high-contrast cells, never captured or persisted.
    fn image() -> Vec<u8> {
        let mut rgb = vec![255; 32 * 24 * 3];
        for y in 3..21 {
            for x in 2..14 {
                let first = x == 2 || x == 13 || y == 3 || y == 20;
                let second = x == 7 || (y == 20 && x >= 4 && x <= 10);
                for (col, ink) in [(x, first), (x + 16, second)] {
                    if ink {
                        let i = (y * 32 + col) * 3;
                        rgb[i..i + 3].fill(0);
                    }
                }
            }
        }
        rgb
    }

    #[test]
    fn requires_confirmation_distinct_frames_and_preserves_zeroes() {
        let rgb = image();
        let rect = [0, 0, 32, 24];
        let mut reader = DigitReader::default();
        assert_eq!(reader.teach(&rgb, 32, 24, rect, &[], "01", false, 1), Err("confirmation"));
        reader.teach(&rgb, 32, 24, rect, &[], "01", true, 1).unwrap();
        assert_eq!(reader.read(&rgb, 32, 24, &[], 2), Err("unknown"));
        assert_eq!(reader.teach(&rgb, 32, 24, rect, &[], "01", true, 1), Err("frame"));
        reader.teach(&rgb, 32, 24, rect, &[], "01", true, 3).unwrap();
        assert_eq!(reader.read(&rgb, 32, 24, &[], 4), Ok("01".to_string()));
        assert_eq!(reader.read(&rgb, 32, 24, &[], 3), Err("frame"));
        reader.reset();
        assert_eq!(reader.read(&rgb, 32, 24, &[], 4), Err("unknown"));
    }

    #[test]
    fn repeated_digits_in_one_frame_do_not_count_as_independent_confirmations() {
        let mut rgb = image();
        for row in rgb.chunks_exact_mut(32 * 3) {
            row.copy_within(..16 * 3, 16 * 3);
        }
        let rect = [0, 0, 32, 24];
        let mut reader = DigitReader::default();
        reader.teach(&rgb, 32, 24, rect, &[], "00", true, 17).unwrap();
        assert_eq!(reader.read(&rgb, 32, 24, &[], 18), Err("unknown"));
        reader.teach(&rgb, 32, 24, rect, &[], "00", true, 19).unwrap();
        let frames: Vec<_> = reader.samples[0].iter().map(|sample| sample.frame_id).collect();
        assert_eq!(frames, [17, 19]);
        assert_eq!(reader.read(&rgb, 32, 24, &[], 20), Ok("00".to_string()));
    }

    #[test]
    fn rejects_conflicts_and_low_contrast_without_partial_teaching() {
        let rgb = image();
        let mut reader = DigitReader::default();
        let rect = [0, 0, 32, 24];
        let flat = vec![120; rgb.len()];
        assert_eq!(reader.teach(&flat, 32, 24, rect, &[], "01", true, 1), Err("image"));
        assert!(reader.settings.is_none());
        reader.teach(&rgb, 32, 24, rect, &[], "00", true, 1).unwrap_err();
        assert!(reader.settings.is_none());
        reader.teach(&rgb, 32, 24, rect, &[], "01", true, 1).unwrap();
        reader.teach(&rgb, 32, 24, rect, &[], "10", true, 2).unwrap();
        assert_eq!(reader.read(&rgb, 32, 24, &[], 3), Err("conflict"));
        assert_eq!(reader.read(&flat, 32, 24, &[], 4), Err("unknown"));
    }

    #[test]
    fn rejects_invalid_geometry_masks_and_changed_settings() {
        let rgb = image();
        let mut reader = DigitReader::default();
        let rect = [0, 0, 32, 24];
        assert_eq!(reader.teach(&rgb[..5], 32, 24, rect, &[], "01", true, 1), Err("image"));
        assert_eq!(reader.teach(&rgb, 32, 24, [u32::MAX, 0, 2, 8], &[], "0", true, 1), Err("region"));
        assert_eq!(reader.teach(&rgb, 32, 24, rect, &[[1, 1, 1, 1]], "01", true, 1), Err("masked"));
        assert_eq!(reader.teach(&rgb, 32, 24, rect, &[[0, 0, 1, 1]; 65], "01", true, 1), Err("masked"));
        assert_eq!(reader.teach(&rgb, 32, 24, rect, &[], "0a", true, 1), Err("digits"));
        reader.teach(&rgb, 32, 24, rect, &[], "01", true, 1).unwrap();
        assert_eq!(reader.teach(&rgb, 32, 24, [0, 0, 16, 24], &[], "0", true, 2), Err("settings"));
        assert_eq!(reader.read(&rgb, 32, 24, &[], 1), Err("frame"));
    }

    #[test]
    fn bounded_confirmations_leave_existing_samples_intact() {
        let rgb = image();
        let mut reader = DigitReader::default();
        for frame in 1..=MAX_FRAMES as u64 {
            reader.teach(&rgb, 32, 24, [0, 0, 32, 24], &[], "01", true, frame).unwrap();
        }
        assert_eq!(reader.teach(&rgb, 32, 24, [0, 0, 32, 24], &[], "01", true, 129), Err("limit"));
        assert_eq!(reader.feature_count, MAX_FRAMES * 2);
        assert_eq!(reader.read(&rgb, 32, 24, &[], 129), Ok("01".to_string()));
    }
}
