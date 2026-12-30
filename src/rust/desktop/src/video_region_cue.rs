//! Bounded, conservative local motion estimates from masked cell averages.
//! OpenAI-Codex_SceneCueZ
//! OpenAI-Codex_AreaCueAI
//! OpenAI-Codex_TraceOriginAZ

use super::{PatchCue, PatchCues, Rect, RegionCue, RegionScope};

const SIDE: usize = 16;
const CELLS: usize = SIDE * SIDE;
const SEARCH: i32 = 2;
const MAX_GAP_MS: u64 = 250;

pub(super) struct GridBuilder {
    sums: [u64; CELLS],
    cell_w: u32,
    cell_h: u32,
    pad_x: u32,
    pad_y: u32,
}

impl GridBuilder {
    pub(super) fn new(rect: Rect, scope: RegionScope) -> Option<Self> {
        if scope.session == 0 || scope.authorization == 0 || rect.w < 64 || rect.h < 64 {
            return None;
        }
        // Center the largest equal-cell grid inside the authorized crop.
        let cell_w = rect.w / SIDE as u32;
        let cell_h = rect.h / SIDE as u32;
        Some(Self { sums: [0; CELLS], cell_w, cell_h,
            pad_x: (rect.w - cell_w * SIDE as u32) / 2,
            pad_y: (rect.h - cell_h * SIDE as u32) / 2 })
    }

    pub(super) fn add(&mut self, x: u32, y: u32, luma: u8) {
        if x < self.pad_x || y < self.pad_y { return; }
        let x = x - self.pad_x;
        let y = y - self.pad_y;
        if x >= self.cell_w * SIDE as u32 || y >= self.cell_h * SIDE as u32 { return; }
        let cell = (y / self.cell_h) as usize * SIDE + (x / self.cell_w) as usize;
        self.sums[cell] += u64::from(luma);
    }

    fn finish(self, rect: Rect, masks: &[Rect]) -> Grid {
        let area = u64::from(self.cell_w) * u64::from(self.cell_h);
        let mut values = [0; CELLS];
        let mut visible = [true; CELLS];
        for i in 0..CELLS {
            values[i] = (self.sums[i] / area) as u8;
            let x = rect.x + self.pad_x + (i % SIDE) as u32 * self.cell_w;
            let y = rect.y + self.pad_y + (i / SIDE) as u32 * self.cell_h;
            // Exclude the entire cell if any of its pixels were masked.
            visible[i] = !masks.iter().any(|m| x < m.x + m.w && m.x < x + self.cell_w
                && y < m.y + m.h && m.y < y + self.cell_h);
        }
        Grid { values, visible, cell_w: self.cell_w, cell_h: self.cell_h }
    }
}

struct Grid {
    values: [u8; CELLS],
    visible: [bool; CELLS],
    cell_w: u32,
    cell_h: u32,
}

impl Grid {
    fn get(&self, x: i32, y: i32) -> Option<u8> {
        if !(0..SIDE as i32).contains(&x) || !(0..SIDE as i32).contains(&y) {
            return None;
        }
        let i = y as usize * SIDE + x as usize;
        self.visible[i].then_some(self.values[i])
    }
}

type Point = (i32, i32);

 // OpenAI-Codex_CenterTraceAN: Keep only the initial texture and bounded coordinates.
 #[derive(Default)]
 enum TraceState {
     #[default]
     Fresh,
     Tracking { anchor: u8, first_ms: u64, last_ms: u64, frames: u32, pos: Point, origin: [u8; 16] },
     Stopped,
 }

 fn patch_values(grid: &Grid, pos: Point) -> Option<[u8; 16]> {
     let mut values = [0; 16];
     for y in 0..4 { for x in 0..4 {
         values[(y * 4 + x) as usize] = grid.get(pos.0 + x, pos.1 + y)?;
     }}
     Some(values)
 }

 fn search_points(pos: Point) -> Vec<Point> {
     (0..4).flat_map(|y| (0..4).map(move |x| (pos.0 + x, pos.1 + y))).collect()
 }

 fn complete_search(grid: &Grid, pos: Point) -> bool {
     (-SEARCH..=SEARCH).all(|dy| (-SEARCH..=SEARCH).all(|dx|
         patch_values(grid, (pos.0 + dx, pos.1 + dy)).is_some()))
 }

 impl TraceState {
     fn stop(&mut self) { *self = Self::Stopped; }

     fn advance(&mut self, old: Option<(&Grid, u64)>, grid: &Grid, at: u64, rect: Rect, anchor: u8)
         -> Option<super::CenterTrace>
     {
         let state = std::mem::replace(self, Self::Stopped);
         match state {
             Self::Fresh => {
                 let pos = super::trace_anchor_position(anchor)?;
                 if !complete_search(grid, pos) || !texture(grid, &search_points(pos)) { return None; }
                 let origin = patch_values(grid, pos)?;
                 *self = Self::Tracking { anchor, first_ms: at, last_ms: at, frames: 1, pos, origin };
                 None
             }
             Self::Tracking { anchor: old_anchor, first_ms, last_ms, frames, pos, origin } => {
                 let (previous, previous_ms) = old?;
                 if anchor != old_anchor || previous_ms != last_ms || !(1..=250).contains(&at.checked_sub(last_ms)?)
                     || frames >= 18000 || !stable_background(previous, grid)
                     || !complete_search(previous, pos) || !complete_search(grid, pos)
                 { return None; }
                 let points = search_points(pos);
                 let (delta, score, light) = best_match(previous, grid, &points)?;
                 if score > 8000 || light.unsigned_abs() > 1000 { return None; }
                 let next = (pos.0 + delta.0, pos.1 + delta.1);
                 if !(2..=10).contains(&next.0) || !(2..=10).contains(&next.1)
                     || !complete_search(grid, next) { return None; }
                 let (reverse, reverse_score, reverse_light) = best_match(grid, previous, &search_points(next))?;
                 if reverse != (-delta.0, -delta.1) || reverse_score > 8000
                     || reverse_light.unsigned_abs() > 1000
                     || !patch_consistent(previous, grid, &points, delta) { return None; }
                 let current = patch_values(grid, next)?;
                 // The initial texture bounds drift even after many individually plausible matches.
                 if current.iter().zip(origin).any(|(a,b)| a.abs_diff(b) > 16)
                     || current.iter().zip(origin).map(|(a,b)| u32::from(a.abs_diff(b))).sum::<u32>() > 80
                 { return None; }
                 let frames = frames.checked_add(1)?;
                 let (origin_x, origin_y) = super::trace_anchor_position(anchor)?;
                 let dx = i64::from(next.0 - origin_x).checked_mul(i64::from(grid.cell_w))?;
                 let dy = i64::from(next.1 - origin_y).checked_mul(i64::from(grid.cell_h))?;
                 let trace = super::CenterTrace { anchor, first_ms, at_ms: at, frames,
                     dx_px: i32::try_from(dx).ok()?, dy_px: i32::try_from(dy).ok()? };
                 if frames >= 3 && !trace.valid_for(rect, at, first_ms) { return None; }
                 *self = Self::Tracking { anchor, first_ms, last_ms: at, frames, pos: next, origin };
                 (frames >= 3).then_some(trace)
             }
             Self::Stopped => None,
         }
     }
 }

type Match = (Point, u32, i32);

fn texture(grid: &Grid, points: &[Point]) -> bool {
    if points.len() < 12 { return false; }
    let Some(sum) = points.iter().try_fold(0i32, |sum, &(x, y)| {
        Some(sum + i32::from(grid.get(x, y)?))
    }) else { return false };
    // A single bright pixel or a flat patch cannot establish a match.
    let spread: i32 = points.iter().map(|&(x, y)| {
        (i32::from(grid.get(x, y).unwrap()) * points.len() as i32 - sum).abs()
    }).sum();
    let n = points.len() as i32;
    let mut below = 0;
    let mut above = 0;
    for &(x, y) in points {
        let d = i32::from(grid.get(x, y).unwrap()) * n - sum;
        if d <= -8 * n { below += 1; }
        if d >= 8 * n { above += 1; }
    }
    spread >= 10 * n * n && below >= 3 && above >= 3
}

fn distance(a: &Grid, b: &Grid, points: &[Point], delta: Point) -> Option<(u32, i32)> {
    let mut absolute = 0u32;
    let mut signed = 0i32;
    for &(x, y) in points {
        let d = i32::from(b.get(x + delta.0, y + delta.1)?) - i32::from(a.get(x, y)?);
        absolute += d.unsigned_abs();
        signed += d;
    }
    let n = points.len() as i32;
    if n == 0 { return None; }
    Some((absolute * 1000 / n as u32, signed * 1000 / n))
}

fn best_match(a: &Grid, b: &Grid, points: &[Point]) -> Option<Match> {
    if !texture(a, points) { return None; }
    let mut best: Option<Match> = None;
    let mut second = u32::MAX;
    for dy in -SEARCH..=SEARCH {
        for dx in -SEARCH..=SEARCH {
            // Missing evidence in any candidate makes uniqueness unprovable.
            let (score, signed) = distance(a, b, points, (dx, dy))?;
            if best.is_none_or(|(_, old, _)| score < old) {
                if let Some((_, old, _)) = best { second = old; }
                best = Some(((dx, dy), score, signed));
            } else if score < second {
                second = score;
            }
        }
    }
    let found = best?;
    if second.saturating_sub(found.1) < 2500 { return None; }
    Some(found)
}

fn estimate(a: &Grid, b: &Grid, elapsed_ms: u64) -> Option<RegionCue> {
    let center: Vec<Point> = (6..10).flat_map(|y| (6..10).map(move |x| (x, y))).collect();
    // Keep the same background support for every offset, including reverse checks.
    let mut background = Vec::new();
    for y in 2..14 {
        for x in 2..14 {
            if (4..12).contains(&x) && (4..12).contains(&y) { continue; }
            let safe = (-SEARCH..=SEARCH).all(|dy| (-SEARCH..=SEARCH).all(|dx|
                a.get(x + dx, y + dy).is_some() && b.get(x + dx, y + dy).is_some()));
            if safe { background.push((x, y)); }
        }
    }
    if background.len() < 48 { return None; }
    let (bg, bg_score, bg_light) = best_match(a, b, &background)?;
    let (back_bg, back_score, back_light) = best_match(b, a, &background)?;
    // Camera motion, scene changes, and systematic lighting shifts are ambiguous.
    if bg != (0, 0) || back_bg != (0, 0) || bg_score > 1000 || back_score > 1000
        || bg_light.unsigned_abs() > 500 || back_light.unsigned_abs() > 500
    { return None; }
    let (delta, score, light) = best_match(a, b, &center)?;
    // A zero grid offset cannot establish motion below the cell resolution.
    if delta == (0, 0) || score > 8000 || light.unsigned_abs() > 1000 { return None; }
    let moved: Vec<Point> = center.iter().map(|&(x, y)| (x + delta.0, y + delta.1)).collect();
    let (reverse, reverse_score, reverse_light) = best_match(b, a, &moved)?;
    if reverse != (-delta.0, -delta.1) || reverse_score > 8000
        || reverse_light.unsigned_abs() > 1000
    { return None; }
    let (fixed_change, _) = distance(a, b, &center, (0, 0))?;
    if fixed_change < 2000 { return None; } // Identical or near-identical patches give no cue.
    let change_milli = (u64::from(fixed_change) / 255).min(1000) as u16;
    Some(RegionCue { dx_px: delta.0 * a.cell_w as i32, dy_px: delta.1 * a.cell_h as i32,
        change_milli, elapsed_ms })
}

// Require a distributed, textured stationary background. Select the same support
// for every displacement; missing or masked cells cannot vote for stability.
fn stable_background(a: &Grid, b: &Grid) -> bool {
    let mut stable = Vec::with_capacity(144);
    let mut eligible = 0usize;
    let mut quadrants = [0usize; 4];
    for y in SEARCH..SIDE as i32 - SEARCH {
        for x in SEARCH..SIDE as i32 - SEARCH {
            let safe = (-SEARCH..=SEARCH).all(|dy| (-SEARCH..=SEARCH).all(|dx|
                a.get(x + dx, y + dy).is_some() && b.get(x + dx, y + dy).is_some()));
            if !safe { continue; }
            eligible += 1;
            if a.get(x, y).unwrap().abs_diff(b.get(x, y).unwrap()) <= 2 {
                stable.push((x, y));
                quadrants[(x >= 8) as usize + 2 * (y >= 8) as usize] += 1;
            }
        }
    }
    if eligible < 96 || stable.len() * 3 < eligible * 2 || quadrants.iter().any(|n| *n < 12) {
        return false;
    }
    let stationary = |found: Option<Match>| found.is_some_and(|(delta, score, light)|
        delta == (0, 0) && score <= 1000 && light.unsigned_abs() <= 500);
    stationary(best_match(a, b, &stable)) && stationary(best_match(b, a, &stable))
}

// Reject isolated large residuals that an average could hide as a good match.
fn patch_consistent(a: &Grid, b: &Grid, points: &[Point], delta: Point) -> bool {
    points.iter().all(|&(x, y)| match (a.get(x, y), b.get(x + delta.0, y + delta.1)) {
        (Some(left), Some(right)) => left.abs_diff(right) <= 16,
        _ => false,
    })
}

// Search only geometrically possible offsets. An in-bounds masked candidate
// invalidates uniqueness, even when another candidate has a good score.
fn patch_match(a: &Grid, b: &Grid, x: i32, y: i32) -> Option<Match> {
    let points: [Point; 16] = std::array::from_fn(|i| (x + (i % 4) as i32, y + (i / 4) as i32));
    if !texture(a, &points) { return None; }
    let mut best: Option<Match> = None;
    let mut second = u32::MAX;
    let mut candidates = 0;
    for dy in -SEARCH..=SEARCH {
        for dx in -SEARCH..=SEARCH {
            if !(0..=12).contains(&(x + dx)) || !(0..=12).contains(&(y + dy)) { continue; }
            candidates += 1;
            let (score, light) = distance(a, b, &points, (dx, dy))?;
            if best.is_none_or(|(_, old, _)| score < old) {
                if let Some((_, old, _)) = best { second = old; }
                best = Some(((dx, dy), score, light));
            } else if score < second { second = score; }
        }
    }
    let found = best?;
    (candidates >= 9 && second.saturating_sub(found.1) >= 2500
        && patch_consistent(a, b, &points, found.0)).then_some(found)
}

fn estimate_patches(a: &Grid, b: &Grid, rect: Rect, elapsed_ms: u64) -> PatchCues {
    if !(1..=MAX_GAP_MS).contains(&elapsed_ms) || !stable_background(a, b) {
        return PatchCues::default();
    }
    // At most 49 overlapping proposals and 25 offsets per match. Rank only
    // verified estimates; never retain pixels or an unbounded candidate list.
    let mut candidates = Vec::with_capacity(49);
    for y in (0..=12).step_by(2) {
        for x in (0..=12).step_by(2) {
            let Some(((dx, dy), score, light)) = patch_match(a, b, x, y) else { continue; };
            if (dx, dy) == (0, 0) || score > 8000 || light.unsigned_abs() > 1000 { continue; }
            let Some(((rx, ry), reverse_score, reverse_light)) = patch_match(b, a, x + dx, y + dy)
                else { continue; };
            if (rx, ry) != (-dx, -dy) || reverse_score > 8000 || reverse_light.unsigned_abs() > 1000 {
                continue;
            }
            let points: [Point; 16] = std::array::from_fn(|i| (x + (i % 4) as i32, y + (i / 4) as i32));
            let Some((change, _)) = distance(a, b, &points, (0, 0)) else { continue; };
            if change < 2000 { continue; }
            let cue = PatchCue { grid_x: x as u8, grid_y: y as u8, motion: RegionCue {
                dx_px: dx * a.cell_w as i32, dy_px: dy * a.cell_h as i32,
                change_milli: (change / 255).min(1000) as u16, elapsed_ms } };
            if cue.valid_for(rect) { candidates.push((cue, score)); }
        }
    }
    candidates.sort_by_key(|(cue, score)| (std::cmp::Reverse(cue.motion.change_milli),
        *score, cue.grid_y, cue.grid_x));
    let mut result = PatchCues::default();
    for (cue, _) in candidates {
        let slot = result.0[0].is_some() as usize;
        let mut next = result;
        next.0[slot] = Some(cue);
        if next.valid_for(rect) {
            result = next;
            if slot == 1 { break; }
        }
    }
    result
}
struct Sample {
    at_ms: u64,
    source: (u32, u32),
    rect: Rect,
    masks: Vec<Rect>,
    scope: RegionScope,
    grid: Grid,
}

#[derive(Default)]
pub(super) struct RegionState {
    previous: Option<Sample>,
    trace: TraceState,
}

impl RegionState {
    pub(super) fn clear(&mut self) { self.previous = None; self.trace = TraceState::Fresh; }

    pub(super) fn push(&mut self, builder: GridBuilder, at_ms: u64, source: (u32, u32),
        rect: Rect, masks: &[Rect], scope: RegionScope, trace_enabled: bool, anchor: u8) -> (Option<RegionCue>, PatchCues, Option<super::CenterTrace>)
    {
        let grid = builder.finish(rect, masks);
        let trace = if trace_enabled {
            self.trace.advance(self.previous.as_ref().map(|s| (&s.grid, s.at_ms)), &grid, at_ms, rect, anchor)
        } else { self.trace.stop(); None };
        let mut cue = None;
        let mut patches = PatchCues::default();
        if let Some(old) = &self.previous {
            if old.scope == scope && old.source == source && old.rect == rect && old.masks.as_slice() == masks {
                let Some(elapsed) = at_ms.checked_sub(old.at_ms) else {
                    self.previous = None; self.trace.stop();
                    return (None, PatchCues::default(), None);
                };
                if elapsed == 0 {
                    self.previous = None; self.trace.stop();
                    return (None, PatchCues::default(), None);
                }
                if elapsed <= MAX_GAP_MS {
                    cue = estimate(&old.grid, &grid, elapsed).filter(|cue| cue.valid_for(rect));
                    patches = estimate_patches(&old.grid, &grid, rect, elapsed);
                }
            }
        }
        self.previous = Some(Sample { at_ms, source, rect, masks: masks.to_vec(), scope, grid });
        (cue, patches, trace)
    }
}

#[cfg(test)]
mod tests {
    use super::GridBuilder;
    use super::super::{FeatureExtractor, Rect, RegionScope};

    const RECT: Rect = Rect { x: 0, y: 0, w: 160, h: 160 };
    const SCOPE: RegionScope = RegionScope { session: 1, authorization: 2 };

    fn shade(x: i32, y: i32, salt: u32) -> u8 {
        let mut n = (x as u32).wrapping_add((y as u32).wrapping_mul(16))
            .wrapping_add(salt).wrapping_mul(0x9e37_79b9);
        n ^= n >> 16;
        n = n.wrapping_mul(0x85eb_ca6b);
        n ^= n >> 13;
        (30 + n % 190) as u8
    }

    fn local(dx: i32, dy: i32) -> Vec<u8> {
        let mut rgb = Vec::with_capacity(160 * 160 * 3);
        for py in 0..160 {
            for px in 0..160 {
                let x = px / 10;
                let y = py / 10;
                let v = if (6 + dx..10 + dx).contains(&x) && (6 + dy..10 + dy).contains(&y) {
                    shade(x - dx, y - dy, 337)
                } else { shade(x, y, 17) };
                rgb.extend_from_slice(&[v, v, v]);
            }
        }
        rgb
    }

    fn push(extractor: &mut FeatureExtractor, at: u64, rgb: Vec<u8>, masks: &[Rect], scope: RegionScope)
        -> super::super::FeatureFrame
    {
        extractor.push_scoped(at, rgb, (160, 160), RECT, masks, false, scope).unwrap()
    }

    // OpenAI-Codex_TraceOriginAZ: Generate the same texture at each explicit origin.
    fn local_at(origin: (i32, i32), dx: i32, dy: i32) -> Vec<u8> {
        let mut rgb = Vec::with_capacity(160 * 160 * 3);
        for py in 0..160 {
            for px in 0..160 {
                let (x, y) = (px / 10, py / 10);
                let v = if (origin.0 + dx..origin.0 + dx + 4).contains(&x)
                    && (origin.1 + dy..origin.1 + dy + 4).contains(&y)
                { shade(x - dx, y - dy, 337) } else { shade(x, y, 17) };
                rgb.extend_from_slice(&[v, v, v]);
            }
        }
        rgb
    }

    #[test]
    fn all_nine_origins_track_only_the_selected_texture() {
        let origins = [(3, 3), (6, 3), (9, 3), (3, 6), (6, 6), (9, 6), (3, 9), (6, 9), (9, 9)];
        for (anchor, origin) in origins.into_iter().enumerate() {
            let (dx, dy) = (if origin.0 == 9 { -1 } else { 1 }, if origin.1 == 9 { -1 } else { 1 });
            let mut e = FeatureExtractor::default();
            for index in 0..3 {
                let frame = e.push_scoped_at(index * 100, local_at(origin, dx * index as i32, dy * index as i32),
                    (160, 160), RECT, &[], false, SCOPE, anchor as u8).unwrap();
                if index < 2 { assert!(frame.center_trace.is_none()); }
                else {
                    let trace = frame.center_trace.unwrap();
                    assert_eq!((trace.anchor, trace.first_ms, trace.at_ms, trace.frames), (anchor as u8, 0, 200, 3));
                    assert_eq!((trace.dx_px, trace.dy_px), (20 * dx, 20 * dy));
                    assert!(trace.valid_for(RECT, 200, 0));
                }
            }
            let mask = [Rect { x: origin.0 as u32 * 10, y: origin.1 as u32 * 10, w: 1, h: 1 }];
            let mut masked = FeatureExtractor::default();
            for at in [0, 100, 200] {
                assert!(masked.push_scoped_at(at, local_at(origin, 0, 0), (160, 160), RECT,
                    &mask, false, SCOPE, anchor as u8).unwrap().center_trace.is_none());
            }
        }
    }

    #[test]
    fn origin_changes_and_invalid_origins_never_restart_trace() {
        for invalid in [9, u8::MAX] {
            let mut e = FeatureExtractor::default();
            assert!(e.push_scoped_at(0, local(0, 0), (160, 160), RECT, &[], false, SCOPE, invalid).is_err());
            for at in [0, 100, 200] {
                assert!(push(&mut e, at, local(0, 0), &[], SCOPE).center_trace.is_none());
            }
        }
        let mut e = FeatureExtractor::default();
        let mut legacy_origin = FeatureExtractor::default();
        for (at, anchor) in [(0, 4), (100, 4), (200, 3), (300, 4), (400, 4)] {
            let a = e.push_scoped_at(at, local(0, 0), (160, 160), RECT, &[], false, SCOPE, anchor).unwrap();
            let b = push(&mut legacy_origin, at, local(0, 0), &[], SCOPE);
            assert_eq!(a.feature, b.feature);
            assert_eq!(a.region_cue, b.region_cue);
            assert_eq!(a.patches, b.patches);
            assert!(a.center_trace.is_none());
        }
        let mut fresh = FeatureExtractor::default();
        for at in [0, 100, 200] {
            let frame = fresh.push_scoped_at(at, local_at((3, 6), 0, 0), (160, 160), RECT,
                &[], false, SCOPE, 3).unwrap();
            if at == 200 { assert_eq!(frame.center_trace.unwrap().anchor, 3); }
            else { assert!(frame.center_trace.is_none()); }
        }
    }

    #[test]
    fn origin_contract_checks_bounds_and_time() {
        let t = super::super::CenterTrace { anchor: 0, first_ms: 100, at_ms: 300, frames: 3, dx_px: -10, dy_px: 0 };
        assert!(t.valid_for(RECT, 300, 100));
        for bad in [
            super::super::CenterTrace { anchor: 9, ..t },
            super::super::CenterTrace { dx_px: -20, ..t },
            super::super::CenterTrace { dx_px: 50, ..t },
            super::super::CenterTrace { dx_px: 1, ..t },
            super::super::CenterTrace { at_ms: 99, ..t },
            super::super::CenterTrace { at_ms: 601, ..t },
            super::super::CenterTrace { frames: 2, ..t },
        ] {
            assert!(!bad.valid_for(RECT, bad.at_ms, 100));
        }
        let last = super::super::CenterTrace { anchor: 8, dx_px: 10, ..t };
        assert!(last.valid_for(RECT, 300, 100));
        assert!(!super::super::CenterTrace { dx_px: 20, ..last }.valid_for(RECT, 300, 100));
    }

    // OpenAI-Codex_CenterTraceAN: A stopped trace cannot reattach within the scope.
    #[test]
    fn continuous_center_texture_and_stationary_texture() {
        for dx in [0, 1] {
            let mut e = FeatureExtractor::default();
            assert!(push(&mut e, 0, local(0, 0), &[], SCOPE).center_trace.is_none());
            assert!(push(&mut e, 100, local(dx, 0), &[], SCOPE).center_trace.is_none());
            let t = push(&mut e, 200, local(2 * dx, 0), &[], SCOPE).center_trace.unwrap();
            assert_eq!((t.first_ms, t.at_ms, t.frames, t.dx_px, t.dy_px), (0, 200, 3, 20 * dx, 0));
            assert!(t.valid_for(RECT, 200, 0));
            assert!(!t.valid_for(RECT, 201, 0));
            assert!(!t.valid_for(RECT, 200, 1));
        }
    }

    #[test]
    fn trace_stops_for_the_extractor_lifetime() {
        let mask = [Rect { x: 60, y: 60, w: 1, h: 1 }];
        for failure in 0..5 {
            let mut e = FeatureExtractor::default();
            push(&mut e, 0, local(0, 0), &[], SCOPE);
            push(&mut e, 100, local(1, 0), &[], SCOPE);
            match failure {
                0 => { push(&mut e, 100, local(1, 0), &[], SCOPE); }
                1 => { assert!(e.push_scoped(99, local(1, 0), (160, 160), RECT, &[], false, SCOPE).is_err()); }
                2 => { push(&mut e, 351, local(1, 0), &[], SCOPE); }
                3 => { push(&mut e, 150, vec![0; 160 * 160 * 3], &[], SCOPE); }
                _ => { push(&mut e, 150, local(1, 0), &mask, SCOPE); }
            }
            // A mask change is a new boundary, so test the same masked scope separately.
            let masks = if failure == 4 { &mask[..] } else { &[][..] };
            for at in [400, 500, 600] {
                let f = push(&mut e, at, local(0, 0), masks, SCOPE);
                assert!(f.center_trace.is_none());
            }
            e.reset_region_cue();
            assert!(push(&mut e, 0, local(0, 0), &[], SCOPE).center_trace.is_none());
        }
        let mut e = FeatureExtractor::default();
        push(&mut e, 0, local(0, 0), &mask, SCOPE);
        for at in [100, 200, 300] {
            assert!(push(&mut e, at, local(0, 0), &mask, SCOPE).center_trace.is_none());
        }
        let fresh = RegionScope { authorization: 9, ..SCOPE };
        for at in [0, 100] { assert!(push(&mut e, at, local(0, 0), &[], fresh).center_trace.is_none()); }
        assert!(push(&mut e, 200, local(0, 0), &[], fresh).center_trace.is_none());
        let mut new_decode = FeatureExtractor::default();
        for at in [0, 100] { assert!(push(&mut new_decode, at, local(0, 0), &[], fresh).center_trace.is_none()); }
        assert!(push(&mut new_decode, 200, local(0, 0), &[], fresh).center_trace.is_some());
    }

    // OpenAI-Codex_CenterTraceAN: A decode cannot regain trace eligibility after a boundary.
    #[test]
    fn invalid_first_frame_cannot_enable_trace_later() {
        let mut e = FeatureExtractor::default();
        assert!(e.push_scoped(0, local(0, 0), (160, 160), RECT, &[], false,
            RegionScope { authorization: 0, ..SCOPE }).is_err());
        for at in [0, 100, 200] {
            assert!(push(&mut e, at, local(0, 0), &[], SCOPE).center_trace.is_none());
        }
    }
    #[test]
    fn trace_cannot_reattach_after_boundary() {
        let other = RegionScope { authorization: 9, ..SCOPE };
        let mask = [Rect { x: 0, y: 0, w: 1, h: 1 }];
        for boundary in 0..7 {
            let mut e = FeatureExtractor::default();
            push(&mut e, 0, local(0, 0), &[], SCOPE);
            push(&mut e, 100, local(1, 0), &[], SCOPE);
            match boundary {
                0 => { e.push(150, local(0, 0), (160, 160), RECT, &[], false).unwrap(); }
                1 => { push(&mut e, 150, local(0, 0), &[], other); }
                2 => { e.reset_region_cue(); }
                3 => { e.push_scoped(150, local(0, 0), (160, 160), RECT, &[], true, SCOPE).unwrap(); }
                4 => { assert!(e.push_scoped(150, vec![0; 1], (160, 160), RECT, &[], false, SCOPE).is_err()); }
                5 => { push(&mut e, 150, local(0, 0), &mask, SCOPE); }
                _ => { assert!(e.push_scoped(150, local(0, 0), (160, 160), RECT, &[], false,
                    RegionScope { authorization: 0, ..SCOPE }).is_err()); }
            }
            for at in [200, 300, 400] {
                assert!(push(&mut e, at, local(0, 0), &[], SCOPE).center_trace.is_none());
            }
            let mut fresh = FeatureExtractor::default();
            for at in [0, 100] { assert!(push(&mut fresh, at, local(0, 0), &[], SCOPE).center_trace.is_none()); }
            assert!(push(&mut fresh, 200, local(0, 0), &[], SCOPE).center_trace.is_some());
        }
    }

    #[test]
    fn trace_rejects_preview_ambiguous_and_invalid_contract() {
        let mut e = FeatureExtractor::default();
        e.push_scoped(0, local(0, 0), (160, 160), RECT, &[], true, SCOPE).unwrap();
        for at in [100, 200, 300] { assert!(push(&mut e, at, local(0, 0), &[], SCOPE).center_trace.is_none()); }
        e.reset_region_cue();
        for at in [0, 100, 200] {
            assert!(push(&mut e, at, vec![80; 160 * 160 * 3], &[], SCOPE).center_trace.is_none());
        }
        let t = super::super::CenterTrace { anchor: 4, first_ms: 0, at_ms: 200, frames: 3, dx_px: 10, dy_px: 0 };
        assert!(t.valid_for(RECT, 200, 0));
        assert!(!super::super::CenterTrace { dx_px: 1, ..t }.valid_for(RECT, 200, 0));
        assert!(!super::super::CenterTrace { dx_px: 50, ..t }.valid_for(RECT, 200, 0));
        assert!(!super::super::CenterTrace { at_ms: 501, ..t }.valid_for(RECT, 501, 0));
    }


    #[test]
    fn estimates_only_unique_reversible_local_motion() {
        for (dx, dy) in [(-1, 0), (1, 0), (0, -1), (0, 1), (1, -1)] {
            let mut extractor = FeatureExtractor::default();
            assert!(push(&mut extractor, 10, local(0, 0), &[], SCOPE).region_cue.is_none());
            let frame = push(&mut extractor, 110, local(dx, dy), &[], SCOPE);
            let cue = frame.region_cue.expect("distinct local motion");
            assert_eq!((cue.dx_px, cue.dy_px, cue.elapsed_ms), (dx * 10, dy * 10, 100));
            assert!((1..=1000).contains(&cue.change_milli));
        }
    }

    #[test]
    fn masked_pixels_cannot_supply_evidence() {
        let corner = Rect { x: 0, y: 0, w: 5, h: 5 };
        let mut a = FeatureExtractor::default();
        let mut b = FeatureExtractor::default();
        let altered = |dx: i32, value: u8| {
            let mut rgb = local(dx, 0);
            for y in 0..5 { for x in 0..5 {
                let i = (y * 160 + x) * 3;
                rgb[i..i + 3].fill(value);
            }}
            rgb
        };
        push(&mut a, 1, altered(0, 0), &[corner], SCOPE);
        push(&mut b, 1, altered(0, 255), &[corner], SCOPE);
        let ca = push(&mut a, 50, altered(1, 0), &[corner], SCOPE).region_cue;
        let cb = push(&mut b, 50, altered(1, 255), &[corner], SCOPE).region_cue;
        assert_eq!(ca, cb);
        assert!(ca.is_some());
        let center = Rect { x: 61, y: 61, w: 1, h: 1 };
        assert!(push(&mut a, 100, local(0, 0), &[center], SCOPE).region_cue.is_none());
        assert!(push(&mut a, 150, local(1, 0), &[center], SCOPE).region_cue.is_none());
    }

    #[test]
    fn no_cue_for_repeats_gaps_reversal_or_reset() {
        let mut e = FeatureExtractor::default();
        assert!(push(&mut e, 10, local(0, 0), &[], SCOPE).region_cue.is_none());
        assert!(push(&mut e, 10, local(1, 0), &[], SCOPE).region_cue.is_none());
        assert!(push(&mut e, 20, local(0, 0), &[], SCOPE).region_cue.is_none());
        assert!(push(&mut e, 30, local(0, 0), &[], SCOPE).region_cue.is_none());
        assert!(push(&mut e, 281, local(1, 0), &[], SCOPE).region_cue.is_none());
        assert!(e.push_scoped(280, local(0, 0), (160, 160), RECT, &[], false, SCOPE).is_err());
        assert!(push(&mut e, 300, local(0, 0), &[], SCOPE).region_cue.is_none());
        e.reset_region_cue();
        assert!(push(&mut e, 320, local(1, 0), &[], SCOPE).region_cue.is_none());
    }

    #[test]
    fn rejects_scene_pan_lighting_flat_and_repeating_texture() {
        let base = local(0, 0);
        let mut pan = vec![0; base.len()];
        for y in 0..160 { for x in 0..160 {
            let dst = (y * 160 + x) * 3;
            let src = (y * 160 + (x + 150) % 160) * 3;
            pan[dst..dst + 3].copy_from_slice(&base[src..src + 3]);
        }}
        let light: Vec<u8> = base.iter().map(|v| v.saturating_add(12)).collect();
        let mut repeat = Vec::new();
        for y in 0..160 { for x in 0..160 {
            let v = if (x / 10 + y / 10) % 2 == 0 { 50 } else { 180 };
            repeat.extend_from_slice(&[v, v, v]);
        }}
        let shifted_repeat: Vec<u8> = repeat.iter().map(|v| if *v == 50 { 180 } else { 50 }).collect();
        for (first, second) in [(base.clone(), pan), (base, light),
            (vec![0; 160 * 160 * 3], vec![0; 160 * 160 * 3]), (repeat.clone(), repeat.clone()), (repeat, shifted_repeat)]
        {
            let mut e = FeatureExtractor::default();
            push(&mut e, 1, first, &[], SCOPE);
            assert!(push(&mut e, 50, second, &[], SCOPE).region_cue.is_none());
        }
    }

    #[test]
    fn centered_grid_uses_source_mask_boundaries() {
        use super::super::RegionCue;
        let rect = Rect { x: 10, y: 20, w: 163, h: 175 };
        let mut grid = GridBuilder::new(rect, SCOPE).unwrap();
        assert_eq!((grid.cell_w, grid.cell_h, grid.pad_x, grid.pad_y), (10, 10, 1, 7));
        for y in 0..rect.h { for x in 0..rect.w {
            let inside = (1..161).contains(&x) && (7..167).contains(&y);
            grid.add(x, y, if inside { 80 } else { 255 });
        }}
        let outside = Rect { x: 10, y: 26, w: 1, h: 1 };
        let first = Rect { x: 11, y: 27, w: 1, h: 1 };
        let last = Rect { x: 170, y: 186, w: 1, h: 1 };
        let visible = grid.finish(rect, &[outside, first, last]);
        assert_eq!(visible.values, [80; 256]);
        assert!(!visible.visible[0] && !visible.visible[255]);
        assert!(visible.visible[1] && visible.visible[254]);
        let border = GridBuilder::new(rect, SCOPE).unwrap().finish(rect, &[outside]);
        assert!(border.visible.iter().all(|v| *v));
        let full = GridBuilder::new(rect, SCOPE).unwrap().finish(rect, &[rect]);
        assert!(full.visible.iter().all(|v| !*v));
        assert!(super::estimate(&full, &full, 10).is_none());
        let hd = GridBuilder::new(Rect { x: 0, y: 0, w: 1920, h: 1080 }, SCOPE).unwrap();
        assert_eq!((hd.cell_w, hd.cell_h, hd.pad_x, hd.pad_y), (120, 67, 0, 4));
        assert!(RegionCue { dx_px: 120, dy_px: 67, change_milli: 1, elapsed_ms: 10 }
            .valid_for(Rect { x: 0, y: 0, w: 1920, h: 1080 }));
    }

    #[test]
    fn unscoped_frames_and_invalid_cues_cannot_be_reused() {
        use super::super::RegionCue;
        let mut e = FeatureExtractor::default();
        push(&mut e, 1, local(0, 0), &[], SCOPE);
        assert!(e.push(20, local(1, 0), (160, 160), RECT, &[], false).unwrap().region_cue.is_none());
        assert!(push(&mut e, 40, local(0, 0), &[], SCOPE).region_cue.is_none());
        let valid = RegionCue { dx_px: 10, dy_px: 0, change_milli: 12, elapsed_ms: 250 };
        assert!(valid.valid_for(RECT));
        assert!(!RegionCue { dx_px: 0, ..valid }.valid_for(RECT));
        assert!(!RegionCue { dx_px: 1, ..valid }.valid_for(RECT));
        assert!(!RegionCue { elapsed_ms: 251, ..valid }.valid_for(RECT));
        assert!(!RegionCue { change_milli: 1001, ..valid }.valid_for(RECT));
        assert!(!valid.valid_for(Rect { w: 1, ..RECT }));
    }

    #[test]
    fn scope_geometry_and_mask_changes_never_pair() {
        let mut e = FeatureExtractor::default();
        push(&mut e, 1, local(0, 0), &[], SCOPE);
        let other = RegionScope { authorization: 3, ..SCOPE };
        assert!(push(&mut e, 30, local(1, 0), &[], other).region_cue.is_none());
        let other_session = RegionScope { session: 4, ..other };
        assert!(push(&mut e, 60, local(0, 0), &[], other_session).region_cue.is_none());
        let mask = [Rect { x: 0, y: 0, w: 1, h: 1 }];
        assert!(push(&mut e, 90, local(1, 0), &mask, other_session).region_cue.is_none());
        let larger = (176, 160);
        assert!(e.push_scoped(120, local(0, 0), larger, RECT, &mask, false, other_session)
            .unwrap().region_cue.is_none());
        let shifted = Rect { x: 16, ..RECT };
        assert!(e.push_scoped(150, local(1, 0), larger, shifted, &mask, false, other_session)
            .unwrap().region_cue.is_none());
        let invalid = RegionScope { session: 0, ..other_session };
        assert!(e.push_scoped(180, local(0, 0), (160, 160), RECT, &[], false, invalid).is_err());
        assert!(push(&mut e, 210, local(1, 0), &[], other_session).region_cue.is_none());
    }

    #[test]
    fn new_authorization_mask_and_earlier_time_never_reuse_bright_frames() {
        let mut e = FeatureExtractor::default();
        let first = push(&mut e, 900, local(0, 0), &[], SCOPE);
        assert_eq!(first.feature.change_milli, 0);
        let moved = push(&mut e, 950, local(1, 0), &[], SCOPE);
        assert!(moved.region_cue.is_some());
        let scope = RegionScope { authorization: 3, ..SCOPE };
        let mask = [Rect { x: 0, y: 0, w: 5, h: 5 }];
        let fresh = push(&mut e, 10, local(0, 0), &mask, scope);
        assert_eq!((fresh.feature.change_milli, fresh.feature.dx, fresh.feature.dy), (0, None, None));
        assert!(fresh.region_cue.is_none());
        let next = push(&mut e, 60, local(1, 0), &mask, scope);
        assert!(next.region_cue.is_some());
        assert!(e.push_scoped(59, local(0, 0), (160, 160), RECT, &mask, false, scope).is_err());
        e.reset_region_cue();
        let reset = push(&mut e, 1, local(0, 0), &mask, scope);
        assert_eq!((reset.feature.change_milli, reset.feature.dx, reset.feature.dy), (0, None, None));
        assert!(reset.region_cue.is_none());
    }

    #[test]
    fn legacy_features_and_wire_shape_are_unchanged() {
        let mut scoped = FeatureExtractor::default();
        let mut legacy = FeatureExtractor::default();
        for (at, dx) in [(1, 0), (50, 1), (100, -1)] {
            let frame = scoped.push_scoped(at, local(dx, 0), (160, 160), RECT, &[], true, SCOPE).unwrap();
            let old = legacy.push(at, local(dx, 0), (160, 160), RECT, &[], true).unwrap();
            assert_eq!(frame.feature, old.feature);
            assert_eq!(frame.candidate_change, old.candidate_change);
            assert_eq!(frame.preview.as_ref().unwrap().rgb, old.preview.as_ref().unwrap().rgb);
            assert!(old.region_cue.is_none());
            assert_eq!(serde_json::to_value(&frame.feature).unwrap().as_object().unwrap().len(), 5);
        }
    }

    // Independent sprites on a textured background, outside the central patch.
    fn patch_scene(first_dx: i32, second_dx: i32) -> Vec<u8> {
        let mut rgb = Vec::with_capacity(160 * 160 * 3);
        for py in 0..160 {
            for px in 0..160 {
                let x = px / 10;
                let y = py / 10;
                let v = if (2 + first_dx..6 + first_dx).contains(&x) && (2..6).contains(&y) {
                    shade(x - 2 - first_dx, y - 2, 501)
                } else if (10 + second_dx..14 + second_dx).contains(&x) && (8..12).contains(&y) {
                    shade(x - 10 - second_dx, y - 8, 913)
                } else { shade(x, y, 17) };
                rgb.extend_from_slice(&[v, v, v]);
            }
        }
        rgb
    }

    #[test]
    fn multiple_noncentral_patches_are_local_and_time_scoped() {
        let mut e = FeatureExtractor::default();
        assert_eq!(push(&mut e, 10, patch_scene(0, 0), &[], SCOPE).patches, Default::default());
        let frame = push(&mut e, 110, patch_scene(1, -1), &[], SCOPE);
        assert!(frame.patches.valid_for(RECT));
        let patches: Vec<_> = frame.patches.0.into_iter().flatten().collect();
        assert_eq!(patches.len(), 2);
        assert!(patches.iter().any(|p| p.grid_x < 6 && p.grid_y < 6
            && p.motion.dx_px == 10 && p.motion.dy_px == 0 && p.motion.elapsed_ms == 100));
        assert!(patches.iter().any(|p| p.grid_x >= 8 && p.grid_y >= 6
            && p.motion.dx_px == -10 && p.motion.dy_px == 0 && p.motion.elapsed_ms == 100));
        let other = RegionScope { authorization: 3, ..SCOPE };
        assert_eq!(push(&mut e, 120, patch_scene(0, 0), &[], other).patches, Default::default());
        assert_eq!(push(&mut e, 371, patch_scene(1, -1), &[], other).patches, Default::default());
        assert_eq!(push(&mut e, 371, patch_scene(0, 0), &[], other).patches, Default::default());
        e.reset_region_cue();
        assert_eq!(push(&mut e, 400, patch_scene(0, 0), &[], other).patches, Default::default());
    }

    #[test]
    fn patches_reject_masks_camera_lighting_and_repeated_texture() {
        let masks = [Rect { x: 20, y: 20, w: 50, h: 40 },
            Rect { x: 90, y: 80, w: 60, h: 40 }];
        let mut e = FeatureExtractor::default();
        push(&mut e, 1, patch_scene(0, 0), &masks, SCOPE);
        assert_eq!(push(&mut e, 50, patch_scene(1, -1), &masks, SCOPE).patches, Default::default());
        let base = patch_scene(0, 0);
        let mut pan = vec![0; base.len()];
        for y in 0..160 { for x in 0..160 {
            let dst = (y * 160 + x) * 3;
            let src = (y * 160 + (x + 150) % 160) * 3;
            pan[dst..dst + 3].copy_from_slice(&base[src..src + 3]);
        }}
        let light: Vec<_> = base.iter().map(|v| v.saturating_add(20)).collect();
        let repeat: Vec<u8> = (0..160 * 160).flat_map(|i| {
            let v = if (i / 1600 + i / 10 % 16) % 2 == 0 { 40 } else { 180 };
            [v, v, v]
        }).collect();
        for (a, b) in [(base.clone(), pan), (base, light), (repeat.clone(), repeat),
            (vec![0; 160 * 160 * 3], vec![0; 160 * 160 * 3])] {
            let mut e = FeatureExtractor::default();
            push(&mut e, 1, a, &[], SCOPE);
            assert_eq!(push(&mut e, 50, b, &[], SCOPE).patches, Default::default());
        }
    }

    #[test]
    fn patch_contract_rejects_overlap_gaps_and_invalid_endpoints() {
        use super::super::{PatchCue, PatchCues, RegionCue};
        let motion = RegionCue { dx_px: 10, dy_px: 0, change_milli: 10, elapsed_ms: 50 };
        let a = PatchCue { grid_x: 0, grid_y: 0, motion };
        let b = PatchCue { grid_x: 4, grid_y: 0, motion };
        assert!(PatchCues::default().valid_for(RECT));
        assert!(PatchCues([Some(a), Some(b)]).valid_for(RECT));
        assert!(!PatchCues([None, Some(b)]).valid_for(RECT));
        assert!(!PatchCues([Some(a), Some(PatchCue { grid_x: 3, ..b })]).valid_for(RECT));
        assert!(!PatchCues([Some(a), Some(PatchCue {
            motion: RegionCue { dx_px: -10, ..motion }, ..b
        })]).valid_for(RECT));
        assert!(!PatchCues([Some(a), Some(PatchCue {
            motion: RegionCue { elapsed_ms: 51, ..motion }, ..b
        })]).valid_for(RECT));
        assert!(!PatchCue { grid_x: 12, ..a }.valid_for(RECT));
        assert!(!PatchCue { motion: RegionCue { dx_px: 1, ..motion }, ..a }.valid_for(RECT));
        assert!(!PatchCue { motion: RegionCue { elapsed_ms: 251, ..motion }, ..a }.valid_for(RECT));
    }

    #[test]
    fn isolated_occlusion_cannot_hide_in_the_average() {
        use super::{patch_match, Grid};
        let values = std::array::from_fn(|i| shade((i % 16) as i32, (i / 16) as i32, 17));
        let a = Grid { values, visible: [true; 256], cell_w: 10, cell_h: 10 };
        let mut b = Grid { values, visible: [true; 256], cell_w: 10, cell_h: 10 };
        for y in 0..16 { for x in 0..15 { b.values[y * 16 + x + 1] = a.values[y * 16 + x]; }}
        assert_eq!(patch_match(&a, &b, 4, 4).unwrap().0, (1, 0));
        let cell = &mut b.values[4 * 16 + 5];
        *cell = if *cell < 128 { cell.saturating_add(80) } else { cell.saturating_sub(80) };
        assert!(patch_match(&a, &b, 4, 4).is_none());
    }
}
