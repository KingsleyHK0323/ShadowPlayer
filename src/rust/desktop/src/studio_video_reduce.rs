//! Bounded, deterministic review sampling of a fully processed clip.
//! OpenAI-Codex_VideoHost52
//! OpenAI-Codex_SceneCueSamplerZ
//! OpenAI-Codex_AreaSampleAI
//! OpenAI-Codex_CenterSampleAN
//! OpenAI-Codex_TraceReducerAZ

use super::video_features::{CenterTrace, FrameFeature, PatchCues, Rect, RegionCue};

// Keep the cue with its frame through every selection and fallback.
#[derive(Clone)]
struct Sample {
    frame: FrameFeature,
    cue: Option<RegionCue>,
    patches: PatchCues,
    trace: Option<CenterTrace>,
}

pub(super) struct ReviewSampler {
    start: u64, end: u64, budget: usize, count: u64,
    first: Option<Sample>, last: Option<Sample>, best: Option<Sample>,
    small: Option<Vec<Sample>>, bins: Vec<Option<Sample>>,
    // A bounded fallback fills empty time windows in sparse VFR streams.
    fallback: Vec<Sample>,
    // An unknown or invalid trace cannot resume within this decoder lifetime.
    trace_stopped: bool,
    trace_rect: Option<Rect>,
}

impl ReviewSampler {
    pub fn new(start: u64, end: u64, budget: usize) -> Option<Self> {
        if start >= end || !(1..=48).contains(&budget) { return None; }
        Some(Self { start, end, budget, count: 0, first: None, last: None, best: None,
            small: Some(Vec::with_capacity(budget)), bins: vec![None; budget.saturating_sub(2)],
            fallback: Vec::with_capacity(budget), trace_stopped: false, trace_rect: None })
    }

    fn better(old: &Option<Sample>, new: &Sample) -> bool {
        old.as_ref().map_or(true, |o| new.frame.change_milli > o.frame.change_milli)
    }

    pub fn push(&mut self, frame: FrameFeature) -> bool {
        self.push_with_cue(frame, None)
    }

    pub fn push_with_cue(&mut self, frame: FrameFeature, cue: Option<RegionCue>) -> bool {
        self.push_with_patches(frame, cue, PatchCues::default())
    }

    fn interval_cue(cue: RegionCue, gap: Option<u64>) -> bool {
        (1..=1000).contains(&cue.change_milli) && (1..=250).contains(&cue.elapsed_ms)
            && (cue.dx_px != 0 || cue.dy_px != 0) && gap == Some(cue.elapsed_ms)
    }

    pub fn push_with_patches(&mut self, frame: FrameFeature, cue: Option<RegionCue>, patches: PatchCues) -> bool {
        let accepted = self.push_inner(frame, cue, patches, None, None);
        // Legacy callers do not supply a trace or authorize its continuation.
        if accepted { self.trace_stopped = true; }
        accepted
    }

    // Open a trace only with the same authorized crop on every decoded frame.
    pub fn push_with_trace(&mut self, frame: FrameFeature, cue: Option<RegionCue>, patches: PatchCues,
                           trace: Option<CenterTrace>, rect: Rect) -> bool {
        self.push_inner(frame, cue, patches, trace, Some(rect))
    }

    fn push_inner(&mut self, frame: FrameFeature, cue: Option<RegionCue>, patches: PatchCues,
                  trace: Option<CenterTrace>, rect: Option<Rect>) -> bool {
        if !frame.valid() || frame.at_ms < self.start || frame.at_ms >= self.end
            || self.last.as_ref().is_some_and(|last| last.frame.at_ms >= frame.at_ms)
        {
            // A rejected decoded frame breaks continuity even if the caller continues.
            self.trace_stopped = true;
            return false;
        }
        // Compare against the preceding decoded frame, never a retained review bin.
        let gap = self.last.as_ref().and_then(|last| frame.at_ms.checked_sub(last.frame.at_ms));
        if cue.is_some_and(|c| !Self::interval_cue(c, gap))
            || (patches.0[0].is_none() && patches.0[1].is_some())
            || patches.0.iter().flatten().any(|p| !Self::interval_cue(p.motion, gap))
        {
            // A rejected decoded frame breaks continuity even if the caller continues.
            self.trace_stopped = true;
            return false;
        }
        if !rect.is_some_and(|r| r.w >= 64 && r.h >= 64 && r.valid_for(u32::MAX, u32::MAX))
            || (self.count > 0 && self.trace_rect != rect)
        {
            self.trace_stopped = true;
        }
        if self.count == 0 { self.trace_rect = rect; }
        let trace = if self.trace_stopped {
            None
        } else {
            let ordinal = self.count.checked_add(1);
            let continuous = gap.map_or(true, |d| (1..=250).contains(&d));
            if !continuous {
                self.trace_stopped = true;
                None
            } else if ordinal.is_some_and(|n| n <= 2) {
                // A trace cannot exist until the third actual decoded frame.
                if trace.is_some() { self.trace_stopped = true; }
                None
            } else {
                let valid = trace.is_some_and(|t| {
                    let Some(first) = self.first.as_ref() else { return false };
                    let Some(rect) = rect else { return false };
                    let Some(n) = ordinal else { return false };
                    let Some(steps) = n.checked_sub(1) else { return false };
                    let Some(elapsed) = t.at_ms.checked_sub(t.first_ms) else { return false };
                    let Some(max_elapsed) = steps.checked_mul(250) else { return false };
                    (3..=18_000).contains(&n) && u64::from(t.frames) == n
                        && t.valid_for(rect, frame.at_ms, first.frame.at_ms)
                        && t.first_ms == first.frame.at_ms && t.at_ms == frame.at_ms
                        && (steps..=max_elapsed).contains(&elapsed)
                        && self.last.as_ref().and_then(|last| last.trace).map_or(n == 3, |previous| {
                            let dx = i64::from(t.dx_px) - i64::from(previous.dx_px);
                            let dy = i64::from(t.dy_px) - i64::from(previous.dy_px);
                            previous.anchor == t.anchor && dx.abs() <= i64::from(rect.w / 16) * 2
                                && dy.abs() <= i64::from(rect.h / 16) * 2
                        })
                });
                if !valid { self.trace_stopped = true; }
                if valid { trace } else { None }
            }
        };
        // Trace failures never reject a valid frame or change its other cues.
        let sample = Sample { frame, cue, patches, trace };
        self.count += 1;
        if let Some(small) = self.small.as_mut() {
            if small.len() < self.budget { small.push(sample.clone()); } else { self.small = None; }
        }
        if Self::better(&self.best, &sample) { self.best = Some(sample.clone()); }
        if self.first.is_none() { self.first = Some(sample.clone()); }
        if let Some(previous) = self.last.replace(sample) {
            // The first and last frames are always reserved when the budget permits.
            if self.count > 2 && !self.bins.is_empty() {
                let bin = ((u128::from(previous.frame.at_ms - self.start) * self.bins.len() as u128)
                    / u128::from(self.end - self.start)) as usize;
                if Self::better(&self.bins[bin], &previous) { self.bins[bin] = Some(previous.clone()); }
                let rank = (previous.frame.change_milli, std::cmp::Reverse(previous.frame.at_ms));
                let position = self.fallback.partition_point(|f|
                    (f.frame.change_milli, std::cmp::Reverse(f.frame.at_ms)) >= rank);
                if position < self.budget {
                    self.fallback.insert(position, previous);
                    self.fallback.truncate(self.budget);
                }
            }
        }
        true
    }

    pub fn finish(self) -> Option<(u64, Vec<FrameFeature>)> {
        self.finish_with_cues().map(|(count, frames, _)| (count, frames))
    }

    pub fn finish_with_cues(self) -> Option<(u64, Vec<FrameFeature>, Vec<Option<RegionCue>>)> {
        self.finish_with_patches().map(|(count, frames, cues, _)| (count, frames, cues))
    }

    pub fn finish_with_patches(self) -> Option<(u64, Vec<FrameFeature>, Vec<Option<RegionCue>>, Vec<PatchCues>)> {
        self.finish_with_trace().map(|(count, frames, cues, patches, _)| (count, frames, cues, patches))
    }

    pub fn finish_with_trace(self) -> Option<(u64, Vec<FrameFeature>, Vec<Option<RegionCue>>,
                                              Vec<PatchCues>, Vec<Option<CenterTrace>>)> {
        fn split(count: u64, samples: Vec<Sample>) -> (u64, Vec<FrameFeature>, Vec<Option<RegionCue>>,
                                                        Vec<PatchCues>, Vec<Option<CenterTrace>>) {
            let mut frames = Vec::with_capacity(samples.len());
            let mut cues = Vec::with_capacity(samples.len());
            let mut patches = Vec::with_capacity(samples.len());
            let mut traces = Vec::with_capacity(samples.len());
            for sample in samples {
                frames.push(sample.frame);
                cues.push(sample.cue);
                patches.push(sample.patches);
                traces.push(sample.trace);
            }
            (count, frames, cues, patches, traces)
        }
        if self.count == 0 { return None; }
        if let Some(small) = self.small { return Some(split(self.count, small)); }
        // One slot cannot contain both endpoints. Earliest wins a change tie.
        if self.budget == 1 { return Some(split(self.count, vec![self.best?])); }
        let mut out = vec![self.first?];
        let last = self.last?;
        out.extend(self.bins.into_iter().flatten());
        for sample in self.fallback {
            if out.len() >= self.budget - 1 { break; }
            if !out.iter().any(|s| s.frame.at_ms == sample.frame.at_ms) { out.push(sample); }
        }
        out.push(last);
        out.sort_by_key(|s| s.frame.at_ms);
        if out.len() != self.budget { return None; }
        Some(split(self.count, out))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn rect() -> Rect { Rect { x: 0, y: 0, w: 160, h: 160 } }
    fn frame(at_ms: u64, change: u16) -> FrameFeature {
        FrameFeature { at_ms, luma: [0; 64], change_milli: change, dx: None, dy: None }
    }

    #[test]
    fn preserves_all_or_samples_endpoints_and_strongest_per_window() {
        let mut sampler = ReviewSampler::new(10, 110, 4).unwrap();
        for (t, change) in [(10, 0), (20, 1), (30, 9), (65, 2), (80, 8), (100, 1)] {
            assert!(sampler.push(frame(t, change)));
        }
        let (count, rows) = sampler.finish().unwrap();
        assert_eq!(count, 6);
        assert_eq!(rows.iter().map(|f| f.at_ms).collect::<Vec<_>>(), [10, 30, 80, 100]);
        let mut small = ReviewSampler::new(0, 10, 3).unwrap();
        assert!(small.push(frame(1, 0)) && small.push(frame(2, 1)));
        assert!(!small.push(frame(2, 9)));
        assert_eq!(small.finish().unwrap().1.len(), 2);
    }

    #[test]
    fn sparse_windows_still_fill_the_exact_budget() {
        let mut sampler = ReviewSampler::new(0, 1000, 4).unwrap();
        for t in [1, 2, 3, 4, 5, 6] { assert!(sampler.push(frame(t, t as u16))); }
        let (count, rows) = sampler.finish().unwrap();
        assert_eq!(count, 6);
        assert_eq!(rows.iter().map(|f| f.at_ms).collect::<Vec<_>>(), [1, 4, 5, 6]);
    }

    #[test]
    fn one_slot_keeps_strongest_and_rejects_invalid_budget() {
        assert!(ReviewSampler::new(0, 10, 0).is_none());
        assert!(ReviewSampler::new(0, 10, 49).is_none());
        let mut sampler = ReviewSampler::new(0, 10, 1).unwrap();
        assert!(sampler.push(frame(1, 0)) && sampler.push(frame(2, 9)) && sampler.push(frame(3, 9)));
        assert_eq!(sampler.finish().unwrap().1[0].at_ms, 2);
    }

    #[test]
    fn cue_channel_follows_legacy_selection_for_sparse_dense_and_large_times() {
        fn cue(elapsed_ms: u64) -> RegionCue {
            RegionCue { dx_px: 10, dy_px: 0, change_milli: 7, elapsed_ms }
        }
        for budget in [1, 2, 4, 12, 48] {
            for times in [
                vec![1, 2, 3, 4, 5, 6],
                (0..300).map(|i| 10 + i * 3).collect::<Vec<u64>>(),
                vec![1, 2, 3, 900, 901, 999],
            ] {
                let mut old = ReviewSampler::new(0, 1000, budget).unwrap();
                let mut new = ReviewSampler::new(0, 1000, budget).unwrap();
                let mut previous = None;
                for &t in &times {
                    let f = frame(t, ((t * 17) % 1000) as u16);
                    let c = previous.and_then(|p: u64| t.checked_sub(p))
                        .filter(|d| *d <= 250).map(cue);
                    assert!(old.push(f.clone()));
                    assert!(new.push_with_cue(f, c));
                    previous = Some(t);
                }
                let (count, frames) = old.finish().unwrap();
                let (new_count, new_frames, cues) = new.finish_with_cues().unwrap();
                assert_eq!((count, &frames), (new_count, &new_frames));
                assert_eq!(new_frames.len(), cues.len());
                for (f, c) in new_frames.iter().zip(cues) {
                    let i = times.iter().position(|t| *t == f.at_ms).unwrap();
                    let expected = if i == 0 { None } else {
                        let gap = times[i] - times[i - 1];
                        (gap <= 250).then(|| cue(gap))
                    };
                    assert_eq!(c, expected);
                }
            }
        }
        let mut old = ReviewSampler::new(u64::MAX - 100, u64::MAX, 4).unwrap();
        let mut new = ReviewSampler::new(u64::MAX - 100, u64::MAX, 4).unwrap();
        for i in 1..=99 {
            let f = frame(u64::MAX - 100 + i, (i % 31) as u16);
            assert!(old.push(f.clone()) && new.push_with_cue(f, None));
        }
        assert_eq!(old.finish().unwrap().1, new.finish_with_cues().unwrap().1);
    }

    #[test]
    fn rejects_bad_cues_and_timestamps_without_advancing() {
        let mut sampler = ReviewSampler::new(10, 1000, 4).unwrap();
        let cue = RegionCue { dx_px: 4, dy_px: 0, change_milli: 5, elapsed_ms: 10 };
        assert!(!sampler.push_with_cue(frame(10, 0), Some(cue)));
        assert!(sampler.push(frame(10, 0)));
        assert!(!sampler.push_with_cue(frame(10, 1), Some(cue)));
        assert!(!sampler.push_with_cue(frame(9, 1), None));
        assert!(!sampler.push_with_cue(frame(20, 1), Some(RegionCue { elapsed_ms: 9, ..cue })));
        assert!(!sampler.push_with_cue(frame(20, 1), Some(RegionCue { change_milli: 1001, ..cue })));
        assert!(!sampler.push_with_cue(frame(20, 1), Some(RegionCue { dx_px: 0, ..cue })));
        assert!(sampler.push_with_cue(frame(20, 1), Some(cue)));
        assert!(!sampler.push_with_cue(frame(300, 1), Some(RegionCue { elapsed_ms: 280, ..cue })));
        assert!(!sampler.push(frame(1000, 1)));
        let (count, frames, cues) = sampler.finish_with_cues().unwrap();
        assert_eq!(count, 2);
        assert_eq!(frames.iter().map(|f| f.at_ms).collect::<Vec<_>>(), [10, 20]);
        assert_eq!(cues, [None, Some(cue)]);
        assert!(ReviewSampler::new(0, 1, 1).unwrap().finish_with_cues().is_none());
    }

    #[test]
    fn large_stream_keeps_only_bounded_samples_and_starts_fresh() {
        let mut sampler = ReviewSampler::new(0, 100_001, 4).unwrap();
        for t in 0..100_000 {
            assert!(sampler.push_with_cue(frame(t, (t % 1000) as u16), None));
        }
        assert!(sampler.small.is_none());
        assert!(sampler.fallback.len() <= 4 && sampler.bins.len() <= 4);
        let (count, frames, cues) = sampler.finish_with_cues().unwrap();
        assert_eq!(count, 100_000);
        assert_eq!(frames.len(), 4);
        assert_eq!(cues, vec![None; 4]);
        let mut fresh = ReviewSampler::new(0, 10, 1).unwrap();
        assert!(!fresh.push_with_cue(frame(0, 0), Some(RegionCue {
            dx_px: 1, dy_px: 0, change_milli: 1, elapsed_ms: 1,
        })));
        assert!(fresh.push(frame(0, 0)));
    }

    #[test]
    fn patches_require_the_immediately_previous_decoded_frame() {
        use super::super::video_features::PatchCue;
        let motion = RegionCue { dx_px: 4, dy_px: 0, change_milli: 9, elapsed_ms: 10 };
        let patch = PatchCue { grid_x: 0, grid_y: 0, motion };
        let second = PatchCue { grid_x: 8, grid_y: 8, motion };
        let pair = PatchCues([Some(patch), Some(second)]);
        let mut sampler = ReviewSampler::new(0, 1000, 4).unwrap();
        assert!(!sampler.push_with_patches(frame(10, 0), None, pair));
        assert!(sampler.push(frame(10, 0)));
        assert!(!sampler.push_with_patches(frame(20, 1), None, PatchCues([None, Some(second)])));
        assert!(!sampler.push_with_patches(frame(20, 1), None, PatchCues([Some(PatchCue {
            motion: RegionCue { elapsed_ms: 9, ..motion }, ..patch
        }), None])));
        for invalid in [RegionCue { dx_px: 0, dy_px: 0, ..motion },
            RegionCue { change_milli: 0, ..motion }, RegionCue { change_milli: 1001, ..motion }] {
            assert!(!sampler.push_with_patches(frame(20, 1), None, PatchCues([Some(PatchCue {
                motion: invalid, ..patch
            }), None])));
        }
        assert!(sampler.push_with_patches(frame(20, 1), None, pair));
        assert!(sampler.push_with_patches(frame(300, 2), None, PatchCues::default()));
        assert!(!sampler.push_with_patches(frame(310, 3), Some(motion),
            PatchCues([Some(PatchCue { motion: RegionCue { elapsed_ms: 290, ..motion }, ..patch }), None])));
        assert!(sampler.push_with_patches(frame(310, 3), Some(motion), pair));
        let (count, frames, cues, patches) = sampler.finish_with_patches().unwrap();
        assert_eq!(count, 4);
        assert_eq!(frames.iter().map(|f| f.at_ms).collect::<Vec<_>>(), [10, 20, 300, 310]);
        assert_eq!(cues, [None, None, None, Some(motion)]);
        assert_eq!(patches, [PatchCues::default(), pair, PatchCues::default(), pair]);
    }

    #[test]
    fn patches_follow_legacy_sparse_and_dense_selection_beyond_budget() {
        use super::super::video_features::PatchCue;
        for stride in [3u64, 300] {
            let frames: Vec<_> = (0u64..300).map(|i|
                frame(i * stride, ((i * 73 ^ (i >> 3)) % 1001) as u16)).collect();
            let end = frames.last().unwrap().at_ms + 1;
            for budget in [1, 2, 8, 48] {
                let mut sampler = ReviewSampler::new(0, end, budget).unwrap();
                for (i, f) in frames.iter().enumerate() {
                    let patches = if i > 0 && stride <= 250 && i % 2 == 0 {
                        PatchCues([Some(PatchCue { grid_x: 2, grid_y: 3, motion: RegionCue {
                            dx_px: -4, dy_px: 0, change_milli: 7, elapsed_ms: stride,
                        }}), None])
                    } else { PatchCues::default() };
                    assert!(sampler.push_with_patches(f.clone(), None, patches));
                }
                let (count, chosen, cues, patches) = sampler.finish_with_patches().unwrap();
                assert_eq!(count, frames.len() as u64);
                assert_eq!(chosen, reference(&frames, 0, end, budget));
                assert_eq!(chosen.len(), cues.len());
                assert_eq!(chosen.len(), patches.len());
                for (f, p) in chosen.iter().zip(patches) {
                    let i = (f.at_ms / stride) as usize;
                    let expected = if i > 0 && stride <= 250 && i % 2 == 0 {
                        PatchCues([Some(PatchCue { grid_x: 2, grid_y: 3, motion: RegionCue {
                            dx_px: -4, dy_px: 0, change_milli: 7, elapsed_ms: stride,
                        }}), None])
                    } else { PatchCues::default() };
                    assert_eq!(p, expected);
                }
            }
        }
    }

    // OpenAI-Codex_CenterSampleAN: Trace data follows the selected frame only.
    fn trace(first_ms: u64, at_ms: u64, frames: u32, dx_px: i32, dy_px: i32) -> CenterTrace {
        CenterTrace { anchor: 4, first_ms, at_ms, frames, dx_px, dy_px }
    }

    #[test]
    fn traces_follow_unchanged_selection_for_vfr_sparse_and_full_budgets() {
        for length in [1usize, 2, 3, 8, 300] {
            let mut times = Vec::new();
            let mut t = 100u64;
            for i in 0..length {
                times.push(t);
                t += 1 + (i as u64 % 80);
            }
            let end = times.last().unwrap() + 1;
            let frames: Vec<_> = times.iter().enumerate()
                .map(|(i, &at)| frame(at, ((i * 73 ^ (i >> 3)) % 1001) as u16)).collect();
            for budget in [1, 2, 4, 48] {
                let mut sampler = ReviewSampler::new(0, end, budget).unwrap();
                for (i, f) in frames.iter().enumerate() {
                    let center = (i >= 2).then(|| trace(times[0], f.at_ms, (i + 1) as u32,
                        ((i as i32 - 1).min(4)) * 10, 0));
                    let cue = if i == 0 { None } else {
                        Some(RegionCue { dx_px: 4, dy_px: 0, change_milli: 7,
                            elapsed_ms: times[i] - times[i - 1] })
                    };
                    assert!(sampler.push_with_trace(f.clone(), cue, PatchCues::default(), center, rect()));
                }
                let (count, selected, cues, patches, traces) = sampler.finish_with_trace().unwrap();
                assert_eq!(count, length as u64);
                assert_eq!(selected, reference(&frames, 0, end, budget));
                assert_eq!(selected.len(), cues.len());
                assert_eq!(selected.len(), patches.len());
                assert_eq!(selected.len(), traces.len());
                for ((f, cue), center) in selected.iter().zip(cues).zip(traces) {
                    let i = times.iter().position(|at| *at == f.at_ms).unwrap();
                    assert_eq!(center, (i >= 2).then(|| trace(times[0], f.at_ms, (i + 1) as u32,
                        ((i as i32 - 1).min(4)) * 10, 0)));
                    assert_eq!(cue.map(|c| c.elapsed_ms),
                        (i > 0).then(|| times[i] - times[i - 1]));
                }
            }
        }
    }

    #[test]
    fn invalid_or_missing_trace_never_reconnects_or_discards_frames() {
        let times = [100u64, 101, 110, 125, 140, 150];
        let bad = [
            None,
            Some(trace(99, 125, 4, 20, 0)),
            Some(trace(100, 124, 4, 20, 0)),
            Some(trace(100, 125, 3, 20, 0)),
            Some(trace(100, 125, 5, 20, 0)),
        ];
        for invalid in bad {
            let mut sampler = ReviewSampler::new(0, 200, 48).unwrap();
            for (i, &at) in times.iter().enumerate() {
                let center = match i {
                    0 | 1 => None,
                    3 => invalid,
                    _ => Some(trace(100, at, (i + 1) as u32, 0, 0)),
                };
                assert!(sampler.push_with_trace(frame(at, 0), None, PatchCues::default(), center, rect()));
            }
            let (count, frames, _, _, traces) = sampler.finish_with_trace().unwrap();
            assert_eq!(count, 6);
            assert_eq!(frames.iter().map(|f| f.at_ms).collect::<Vec<_>>(), times);
            assert_eq!(traces, [None, None, Some(trace(100, 110, 3, 0, 0)), None, None, None]);
        }
    }

    #[test]
    fn gaps_early_traces_legacy_calls_and_frame_limit_stop_only_the_trace() {
        let mut gap = ReviewSampler::new(0, 1000, 48).unwrap();
        for (i, at) in [10u64, 20, 30, 281, 290].into_iter().enumerate() {
            let center = (i >= 2).then(|| trace(10, at, (i + 1) as u32, 0, 0));
            assert!(gap.push_with_trace(frame(at, 0), None, PatchCues::default(), center, rect()));
        }
        assert_eq!(gap.finish_with_trace().unwrap().4,
            [None, None, Some(trace(10, 30, 3, 0, 0)), None, None]);
        let mut early = ReviewSampler::new(0, 100, 4).unwrap();
        assert!(early.push_with_trace(frame(1, 0), None, PatchCues::default(), Some(trace(1, 1, 1, 0, 0)), rect()));
        assert!(early.push_with_trace(frame(2, 0), None, PatchCues::default(), None, rect()));
        assert!(early.push_with_trace(frame(3, 0), None, PatchCues::default(), Some(trace(1, 3, 3, 0, 0)), rect()));
        assert_eq!(early.finish_with_trace().unwrap().4, [None, None, None]);
        let mut legacy = ReviewSampler::new(0, 100, 4).unwrap();
        assert!(legacy.push(frame(1, 0)));
        assert!(legacy.push_with_trace(frame(2, 0), None, PatchCues::default(), None, rect()));
        assert!(legacy.push_with_trace(frame(3, 0), None, PatchCues::default(), Some(trace(1, 3, 3, 0, 0)), rect()));
        assert_eq!(legacy.finish_with_trace().unwrap().4, [None, None, None]);
        let mut limit = ReviewSampler::new(0, 18_002, 1).unwrap();
        for at in 1..=18_001u64 {
            let center = (at >= 3).then(|| trace(1, at, at as u32, 0, 0));
            assert!(limit.push_with_trace(frame(at, 0), None, PatchCues::default(), center, rect()));
            if at == 18_000 { assert!(limit.last.as_ref().unwrap().trace.is_some()); }
        }
        assert!(limit.last.as_ref().unwrap().trace.is_none());
        assert!(limit.trace_stopped);
        assert_eq!(limit.finish_with_trace().unwrap().0, 18_001);
    }
    #[test]
    fn rejected_timestamps_and_cues_cannot_reconnect_a_trace() {
        for invalid in [0u8, 1, 2] {
            let mut sampler = ReviewSampler::new(0, 100, 8).unwrap();
            for at in 1..=3 {
                let center = (at == 3).then(|| trace(1, at, 3, 0, 0));
                assert!(sampler.push_with_trace(frame(at, 0), None, PatchCues::default(), center, rect()));
            }
            let (at, cue) = match invalid {
                0 => (3, None),
                1 => (2, None),
                _ => (4, Some(RegionCue { dx_px: 4, dy_px: 0, change_milli: 5, elapsed_ms: 2 })),
            };
            assert!(!sampler.push_with_trace(frame(at, 0), cue, PatchCues::default(), None, rect()));
            assert!(sampler.push_with_trace(frame(5, 0), None, PatchCues::default(), Some(trace(1, 5, 4, 0, 0)), rect()));
            let (count, frames, _, _, traces) = sampler.finish_with_trace().unwrap();
            assert_eq!(count, 4);
            assert_eq!(frames.iter().map(|f| f.at_ms).collect::<Vec<_>>(), [1, 2, 3, 5]);
            assert_eq!(traces, [None, None, Some(trace(1, 3, 3, 0, 0)), None]);
        }
    }

    #[test]
    fn trace_geometry_and_steps_stop_without_changing_samples() {
        let crop = rect();
        // The first visible trace spans two steps from the initial center.
        let cases = [
            (Some(trace(10, 40, 4, 60, 0)), crop), // Outside the crop center bounds.
            (Some(trace(10, 40, 4, 30, 0)), crop), // Three cells since the prior trace.
            (Some(trace(10, 40, 4, 1, 0)), crop), // Not a whole cell.
            (Some(trace(10, 40, 4, i32::MIN, i32::MAX)), crop),
            (Some(trace(10, 40, 4, 10, 0)), Rect { x: 1, ..crop }),
            (Some(trace(10, 40, 4, 10, 0)), Rect { w: 320, ..crop }),
        ];
        for (bad, changed_crop) in cases {
            let mut sampler = ReviewSampler::new(0, 100, 8).unwrap();
            let mut legacy = ReviewSampler::new(0, 100, 8).unwrap();
            let centers = [None, None, Some(trace(10, 30, 3, 0, 0)), bad,
                Some(trace(10, 50, 5, 0, 0))];
            for (i, at) in [10, 20, 30, 40, 50].into_iter().enumerate() {
                let f = frame(at, 1);
                let cue = (i > 0).then_some(RegionCue {
                    dx_px: 4, dy_px: 0, change_milli: 2, elapsed_ms: 10,
                });
                assert!(legacy.push_with_cue(f.clone(), cue));
                let r = if i == 3 { changed_crop } else { crop };
                assert!(sampler.push_with_trace(f, cue, PatchCues::default(), centers[i], r));
            }
            let (count, frames, cues, patches, traces) = sampler.finish_with_trace().unwrap();
            let (old_count, old_frames, old_cues) = legacy.finish_with_cues().unwrap();
            assert_eq!((count, frames, cues), (old_count, old_frames, old_cues));
            assert_eq!(patches, vec![PatchCues::default(); 5]);
            assert_eq!(traces, [None, None, Some(trace(10, 30, 3, 0, 0)), None, None]);
        }
    }

    #[test]
    fn trace_accepts_zero_and_two_cell_steps_but_never_restarts() {
        let mut sampler = ReviewSampler::new(0, 100, 8).unwrap();
        let crop = rect();
        for (at, center) in [
            (10, None), (20, None), (30, Some(trace(10, 30, 3, 20, -20))),
            (40, Some(trace(10, 40, 4, 40, -40))),
            (50, Some(trace(10, 50, 5, 20, -20))),
            (60, Some(trace(10, 60, 6, 0, 0))),
            (70, None), (80, Some(trace(10, 80, 8, 0, 0))),
        ] {
            assert!(sampler.push_with_trace(frame(at, 0), None, PatchCues::default(), center, crop));
        }
        assert_eq!(sampler.finish_with_trace().unwrap().4, [
            None, None, Some(trace(10, 30, 3, 20, -20)), Some(trace(10, 40, 4, 40, -40)),
            Some(trace(10, 50, 5, 20, -20)), Some(trace(10, 60, 6, 0, 0)), None, None,
        ]);
    }

    #[test]
    fn invalid_initial_crop_or_trace_cannot_start_later() {
        for crop in [Rect { w: 0, ..rect() }, Rect { x: u32::MAX, ..rect() }] {
            let mut sampler = ReviewSampler::new(0, 100, 8).unwrap();
            assert!(sampler.push_with_trace(frame(10, 0), None, PatchCues::default(), None, crop));
            assert!(sampler.push_with_trace(frame(20, 0), None, PatchCues::default(), None, rect()));
            assert!(sampler.push_with_trace(frame(30, 0), None, PatchCues::default(),
                Some(trace(10, 30, 3, 0, 0)), rect()));
            assert_eq!(sampler.finish_with_trace().unwrap().4, [None, None, None]);
        }
    }
    // OpenAI-Codex_TraceReducerAZ: Anchor changes stop even on frames outside review bins.
    #[test]
    fn trace_anchor_is_constant_across_all_decoded_frames() {
        let crop = rect();
        let first = CenterTrace { anchor: 0, ..trace(10, 30, 3, 0, 0) };
        assert!(first.valid_for(crop, 30, 10));
        let next = CenterTrace { anchor: 0, ..trace(10, 40, 4, 20, 0) };
        assert!(next.valid_for(crop, 40, 10));
        let switched = CenterTrace { anchor: 4, ..next };
        assert!(switched.valid_for(crop, 40, 10));
        for bad in [
            Some(switched),
            None,
            Some(CenterTrace { anchor: 9, ..next }),
            Some(CenterTrace { anchor: 255, ..next }),
            Some(CenterTrace { dx_px: -20, ..next }), // Outside the origin's search bounds.
            Some(CenterTrace { dx_px: 30, ..next }), // More than two cells in one step.
        ] {
            for budget in [2, 48] {
                let mut sampler = ReviewSampler::new(0, 100, budget).unwrap();
                let mut legacy = ReviewSampler::new(0, 100, budget).unwrap();
                for (at, center) in [
                    (10, None), (20, None), (30, Some(first)), (40, bad),
                    (50, Some(CenterTrace { anchor: 0, ..trace(10, 50, 5, 0, 0) })),
                ] {
                    let f = frame(at, 1);
                    let cue = (at > 10).then_some(RegionCue {
                        dx_px: 4, dy_px: 0, change_milli: 2, elapsed_ms: 10,
                    });
                    assert!(legacy.push_with_cue(f.clone(), cue));
                    assert!(sampler.push_with_trace(f, cue, PatchCues::default(), center, crop));
                    if at == 30 { assert_eq!(sampler.last.as_ref().unwrap().trace, Some(first)); }
                    if at >= 40 {
                        assert!(sampler.trace_stopped);
                        assert!(sampler.last.as_ref().unwrap().trace.is_none());
                    }
                }
                let (count, frames, cues, patches, traces) = sampler.finish_with_trace().unwrap();
                let (old_count, old_frames, old_cues) = legacy.finish_with_cues().unwrap();
                assert_eq!((count, &frames, &cues), (old_count, &old_frames, &old_cues));
                assert_eq!(patches, vec![PatchCues::default(); frames.len()]);
                if budget == 2 {
                    assert_eq!(frames.iter().map(|f| f.at_ms).collect::<Vec<_>>(), [10, 50]);
                    assert_eq!(traces, [None, None]);
                } else {
                    assert_eq!(traces, [None, None, Some(first), None, None]);
                }
            }
        }
    }

    // Independent reference for the original frame-only selection policy.
    fn reference(frames: &[FrameFeature], start: u64, end: u64, budget: usize) -> Vec<FrameFeature> {
        if frames.len() <= budget { return frames.to_vec(); }
        if budget == 1 {
            let mut best = &frames[0];
            for frame in &frames[1..] {
                if frame.change_milli > best.change_milli { best = frame; }
            }
            return vec![best.clone()];
        }
        let mut bins: Vec<Option<FrameFeature>> = vec![None; budget - 2];
        let interior = &frames[1..frames.len() - 1];
        if !bins.is_empty() {
            for frame in interior {
                let bin = ((u128::from(frame.at_ms - start) * bins.len() as u128)
                    / u128::from(end - start)) as usize;
                if bins[bin].as_ref().map_or(true, |old| frame.change_milli > old.change_milli) {
                    bins[bin] = Some(frame.clone());
                }
            }
        }
        let mut selected = vec![frames[0].clone()];
        selected.extend(bins.into_iter().flatten());
        let mut fallback = interior.to_vec();
        fallback.sort_by_key(|f| (std::cmp::Reverse(f.change_milli), f.at_ms));
        for frame in fallback {
            if selected.len() >= budget - 1 { break; }
            if !selected.iter().any(|f| f.at_ms == frame.at_ms) { selected.push(frame); }
        }
        selected.push(frames.last().unwrap().clone());
        selected.sort_by_key(|f| f.at_ms);
        selected
    }

    #[test]
    fn cue_sampling_matches_independent_frame_only_reference() {
        for stride in [1u64, 17, 300] {
            let frames: Vec<_> = (0u64..1000).map(|i| {
                let at = i * stride + if i >= 500 { 1000 } else { 0 };
                frame(at, ((i.wrapping_mul(73) ^ (i >> 3)) % 1001) as u16)
            }).collect();
            let end = frames.last().unwrap().at_ms + 1;
            for budget in [1, 2, 3, 8, 48] {
                let mut sampler = ReviewSampler::new(0, end, budget).unwrap();
                for (i, frame) in frames.iter().enumerate() {
                    let gap = if i == 0 { None } else { Some(frame.at_ms - frames[i - 1].at_ms) };
                    let cue = gap.filter(|d| *d <= 250).map(|elapsed_ms| RegionCue {
                        dx_px: -4, dy_px: 0, change_milli: 10, elapsed_ms,
                    });
                    assert!(sampler.push_with_cue(frame.clone(), cue));
                }
                let (count, chosen, cues) = sampler.finish_with_cues().unwrap();
                assert_eq!(count, frames.len() as u64);
                assert_eq!(chosen, reference(&frames, 0, end, budget));
                assert_eq!(chosen.len(), cues.len());
            }
        }
    }
}
