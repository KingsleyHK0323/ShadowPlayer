//! Monotonic, latest-frame-only analysis scheduling.
//!
//! OpenAI-Codex_native111_clock
//! OpenAI-Codex_FrameAge

const NS_PER_SECOND: u128 = 1_000_000_000;

/// Requested rates. Validate even publicly constructed values at the boundary.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Rates {
    pub key: u16,
    pub full: u16,
}

impl Rates {
    pub fn new(key: u16, full: u16) -> Result<Self, &'static str> {
        if !(30..=360).contains(&key) || !(30..=360).contains(&full) || full > key {
            return Err("rates must be 30..=360 Hz and full must not exceed key");
        }
        Ok(Self { key, full })
    }

    pub fn preset(index: usize) -> Option<Self> {
        const PRESETS: [(u16, u16); 7] = [
            (30, 30), (60, 30), (90, 45), (120, 60),
            (144, 72), (240, 120), (360, 180),
        ];
        PRESETS.get(index).and_then(|&(key, full)| Self::new(key, full).ok())
    }
}

impl Default for Rates {
    fn default() -> Self {
        Self { key: 60, full: 30 }
    }
}

/// A request to analyze the newly observed frame. Full always implies key.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Due {
    pub key: bool,
    pub full: bool,
}

/// Cumulative measurements for the current generation.
///
/// Rates count completed work reported by the caller, not requested ticks.
/// Skipped counts unselected, abandoned, expired, and source-reported dropped frames.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Stats {
    pub key_hz: f64,
    pub full_hz: f64,
    pub skipped: u64,
    pub received_hz: f64,
    pub received: u64,
    pub key_count: u64,
    pub full_count: u64,
    pub source_dropped: u64,
    pub abandoned: u64,
    pub rejected: u64,
    pub expired: u64,
}

/// A generation is started once. Stop, clock rollback, or frame rollback
/// invalidates it; resumption requires a strictly newer generation.
#[derive(Debug)]
pub struct Cadence {
    rates: Option<Rates>,
    generation: Option<u64>,
    active: bool,
    start_ns: u64,
    last_now_ns: u64,
    last_frame: Option<u64>,
    last_capture_ns: Option<u64>,
    key_tick: Option<u128>,
    full_tick: Option<u128>,
    pending: Option<(u64, Due)>,
    received: u64,
    key_count: u64,
    full_count: u64,
    unselected: u64,
    source_dropped: u64,
    abandoned: u64,
    rejected: u64,
    expired: u64,
    last_report_ns: u64,
}

impl Cadence {
    pub fn new(rates: Rates) -> Self {
        Self {
            rates: Rates::new(rates.key, rates.full).ok(),
            generation: None,
            active: false,
            start_ns: 0,
            last_now_ns: 0,
            last_frame: None,
            last_capture_ns: None,
            key_tick: None,
            full_tick: None,
            pending: None,
            received: 0,
            key_count: 0,
            full_count: 0,
            unselected: 0,
            source_dropped: 0,
            abandoned: 0,
            rejected: 0,
            expired: 0,
            last_report_ns: 0,
        }
    }

    /// Start with a strictly newer generation and a monotonic timestamp.
    /// Invalid manually constructed rates leave this scheduler inactive.
    pub fn start(&mut self, generation: u64, now_ns: u64) {
        if self.rates.is_none() || self.generation.is_some_and(|previous| generation <= previous) {
            return;
        }
        if self.generation.is_some() && now_ns < self.last_now_ns {
            self.rejected = self.rejected.saturating_add(1);
            self.stop();
            return;
        }
        self.generation = Some(generation);
        self.active = true;
        self.start_ns = now_ns;
        self.last_now_ns = now_ns;
        self.last_frame = None;
        self.last_capture_ns = None;
        self.key_tick = None;
        self.full_tick = None;
        self.pending = None;
        self.received = 0;
        self.key_count = 0;
        self.full_count = 0;
        self.unselected = 0;
        self.source_dropped = 0;
        self.abandoned = 0;
        self.rejected = 0;
        self.expired = 0;
        self.last_report_ns = now_ns;
    }

    /// Revoke the current generation, including any outstanding work.
    pub fn stop(&mut self) {
        self.active = false;
        if self.pending.take().is_some() {
            self.abandoned = self.abandoned.saturating_add(1);
        }
    }

    /// Observe a newly received frame. The caller must supply fresh frames
    /// from the current generation. Use observe_captured for age validation.
    pub fn observe(&mut self, generation: u64, frame_id: u64, now_ns: u64) -> Due {
        self.observe_inner(generation, frame_id, now_ns, None)
    }

    /// Reject frames captured before this generation, in the future, out of
    /// capture order, or older than the caller's explicit freshness limit.
    pub fn observe_captured(
        &mut self,
        generation: u64,
        frame_id: u64,
        captured_at_ns: u64,
        now_ns: u64,
        max_age_ns: u64,
    ) -> Due {
        self.observe_inner(generation, frame_id, now_ns, Some((captured_at_ns, max_age_ns)))
    }

    fn observe_inner(
        &mut self,
        generation: u64,
        frame_id: u64,
        now_ns: u64,
        capture: Option<(u64, u64)>,
    ) -> Due {
        let none = Due::default();
        if !self.active || self.generation != Some(generation) {
            return none;
        }
        if now_ns < self.last_now_ns || self.last_frame.is_some_and(|id| frame_id < id) {
            self.rejected = self.rejected.saturating_add(1);
            self.stop();
            return none;
        }
        self.last_now_ns = now_ns;
        if self.last_frame == Some(frame_id) {
            return none;
        }
        self.last_frame = Some(frame_id);
        if self.pending.take().is_some() {
            self.abandoned = self.abandoned.saturating_add(1);
        }
        if let Some((captured_at_ns, max_age_ns)) = capture {
            if captured_at_ns < self.start_ns
                || captured_at_ns > now_ns
                || self.last_capture_ns.is_some_and(|previous| captured_at_ns < previous)
            {
                self.rejected = self.rejected.saturating_add(1);
                return none;
            }
            if now_ns - captured_at_ns > max_age_ns {
                self.rejected = self.rejected.saturating_add(1);
                self.expired = self.expired.saturating_add(1);
                return none;
            }
            self.last_capture_ns = Some(captured_at_ns);
        }
        self.received = self.received.saturating_add(1);
        let Some(rates) = self.rates else { return none };
        let elapsed = u128::from(now_ns - self.start_ns);
        // Integer rational ticks avoid accumulating rounded interval errors.
        let key_tick = elapsed * u128::from(rates.key) / NS_PER_SECOND;
        if self.key_tick.is_some_and(|previous| key_tick <= previous) {
            self.unselected = self.unselected.saturating_add(1);
            return none;
        }
        let full_tick = elapsed * u128::from(rates.full) / NS_PER_SECOND;
        let full = self.full_tick.map_or(true, |previous| full_tick > previous);
        self.key_tick = Some(key_tick);
        if full {
            self.full_tick = Some(full_tick);
        }
        let due = Due { key: true, full };
        self.pending = Some((frame_id, due));
        due
    }

    /// Report actual completion once for the latest issued frame. Late,
    /// duplicate, revoked, or unsupported completions are ignored.
    pub fn complete(&mut self, generation: u64, frame_id: u64, key: bool, full: bool) -> bool {
        if !self.active || self.generation != Some(generation) || (full && !key) {
            return false;
        }
        let Some((pending_id, due)) = self.pending else { return false };
        if pending_id != frame_id || (key && !due.key) || (full && !due.full) {
            return false;
        }
        self.pending = None;
        if !key {
            self.abandoned = self.abandoned.saturating_add(1);
        }
        if key {
            self.key_count = self.key_count.saturating_add(1);
        }
        if full {
            self.full_count = self.full_count.saturating_add(1);
        }
        true
    }

    /// Discard an issued analysis that exceeded its freshness limit.
    /// Only the current pending frame may be discarded, and only once.
    pub fn expire(&mut self, generation: u64, frame_id: u64) -> bool {
        if !self.active || self.generation != Some(generation)
            || !self.pending.is_some_and(|(id, _)| id == frame_id)
        {
            return false;
        }
        self.pending = None;
        self.expired = self.expired.saturating_add(1);
        true
    }

    /// Record drops explicitly reported by the capture source.
    pub fn report_dropped(&mut self, generation: u64, count: u64) {
        if self.active && self.generation == Some(generation) {
            self.source_dropped = self.source_dropped.saturating_add(count);
        }
    }

    /// Return cumulative observed rates; reporting cadence is independent of
    /// analysis cadence. After stop, elapsed time is frozen at the last input.
    pub fn stats(&self, now_ns: u64) -> Stats {
        let Some(_) = self.generation else { return Stats::default() };
        let end_ns = if self.active { now_ns.max(self.last_now_ns) } else { self.last_now_ns };
        let elapsed_ns = end_ns.saturating_sub(self.start_ns);
        let hz = |count: u64| {
            if elapsed_ns == 0 { 0.0 } else { count as f64 * NS_PER_SECOND as f64 / elapsed_ns as f64 }
        };
        Stats {
            key_hz: hz(self.key_count),
            full_hz: hz(self.full_count),
            skipped: self.unselected.saturating_add(self.source_dropped)
                .saturating_add(self.abandoned).saturating_add(self.expired),
            received_hz: hz(self.received),
            received: self.received,
            key_count: self.key_count,
            full_count: self.full_count,
            source_dropped: self.source_dropped,
            abandoned: self.abandoned,
            rejected: self.rejected,
            expired: self.expired,
        }
    }

    /// Publish at most once per elapsed second, independently of analysis.
    /// Missed reports are discarded rather than replayed.
    pub fn take_stats(&mut self, now_ns: u64) -> Option<Stats> {
        if !self.active {
            return None;
        }
        if now_ns < self.last_now_ns {
            self.rejected = self.rejected.saturating_add(1);
            self.stop();
            return None;
        }
        self.last_now_ns = now_ns;
        if now_ns.saturating_sub(self.last_report_ns) < NS_PER_SECOND as u64 {
            return None;
        }
        self.last_report_ns = now_ns;
        Some(self.stats(now_ns))
    }

    /// Time until the next key tick. No catch-up work is emitted.
    pub fn next_delay_ns(&self, now_ns: u64) -> Option<u64> {
        if !self.active || now_ns < self.last_now_ns {
            return None;
        }
        let rates = self.rates?;
        let Some(tick) = self.key_tick else { return Some(0) };
        let next_offset = ((tick + 1) * NS_PER_SECOND + u128::from(rates.key) - 1)
            / u128::from(rates.key);
        let deadline = u128::from(self.start_ns) + next_offset;
        if deadline > u128::from(u64::MAX) {
            return None;
        }
        Some((deadline as u64).saturating_sub(now_ns))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn presets_and_bounds() {
        let expected = [(30, 30), (60, 30), (90, 45), (120, 60), (144, 72), (240, 120), (360, 180)];
        for (index, (key, full)) in expected.into_iter().enumerate() {
            assert_eq!(Rates::preset(index), Some(Rates { key, full }));
        }
        assert_eq!(Rates::preset(7), None);
        assert_eq!(Rates::default(), Rates { key: 60, full: 30 });
        assert!(Rates::new(360, 360).is_ok());
        assert!(Rates::new(29, 30).is_err());
        assert!(Rates::new(361, 30).is_err());
        assert!(Rates::new(60, 61).is_err());
        assert!(Rates::new(60, 0).is_err());
        let mut invalid = Cadence::new(Rates { key: 0, full: u16::MAX });
        invalid.start(1, 0);
        assert_eq!(invalid.observe(1, 0, 0), Due::default());
        assert_eq!(invalid.next_delay_ns(0), None);
    }

    #[test]
    fn exact_rational_ticks_do_not_accumulate_rounding() {
        for rate in [60, 90, 144, 360] {
            let mut cadence = Cadence::new(Rates::new(rate, rate).unwrap());
            cadence.start(1, 0);
            for tick in 0..=u64::from(rate) * 3 {
                let at = (tick * 1_000_000_000 + u64::from(rate) - 1) / u64::from(rate);
                let due = cadence.observe(1, tick, at);
                assert_eq!(due, Due { key: true, full: true });
                assert!(cadence.complete(1, tick, true, true));
            }
            let stats = cadence.stats(3_000_000_000);
            assert_eq!(stats.key_count, u64::from(rate) * 3 + 1);
            assert_eq!(stats.full_count, stats.key_count);
        }
    }

    #[test]
    fn non_divisor_full_only_runs_with_key() {
        let mut cadence = Cadence::new(Rates::new(61, 37).unwrap());
        cadence.start(4, 0);
        let mut key = 0;
        let mut full = 0;
        for tick in 0..=61 {
            let at = (tick * 1_000_000_000 + 60) / 61;
            let due = cadence.observe(4, tick, at);
            assert!(!due.full || due.key);
            if due.key { key += 1; }
            if due.full { full += 1; }
        }
        assert_eq!((key, full), (62, 38));
    }

    #[test]
    fn duplicates_and_late_frames_never_catch_up() {
        let mut cadence = Cadence::new(Rates::default());
        cadence.start(2, 100);
        assert_eq!(cadence.next_delay_ns(100), Some(0));
        assert_eq!(cadence.observe(2, 10, 100), Due { key: true, full: true });
        assert_eq!(cadence.next_delay_ns(100), Some(16_666_667));
        assert_eq!(cadence.observe(2, 10, 1_000_000_100), Due::default());
        assert_eq!(cadence.observe(2, 11, 1_000_000_100), Due { key: true, full: true });
        assert_eq!(cadence.observe(2, 12, 1_000_000_100), Due::default());
        assert_eq!(cadence.next_delay_ns(1_000_000_100), Some(16_666_667));
    }

    #[test]
    fn generations_and_rollbacks_fail_closed() {
        let mut cadence = Cadence::new(Rates::default());
        cadence.start(5, 100);
        cadence.observe(5, 3, 120);
        assert_eq!(cadence.observe(4, 99, 1), Due::default());
        assert_eq!(cadence.observe(5, 2, 121), Due::default());
        assert!(!cadence.complete(5, 3, true, true));
        cadence.start(5, 122);
        assert_eq!(cadence.observe(5, 4, 123), Due::default());
        cadence.start(6, 122);
        assert!(cadence.observe(6, 0, 130).key);
        assert_eq!(cadence.observe(6, 1, 129), Due::default());
        assert_eq!(cadence.next_delay_ns(130), None);
        cadence.start(7, 131);
        assert!(cadence.observe(7, 0, 131).key);
        cadence.start(8, 130);
        assert_eq!(cadence.observe(7, 1, 132), Due::default());
        cadence.start(8, 132);
        assert!(cadence.observe(8, 0, 132).key);
        cadence.stop();
        assert_eq!(cadence.observe(7, 1, 200), Due::default());
    }

    #[test]
    fn captured_age_and_order_are_checked() {
        let mut cadence = Cadence::new(Rates::default());
        cadence.start(1, 100);
        assert_eq!(cadence.observe_captured(1, 1, 99, 110, 20), Due::default());
        assert_eq!(cadence.observe_captured(1, 2, 120, 110, 20), Due::default());
        assert_eq!(cadence.observe_captured(1, 3, 100, 130, 20), Due::default());
        assert!(cadence.observe_captured(1, 4, 130, 130, 20).key);
        assert_eq!(cadence.observe_captured(1, 5, 129, 131, 20), Due::default());
        assert_eq!(cadence.observe_captured(1, 5, 131, 132, 20), Due::default());
        assert_eq!(cadence.stats(132).rejected, 4);
    }

    #[test]
    fn capture_and_completion_expiry_are_bounded_and_generation_scoped() {
        let mut cadence = Cadence::new(Rates::default());
        cadence.start(1, 100);
        assert!(cadence.observe_captured(1, 1, 100, 120, 20).key);
        assert!(!cadence.expire(2, 1));
        assert!(!cadence.expire(1, 2));
        assert!(cadence.expire(1, 1));
        assert!(!cadence.expire(1, 1));
        assert!(!cadence.complete(1, 1, true, true));
        assert_eq!(cadence.observe_captured(1, 2, 121, 142, 20), Due::default());
        let stats = cadence.stats(142);
        assert_eq!((stats.expired, stats.rejected, stats.skipped, stats.key_count), (2, 1, 2, 0));
        cadence.stop();
        assert!(!cadence.expire(1, 2));
        cadence.start(2, 200);
        assert!(!cadence.expire(1, 3));
        assert!(cadence.observe_captured(2, 3, 200, 200, 20).key);
        assert!(!cadence.expire(1, 3));
        assert!(cadence.complete(2, 3, true, true));
        assert_eq!(cadence.stats(200).expired, 0);
    }

    #[test]
    fn rate_change_cannot_complete_a_previous_generation() {
        let mut cadence = Cadence::new(Rates::default());
        cadence.start(1, 0);
        assert!(cadence.observe_captured(1, 1, 0, 0, 10).key);
        cadence.stop();
        let mut changed = Cadence::new(Rates::new(360, 180).unwrap());
        changed.start(2, 100);
        assert!(changed.observe_captured(2, 1, 100, 100, 10).key);
        assert!(!changed.complete(1, 1, true, true));
        assert!(!changed.expire(1, 1));
        assert!(changed.complete(2, 1, true, true));
        assert_eq!(changed.stats(100).key_count, 1);
    }

    #[test]
    fn statistics_count_only_reported_completions_and_drops() {
        let mut cadence = Cadence::new(Rates::default());
        cadence.start(1, 0);
        assert!(cadence.observe(1, 1, 0).full);
        assert!(!cadence.complete(1, 1, false, true));
        assert!(cadence.complete(1, 1, true, true));
        assert!(!cadence.complete(1, 1, true, true));
        assert!(!cadence.observe(1, 2, 1).key);
        assert!(cadence.observe(1, 3, 20_000_000).key);
        assert!(cadence.observe(1, 4, 40_000_000).key);
        assert!(!cadence.complete(1, 3, true, false));
        assert!(cadence.complete(1, 4, true, true));
        cadence.report_dropped(2, 99);
        cadence.report_dropped(1, 3);
        let stats = cadence.stats(1_000_000_000);
        assert_eq!((stats.received, stats.key_count, stats.full_count), (4, 2, 2));
        assert_eq!((stats.skipped, stats.source_dropped, stats.abandoned), (5, 3, 1));
        assert_eq!((stats.received_hz, stats.key_hz, stats.full_hz), (4.0, 2.0, 2.0));
        cadence.stop();
        assert_eq!(cadence.stats(2_000_000_000), cadence.stats(1_000_000_000));
    }

    #[test]
    fn reports_are_one_hz_and_do_not_replay_missed_seconds() {
        let mut cadence = Cadence::new(Rates::default());
        cadence.start(1, 10);
        assert!(cadence.take_stats(1_000_000_009).is_none());
        assert!(cadence.take_stats(1_000_000_010).is_some());
        assert!(cadence.take_stats(1_000_000_011).is_none());
        assert!(cadence.take_stats(2_000_000_009).is_none());
        assert!(cadence.take_stats(5_000_000_010).is_some());
        assert!(cadence.take_stats(5_000_000_011).is_none());
        assert!(cadence.take_stats(4_000_000_010).is_none());
        assert_eq!(cadence.next_delay_ns(5_000_000_011), None);
    }

    #[test]
    fn timestamps_near_integer_limit_do_not_overflow() {
        let mut cadence = Cadence::new(Rates::new(360, 360).unwrap());
        cadence.start(u64::MAX, u64::MAX - 1);
        assert!(cadence.observe(u64::MAX, u64::MAX, u64::MAX - 1).full);
        assert_eq!(cadence.next_delay_ns(u64::MAX - 1), None);
        assert_eq!(cadence.observe(u64::MAX, u64::MAX, u64::MAX), Due::default());
        cadence.stop();
        cadence.start(0, 0);
        assert_eq!(cadence.observe(0, 0, 0), Due::default());
    }
}
