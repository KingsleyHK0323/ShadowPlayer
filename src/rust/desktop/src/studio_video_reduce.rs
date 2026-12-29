//! Bounded, deterministic review sampling of a fully processed clip.
//! OpenAI-Codex_VideoHost52

use super::video_features::FrameFeature;

pub(super) struct ReviewSampler {
    start: u64, end: u64, budget: usize, count: u64,
    first: Option<FrameFeature>, last: Option<FrameFeature>, best: Option<FrameFeature>,
    small: Option<Vec<FrameFeature>>, bins: Vec<Option<FrameFeature>>,
    // A bounded fallback fills empty time windows in sparse VFR streams.
    fallback: Vec<FrameFeature>,
}

impl ReviewSampler {
    pub fn new(start: u64, end: u64, budget: usize) -> Option<Self> {
        if start >= end || !(1..=48).contains(&budget) { return None; }
        Some(Self { start, end, budget, count: 0, first: None, last: None, best: None,
            small: Some(Vec::with_capacity(budget)), bins: vec![None; budget.saturating_sub(2)],
            fallback: Vec::with_capacity(budget) })
    }

    fn better(old: &Option<FrameFeature>, new: &FrameFeature) -> bool {
        old.as_ref().map_or(true, |o| new.change_milli > o.change_milli)
    }

    pub fn push(&mut self, frame: FrameFeature) -> bool {
        if !frame.valid() || frame.at_ms < self.start || frame.at_ms >= self.end
            || self.last.as_ref().is_some_and(|last| last.at_ms >= frame.at_ms) { return false; }
        self.count += 1;
        if let Some(small) = self.small.as_mut() {
            if small.len() < self.budget { small.push(frame.clone()); } else { self.small = None; }
        }
        if Self::better(&self.best, &frame) { self.best = Some(frame.clone()); }
        if self.first.is_none() { self.first = Some(frame.clone()); }
        if let Some(previous) = self.last.replace(frame) {
            // The first and last frames are always reserved when the budget permits.
            if self.count > 2 && !self.bins.is_empty() {
                let bin = ((u128::from(previous.at_ms - self.start) * self.bins.len() as u128)
                    / u128::from(self.end - self.start)) as usize;
                if Self::better(&self.bins[bin], &previous) { self.bins[bin] = Some(previous.clone()); }
                let position = self.fallback.iter().position(|f|
                    (previous.change_milli, std::cmp::Reverse(previous.at_ms)) >
                    (f.change_milli, std::cmp::Reverse(f.at_ms))).unwrap_or(self.fallback.len());
                if position < self.budget {
                    self.fallback.insert(position, previous);
                    self.fallback.truncate(self.budget);
                }
            }
        }
        true
    }

    pub fn finish(self) -> Option<(u64, Vec<FrameFeature>)> {
        if self.count == 0 { return None; }
        if let Some(small) = self.small { return Some((self.count, small)); }
        // One slot cannot contain both endpoints. Earliest wins a change tie.
        if self.budget == 1 { return Some((self.count, vec![self.best?])); }
        let mut out = vec![self.first?];
        let last = self.last?;
        out.extend(self.bins.into_iter().flatten());
        for frame in self.fallback {
            if out.len() >= self.budget - 1 { break; }
            if !out.iter().any(|f| f.at_ms == frame.at_ms) { out.push(frame); }
        }
        out.push(last);
        out.sort_by_key(|f| f.at_ms);
        if out.len() != self.budget { return None; }
        Some((self.count, out))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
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
}
