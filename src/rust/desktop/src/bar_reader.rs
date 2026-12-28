// OpenAI-Codex_BarReader
// Image-free calibration for an explicitly selected, masked progress bar.
// Coordinates are half-open [x, y, width, height] in the supplied RGB preview.

type Rgb = [u8; 3];
type Rect = [u32; 4];

const MAX_MASKS: usize = 64;
const MAX_REGION_PIXELS: u32 = 65_536;
const COLOR_DISTANCE: f64 = 40.0;
const ANCHOR_DISTANCE: f64 = 80.0;
const DISTANCE_MARGIN: f64 = 30.0;
const MAX_AMBIGUOUS_RUN: usize = 2;

#[derive(Clone, Copy)]
struct Calibration {
    rect: Rect,
    image_size: (u32, u32),
    direction: u8,
    fill: Rgb,
    background: Rgb,
}

/// Stores only confirmed color anchors and geometry, never preview pixels.
#[derive(Default)]
pub struct BarReader {
    calibration: Option<Calibration>,
}

fn bounds(rect: Rect, width: u32, height: u32) -> Result<(u32, u32), &'static str> {
    let [x, y, w, h] = rect;
    let right = x.checked_add(w).ok_or("invalid_region")?;
    let bottom = y.checked_add(h).ok_or("invalid_region")?;
    if w == 0 || h == 0 || right > width || bottom > height {
        return Err("invalid_region");
    }
    Ok((right, bottom))
}

fn geometry(
    rgb: &[u8], width: u32, height: u32, rect: Rect, masks: &[Rect], direction: u8,
) -> Result<(usize, usize), &'static str> {
    if !(1..=960).contains(&width) || !(1..=540).contains(&height) {
        return Err("invalid_image");
    }
    let bytes = width.checked_mul(height).and_then(|n| n.checked_mul(3))
        .ok_or("invalid_image")?;
    if rgb.len() != bytes as usize {
        return Err("invalid_image");
    }
    let (right, bottom) = bounds(rect, width, height)?;
    if masks.len() > MAX_MASKS {
        return Err("invalid_masks");
    }
    for &mask in masks {
        let (mr, mb) = bounds(mask, width, height).map_err(|_| "invalid_masks")?;
        if rect[0] < mr && mask[0] < right && rect[1] < mb && mask[1] < bottom {
            return Err("mask_intersection");
        }
    }
    let (axis, short) = match direction {
        0 | 1 => (rect[2], rect[3]),
        2 | 3 => (rect[3], rect[2]),
        _ => return Err("invalid_direction"),
    };
    if !(24..=2048).contains(&axis) || !(4..=128).contains(&short)
        || axis < short * 3 || axis.checked_mul(short).ok_or("invalid_region")? > MAX_REGION_PIXELS
    {
        return Err("invalid_region");
    }
    Ok((axis as usize, short as usize))
}

// Position runs from the confirmed fill end toward the background end.
fn pixel(
    rgb: &[u8], width: u32, rect: Rect, direction: u8, position: usize, line: usize,
) -> Rgb {
    let [x, y, w, h] = rect;
    let (dx, dy) = match direction {
        0 => (position as u32, line as u32),
        1 => (w - 1 - position as u32, line as u32),
        2 => (line as u32, position as u32),
        _ => (line as u32, h - 1 - position as u32),
    };
    // Geometry is checked before any pixel access.
    let offset = (((y + dy) * width + x + dx) * 3) as usize;
    [rgb[offset], rgb[offset + 1], rgb[offset + 2]]
}

fn distance(a: Rgb, b: Rgb) -> f64 {
    let mut sum = 0u32;
    for i in 0..3 {
        let d = i32::from(a[i]) - i32::from(b[i]);
        sum += (d * d) as u32;
    }
    f64::from(sum).sqrt()
}

fn median_color(pixels: &[Rgb]) -> Rgb {
    let mut result = [0; 3];
    for channel in 0..3 {
        let mut values: Vec<u8> = pixels.iter().map(|p| p[channel]).collect();
        values.sort_unstable();
        let middle = values.len() / 2;
        result[channel] = if values.len() % 2 == 1 {
            values[middle]
        } else {
            let sum = u16::from(values[middle - 1]) + u16::from(values[middle]);
            // Match round-to-even for half-integral channel medians.
            let lower = sum / 2;
            (lower + (sum % 2 == 1 && lower % 2 == 1) as u16) as u8
        };
    }
    result
}

// 0 = background, 1 = fill, 2 = ambiguous.
fn classify(p: Rgb, fill: Rgb, background: Rgb) -> u8 {
    let f = distance(p, fill);
    let b = distance(p, background);
    if f <= COLOR_DISTANCE && b - f >= DISTANCE_MARGIN {
        1
    } else if b <= COLOR_DISTANCE && f - b >= DISTANCE_MARGIN {
        0
    } else {
        2
    }
}

fn scan_line(states: &[u8]) -> Result<Option<usize>, &'static str> {
    if states.iter().all(|&s| s == 1) {
        return Ok(Some(states.len()));
    }
    if states.iter().all(|&s| s == 0) {
        return Ok(Some(0));
    }
    let mut background_seen = false;
    for &state in states {
        if state == 0 {
            background_seen = true;
        } else if state == 1 && background_seen {
            return Err("non_monotone_or_reversed");
        }
    }
    let Some(first) = states.iter().position(|&s| s != 1) else {
        return Ok(None);
    };
    if first == 0 {
        return Ok(None);
    }
    let mut next = first;
    while next < states.len() && states[next] == 2 {
        next += 1;
    }
    if next - first > MAX_AMBIGUOUS_RUN || states[next..].iter().any(|&s| s != 0) {
        return Ok(None);
    }
    Ok(Some(first))
}

fn measure(
    rgb: &[u8], width: u32, cal: &Calibration, axis: usize, short: usize,
) -> Result<u16, &'static str> {
    let mut clear = 0usize;
    let mut boundaries = Vec::with_capacity(short);
    let mut states = Vec::with_capacity(axis);
    for line in 0..short {
        states.clear();
        for position in 0..axis {
            let state = classify(pixel(rgb, width, cal.rect, cal.direction, position, line),
                cal.fill, cal.background);
            clear += (state != 2) as usize;
            states.push(state);
        }
        if let Some(boundary) = scan_line(&states)? {
            boundaries.push(boundary);
        }
    }
    if clear * 100 < axis * short * 95 {
        return Err("insufficient_clear_pixels");
    }
    if boundaries.is_empty() || boundaries.len() * 100 < short * 90 {
        return Err("inconsistent_scanlines");
    }
    boundaries.sort_unstable();
    let spread = boundaries[boundaries.len() - 1] - boundaries[0];
    if spread > ((axis + 99) / 100).clamp(1, 8) {
        return Err("boundary_spread_exceeded");
    }
    let filled = boundaries[(boundaries.len() - 1) / 2];
    if (filled == 0 || filled == axis)
        && (boundaries.len() != short || boundaries.iter().any(|&n| n != filled))
    {
        return Err("endpoint_contradiction");
    }
    Ok(((filled * 1000 + axis / 2) / axis) as u16)
}

impl BarReader {
    /// Confirm the fill/background roles on a partially filled bar.
    /// A failed calibration invalidates any previous calibration.
    pub fn calibrate(
        &mut self, rgb: &[u8], width: u32, height: u32, rect: [u32; 4],
        masks: &[[u32; 4]], direction: u8, roles_confirmed: bool,
    ) -> Result<u16, &'static str> {
        self.reset();
        let (axis, short) = geometry(rgb, width, height, rect, masks, direction)?;
        if !roles_confirmed {
            return Err("color_roles_not_confirmed");
        }
        let endpoint = (axis + 7) / 8;
        let mut start = Vec::with_capacity(endpoint * short);
        let mut end = Vec::with_capacity(endpoint * short);
        for line in 0..short {
            for position in 0..endpoint {
                start.push(pixel(rgb, width, rect, direction, position, line));
                end.push(pixel(rgb, width, rect, direction, axis - endpoint + position, line));
            }
        }
        let fill = median_color(&start);
        let background = median_color(&end);
        let contrast = distance(fill, background);
        if contrast < 40.0 {
            return Err("calibration_needs_two_visible_colors");
        }
        if contrast < ANCHOR_DISTANCE {
            return Err("calibration_contrast_below_minimum");
        }
        let start_clear = start.iter().filter(|&&p| distance(p, fill) <= COLOR_DISTANCE).count();
        let end_clear = end.iter().filter(|&&p| distance(p, background) <= COLOR_DISTANCE).count();
        if start_clear * 100 < start.len() * 95 || end_clear * 100 < end.len() * 95 {
            return Err("calibration_endpoint_not_flat");
        }
        let cal = Calibration { rect, image_size: (width, height), direction, fill, background };
        let value = measure(rgb, width, &cal, axis, short)?;
        // A fully empty or full bar cannot establish both color roles.
        if value == 0 || value == 1000 {
            return Err("calibration_requires_partial_fill");
        }
        self.calibration = Some(cal);
        Ok(value)
    }

    /// Read only the calibrated rectangle. Ambiguous or changed input is refused.
    pub fn read(
        &self, rgb: &[u8], width: u32, height: u32, masks: &[[u32; 4]],
    ) -> Result<u16, &'static str> {
        let cal = self.calibration.as_ref().ok_or("not_calibrated")?;
        if cal.image_size != (width, height) {
            return Err("image_size_changed");
        }
        let (axis, short) = geometry(rgb, width, height, cal.rect, masks, cal.direction)?;
        measure(rgb, width, cal, axis, short)
    }

    pub fn reset(&mut self) {
        self.calibration = None;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    // Construct independent horizontal/vertical fixtures with a visible boundary.
    fn fixture(direction: u8, filled: usize) -> (Vec<u8>, u32, u32, Rect) {
        let (w, h) = if direction < 2 { (40, 8) } else { (8, 40) };
        let mut image = vec![0u8; (w * h * 3) as usize];
        for y in 0..h {
            for x in 0..w {
                let pos = match direction {
                    0 => x,
                    1 => w - 1 - x,
                    2 => y,
                    _ => h - 1 - y,
                };
                let color = if (pos as usize) < filled { [240, 32, 16] } else { [8, 16, 32] };
                let offset = ((y * w + x) * 3) as usize;
                image[offset..offset + 3].copy_from_slice(&color);
            }
        }
        (image, w, h, [0, 0, w, h])
    }

    #[test]
    fn four_directions_and_endpoints() {
        for direction in 0..4 {
            let (image, w, h, rect) = fixture(direction, 20);
            let mut reader = BarReader::default();
            assert_eq!(reader.calibrate(&image, w, h, rect, &[], direction, true), Ok(500));
            for (filled, expected) in [(0, 0), (10, 250), (30, 750), (40, 1000)] {
                let (frame, _, _, _) = fixture(direction, filled);
                assert_eq!(reader.read(&frame, w, h, &[]), Ok(expected));
            }
            reader.reset();
            assert_eq!(reader.read(&image, w, h, &[]), Err("not_calibrated"));
        }
    }

    #[test]
    fn rejects_invalid_geometry_and_confirmation_without_stale_calibration() {
        let (image, w, h, rect) = fixture(0, 20);
        let mut reader = BarReader::default();
        assert_eq!(reader.calibrate(&image, w, h, rect, &[], 0, true), Ok(500));
        assert_eq!(reader.calibrate(&image, w, h, rect, &[], 0, false),
            Err("color_roles_not_confirmed"));
        assert_eq!(reader.read(&image, w, h, &[]), Err("not_calibrated"));
        assert_eq!(reader.calibrate(&image, w, h, [u32::MAX, 0, 2, 4], &[], 0, true),
            Err("invalid_region"));
        assert_eq!(reader.calibrate(&image, w, h, rect, &[[0, 0, 1, 1]], 0, true),
            Err("mask_intersection"));
        assert_eq!(reader.calibrate(&image[..image.len() - 1], w, h, rect, &[], 0, true),
            Err("invalid_image"));
        assert_eq!(reader.calibrate(&image, w, h, rect, &[], 4, true), Err("invalid_direction"));
        assert_eq!(reader.calibrate(&image, w, h, rect, &[[0, 0, 1, 1]; 65], 0, true),
            Err("invalid_masks"));
    }

    #[test]
    fn refuses_unseparated_and_non_monotone_pixels() {
        let (mut image, w, h, rect) = fixture(0, 20);
        let mut reader = BarReader::default();
        let flat = vec![0; image.len()];
        assert_eq!(reader.calibrate(&flat, w, h, rect, &[], 0, true),
            Err("calibration_needs_two_visible_colors"));
        assert_eq!(reader.calibrate(&image, w, h, rect, &[], 0, true), Ok(500));
        // A fill pixel after background on one scanline is contradictory.
        let offset = (25 * 3) as usize;
        image[offset..offset + 3].copy_from_slice(&[240, 32, 16]);
        assert_eq!(reader.read(&image, w, h, &[]), Err("non_monotone_or_reversed"));
    }

    #[test]
    fn refuses_ambiguous_or_inconsistent_rows() {
        let (image, w, h, rect) = fixture(0, 20);
        let mut reader = BarReader::default();
        assert_eq!(reader.calibrate(&image, w, h, rect, &[], 0, true), Ok(500));
        let mut ambiguous = image.clone();
        for p in ambiguous.chunks_exact_mut(3) {
            p.copy_from_slice(&[0, 255, 0]);
        }
        assert_eq!(reader.read(&ambiguous, w, h, &[]), Err("insufficient_clear_pixels"));
        let mut uneven = image.clone();
        for x in 20..25 {
            uneven[x * 3..x * 3 + 3].copy_from_slice(&[240, 32, 16]);
        }
        assert_eq!(reader.read(&uneven, w, h, &[]), Err("boundary_spread_exceeded"));
        assert_eq!(reader.read(&image, w, h, &[[39, 7, 2, 1]]), Err("invalid_masks"));
    }
}
