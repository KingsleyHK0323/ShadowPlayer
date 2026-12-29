//! Numeric Signal Catch practice and a frozen, local PlayStyle predictor.
//! OpenAI-Codex_Practice
//! OpenAI-Codex_SampleLedger
//! OpenAI-Codex_TrainReady
//! OpenAI-Codex_PracticeFeedbackAF

use serde_json::{json, Value};

const WIDTH: f64 = 480.0;
const HEIGHT: f64 = 300.0;
const HALF: f64 = 32.0;
const PAD_Y: f64 = 268.0;
const PAD_CENTER_Y: f64 = PAD_Y + 5.5;
const RADIUS: f64 = 9.0;
const COURSE: [f64; 10] = [80.0, 391.0, 185.0, 359.0, 41.0, 274.0, 441.0, 100.0, 354.0, 65.0];
const CAPACITY: usize = 2048;
const MIN_SAMPLES: usize = 12;
const MAX_GAP_MS: u64 = 100;

#[derive(Clone, Copy, Debug, PartialEq)]
enum Action {
    Discrete(i32),
    Analog(f64),
}

impl Action {
    fn value(self) -> f64 {
        match self {
            Self::Discrete(value) => f64::from(value),
            Self::Analog(value) => value,
        }
    }

    fn valid(self) -> bool {
        match self {
            Self::Discrete(value) => (-1..=1).contains(&value),
            Self::Analog(value) => value.is_finite() && (-1.0..=1.0).contains(&value),
        }
    }

    fn json(self) -> Value {
        match self {
            Self::Discrete(value) => json!(value),
            Self::Analog(value) => json!(value),
        }
    }

    fn released(self) -> Self {
        match self {
            Self::Discrete(_) => Self::Discrete(0),
            Self::Analog(_) => Self::Analog(0.0),
        }
    }
}

// OpenAI-Codex_SampleLedger: provenance belongs only to recorded samples.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum SampleSource {
    Keyboard,
    Pointer,
    Controller,
    Unknown,
}

impl SampleSource {
    fn name(self) -> &'static str {
        match self {
            Self::Keyboard => "manual_keyboard",
            Self::Pointer => "manual_pointer",
            Self::Controller => "manual_game_controller",
            Self::Unknown => "unknown",
        }
    }
}

#[derive(Clone, Copy, Debug)]
struct SampleRecord {
    id: u64,
    source: SampleSource,
}

// Validate the same ledger for readiness and for a returned training result.
fn valid_record(sample: &Sample, previous_id: u64) -> Option<SampleRecord> {
    let record = sample.record?;
    if record.id <= previous_id || !sample.action.valid()
        || !sample.time.is_finite() || !sample.dx.is_finite() || !sample.dy.is_finite() || sample.dy < 0.0
        || !matches!((record.source, sample.action),
            (SampleSource::Keyboard | SampleSource::Pointer, Action::Discrete(_))
            | (SampleSource::Controller, Action::Analog(_))
            | (SampleSource::Unknown, _))
    {
        return None;
    }
    Some(record)
}

// Compare only finite floating-point values, within two representable steps.
fn same_float(value: &Value, expected: f64) -> bool {
    if !value.is_f64() || !expected.is_finite() { return false; }
    let Some(actual) = value.as_f64() else { return false };
    if !actual.is_finite() { return false; }
    if actual == expected { return true; }
    fn ordered_bits(value: f64) -> u64 {
        let bits = value.to_bits();
        if bits >> 63 != 0 { !bits } else { bits | (1_u64 << 63) }
    }
    ordered_bits(actual).abs_diff(ordered_bits(expected)) <= 2
}

#[derive(Clone, Copy, Debug)]
struct Sample {
    time: f64,
    dx: f64,
    dy: f64,
    action: Action,
    record: Option<SampleRecord>,
}

impl Sample {
    fn distance(self, dx: f64, dy: f64) -> f64 {
        let x = (self.dx - dx) / 48.0;
        let y = (self.dy - dy) / 120.0;
        x * x + y * y
    }

    fn json(self) -> Value {
        json!([self.time, self.dx, self.dy, self.action.json()])
    }
}

// No serialization or allocation is needed to inspect the current ledger.
fn training_variety(samples: &[Sample]) -> Option<bool> {
    if !(MIN_SAMPLES..=CAPACITY).contains(&samples.len()) { return None; }
    let first = samples.first()?;
    let first_action = first.action.value();
    let mut previous_id = 0;
    let mut previous_time = first.time;
    let mut varied = false;
    for sample in samples {
        let record = valid_record(sample, previous_id)?;
        if sample.time < previous_time || !(sample.time - first.time).is_finite() { return None; }
        previous_id = record.id;
        previous_time = sample.time;
        // Discrete and continuous zero are the same numerical action.
        varied |= sample.action.value() != first_action;
    }
    Some(varied)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Support {
    Supported,
    Untrained,
    Insufficient,
    Conflicting,
}

// Match PlayStyle's support ellipse, inclusive nearest-neighbor ties and abstention.
fn predict(model: &[Sample], dx: f64, dy: f64) -> (Option<f64>, Support) {
    if model.is_empty() {
        return (None, Support::Untrained);
    }
    if !dx.is_finite() || !dy.is_finite() || dy < 0.0 {
        return (None, Support::Insufficient);
    }
    let mut distances: Vec<f64> = model.iter().map(|s| s.distance(dx, dy))
        .filter(|distance| *distance <= 1.0).collect();
    if distances.len() < 3 {
        return (None, Support::Insufficient);
    }
    let index = distances.len().min(7) - 1;
    let (_, cutoff, _) = distances.select_nth_unstable_by(index, f64::total_cmp);
    let cutoff = *cutoff;
    let continuous = model.iter().any(|s| matches!(s.action, Action::Analog(_)));
    if continuous {
        let mut weight_sum = 0.0;
        let mut weighted = 0.0;
        for sample in model {
            let distance = sample.distance(dx, dy);
            if distance <= cutoff {
                let weight = 1.0 / (0.04 + distance);
                weight_sum += weight;
                weighted += weight * sample.action.value();
            }
        }
        if weight_sum <= 0.0 {
            return (None, Support::Insufficient);
        }
        let prediction = (weighted / weight_sum).clamp(-1.0, 1.0);
        let (mut negatives, mut positives) = (0, 0);
        let (mut negative_strength, mut positive_strength) = (0.0_f64, 0.0_f64);
        for sample in model.iter().filter(|s| s.dx == dx && s.dy == dy) {
            let action = sample.action.value();
            if action <= -0.5 {
                negatives += 1;
                negative_strength += action.abs();
            }
            if action >= 0.5 {
                positives += 1;
                positive_strength += action;
            }
        }
        if negatives >= 3 && positives >= 3 {
            let majority = negative_strength.max(positive_strength)
                / (negative_strength + positive_strength);
            if majority < 0.8 {
                return (None, Support::Conflicting);
            }
        }
        return (Some(prediction), Support::Supported);
    }

    let mut votes = [0.0_f64; 3];
    for sample in model {
        let distance = sample.distance(dx, dy);
        if distance <= cutoff {
            if let Action::Discrete(action) = sample.action {
                votes[(action + 1) as usize] += 1.0 / (0.04 + distance);
            }
        }
    }
    // Retain the first maximum, as Python's ordered vote table does.
    let mut winner = 0;
    for index in 1..3 {
        if votes[index] > votes[winner] {
            winner = index;
        }
    }
    if votes[winner] >= 0.6 * votes.iter().sum::<f64>() {
        (Some(winner as f64 - 1.0), Support::Supported)
    } else {
        (None, Support::Conflicting)
    }
}

/// A normalized, read-only view. Unsupported imitation uses neutral input.
#[derive(Clone, Copy, Debug)]
pub struct PracticeView {
    pub player_x: f32,
    pub object_x: f32,
    pub object_y: f32,
    pub samples: i32,
    pub hits: i32,
    pub rounds: i32,
    pub running: bool,
    pub paused: bool,
    pub trained: bool,
    pub unsupported: bool,
    pub imitation_conflict: bool,
    pub imitation_supported: i32,
    pub imitation_insufficient: i32,
    pub imitation_conflicting: i32,
    pub teach_pending: bool,
}

/// The host owns consent, focus and input. Pausing must follow loss of focus.
/// Only explicit Teach input records examples; the installed model is separate.
pub struct Practice {
    rows: Vec<Sample>,
    model: Vec<Sample>,
    model_rows: Value,
    input: Option<Action>,
    input_source: SampleSource,
    next_sample_id: u64,
    x: f64,
    y: f64,
    time: f64,
    drops: usize,
    hits: i32,
    rounds: i32,
    running: bool,
    paused: bool,
    imitate: bool,
    replace_pending: bool,
    support: Support,
    imitation_counts: [i32; 3],
}

impl Default for Practice {
    fn default() -> Self {
        Self {
            rows: Vec::new(),
            model: Vec::new(),
            model_rows: json!([]),
            input: Some(Action::Discrete(0)),
            input_source: SampleSource::Unknown,
            next_sample_id: 1,
            x: WIDTH / 2.0,
            y: 18.0,
            time: 0.0,
            drops: 0,
            hits: 0,
            rounds: 0,
            running: false,
            paused: false,
            imitate: false,
            replace_pending: false,
            support: Support::Untrained,
            imitation_counts: [0; 3],
        }
    }
}

impl Practice {
    /// Start only after host consent. A new Teach round replaces rows on its first valid tick.
    pub fn start(&mut self, imitate: bool) -> bool {
        if self.running || (imitate && self.model.is_empty()) {
            return false;
        }
        self.x = WIDTH / 2.0;
        self.y = 18.0;
        self.time = 0.0;
        self.drops = 0;
        self.hits = 0;
        self.running = true;
        self.paused = false;
        self.imitate = imitate;
        self.replace_pending = !imitate;
        self.input = Some(Action::Discrete(0));
        self.input_source = SampleSource::Unknown;
        self.support = Support::Untrained;
        self.imitation_counts = [0; 3];
        true
    }

    pub fn stop(&mut self) {
        self.running = false;
        self.paused = false;
        self.input = Some(Action::Discrete(0));
        self.input_source = SampleSource::Unknown;
        self.replace_pending = false;
    }

    pub fn pause(&mut self, paused: bool) {
        if self.running {
            self.paused = paused;
            if paused {
                self.input = self.input.map(Action::released);
                // A host-forced release is not a fresh device observation.
                self.input_source = SampleSource::Unknown;
            }
        }
    }

    pub fn set_input(&mut self, action: i32) {
        if !self.running || self.paused { return; }
        self.input = if (-1..=1).contains(&action) { Some(Action::Discrete(action)) } else { None };
        self.input_source = SampleSource::Unknown;
    }

    /// Accept a verified keyboard or shared-pointer event from the host.
    pub fn set_manual_input(&mut self, action: i32, keyboard: bool) {
        if !self.running || self.paused { return; }
        self.set_input(action);
        if self.input.is_some() {
            self.input_source = if keyboard { SampleSource::Keyboard } else { SampleSource::Pointer };
        }
    }

    /// Preserve the floating-point label, including 0.0. Invalid input is not a label.
    pub fn set_analog(&mut self, action: f64) {
        if !self.running || self.paused { return; }
        self.input = if action.is_finite() && (-1.0..=1.0).contains(&action) {
            Some(Action::Analog(action))
        } else {
            None
        };
        self.input_source = if self.input.is_some() { SampleSource::Controller } else { SampleSource::Unknown };
    }

    /// `elapsed_ms` is the increment since the previous tick, never a timestamp.
    /// A delayed frame pauses rather than inventing elapsed samples.
    pub fn tick(&mut self, elapsed_ms: u64) {
        if !self.running || self.paused || elapsed_ms == 0 {
            return;
        }
        if elapsed_ms > MAX_GAP_MS {
            self.pause(true);
            return;
        }
        let dx = COURSE[self.drops] - self.x;
        let dy = (PAD_CENTER_Y - self.y).max(0.0);
        let action = if self.imitate {
            let (prediction, support) = predict(&self.model, dx, dy);
            self.support = support;
            // Count only the prediction actually used by this advancing tick.
            let index = match support {
                Support::Supported => Some(0),
                Support::Insufficient => Some(1),
                Support::Conflicting => Some(2),
                Support::Untrained => None,
            };
            if let Some(index) = index {
                self.imitation_counts[index] = self.imitation_counts[index].saturating_add(1);
            }
            prediction.unwrap_or(0.0)
        } else {
            let Some(input) = self.input else {
                self.paused = true;
                return;
            };
            if self.next_sample_id == u64::MAX {
                self.pause(true);
                return;
            }
            if self.replace_pending {
                self.rows.clear();
                self.replace_pending = false;
            }
            if self.rows.len() >= CAPACITY {
                self.stop();
                return;
            }
            let record = SampleRecord { id: self.next_sample_id, source: self.input_source };
            self.rows.push(Sample { time: self.time, dx, dy, action: input, record: Some(record) });
            self.next_sample_id += 1;
            input.value()
        };
        let dt = elapsed_ms as f64 / 1000.0;
        self.time += dt;
        self.x = (self.x + action * 360.0 * dt).clamp(HALF, WIDTH - HALF);
        self.y += (156.0 + self.drops as f64 * 9.0) * dt;
        if self.y + RADIUS >= PAD_Y {
            self.hits += if (COURSE[self.drops] - self.x).abs() <= HALF { 1 } else { 0 };
            self.drops += 1;
            self.y = 18.0;
            if self.drops == COURSE.len() {
                self.rounds = self.rounds.saturating_add(1);
                self.stop();
            }
        }
    }

    /// Whether the current demonstration can be trained, without consulting the installed model.
    pub fn training_ready(&self) -> bool {
        !self.replace_pending && training_variety(&self.rows) == Some(true)
    }

    /// Whether a complete, valid demonstration still needs a different action.
    pub fn samples_need_variety(&self) -> bool {
        !self.replace_pending && training_variety(&self.rows) == Some(false)
    }

    /// Raw examples for the host's train operation, independent of the installed model.
    pub fn rows(&self) -> Value {
        Value::Array(self.rows.iter().map(|sample| sample.json()).collect())
    }

    /// Match a training reply to the current recorded rows in order.
    /// The host must also match the reply to its outstanding training request ID.
    pub fn training_sources(&self, returned: &Value) -> Option<Value> {
        let rows = returned.as_array()?;
        if rows.len() != self.rows.len() || training_variety(&self.rows) != Some(true) {
            return None;
        }
        let first = self.rows.first()?;
        let mut sources = Vec::with_capacity(rows.len());
        for (row, sample) in rows.iter().zip(&self.rows) {
            let record = sample.record?;
            let fields = row.as_array()?;
            if fields.len() != 4
                || !same_float(&fields[0], sample.time - first.time)
                || !same_float(&fields[1], sample.dx)
                || !same_float(&fields[2], sample.dy)
            {
                return None;
            }
            let action_matches = match sample.action {
                Action::Discrete(action) => fields[3].is_i64() && fields[3].as_i64() == Some(i64::from(action)),
                Action::Analog(action) => same_float(&fields[3], action),
            };
            if !action_matches { return None; }
            sources.push(json!(record.source.name()));
        }
        Some(Value::Array(sources))
    }

    pub fn trained_rows(&self) -> Value {
        self.model_rows.clone()
    }

    /// Validate the complete returned model before replacing any existing model.
    pub fn install_model(&mut self, rows: &Value) -> bool {
        if self.running {
            return false;
        }
        let Some(items) = rows.as_array() else { return false };
        if !(MIN_SAMPLES..=CAPACITY).contains(&items.len()) {
            return false;
        }
        let mut parsed: Vec<Sample> = Vec::with_capacity(items.len());
        for item in items {
            let Some(fields) = item.as_array() else { return false };
            if fields.len() != 4 {
                return false;
            }
            let Some(time) = fields[0].as_f64() else { return false };
            let Some(dx) = fields[1].as_f64() else { return false };
            let Some(dy) = fields[2].as_f64() else { return false };
            if !time.is_finite() || !dx.is_finite() || !dy.is_finite() || dy < 0.0
                || parsed.last().is_some_and(|last| time < last.time) {
                return false;
            }
            let action = if let Some(value) = fields[3].as_i64() {
                if !(-1..=1).contains(&value) {
                    return false;
                }
                Action::Discrete(value as i32)
            } else if let Some(value) = fields[3].as_f64() {
                if !fields[3].is_f64() || !value.is_finite() || !(-1.0..=1.0).contains(&value) {
                    return false;
                }
                Action::Analog(value)
            } else {
                return false;
            };
            parsed.push(Sample { time, dx, dy, action, record: None });
        }
        let first = parsed[0].action.value();
        if !parsed.iter().any(|sample| sample.action.value() != first) {
            return false;
        }
        self.model = parsed;
        self.model_rows = rows.clone();
        self.imitation_counts = [0; 3];
        self.support = Support::Untrained;
        true
    }

    pub fn snapshot(&self) -> PracticeView {
        let object_x = COURSE[self.drops.min(COURSE.len() - 1)];
        PracticeView {
            player_x: (self.x / WIDTH) as f32,
            object_x: (object_x / WIDTH) as f32,
            object_y: (self.y / HEIGHT) as f32,
            samples: self.rows.len() as i32,
            hits: self.hits,
            rounds: self.rounds,
            running: self.running,
            paused: self.paused,
            trained: !self.model.is_empty(),
            unsupported: self.running && !self.paused && self.imitate
                && matches!(self.support, Support::Insufficient | Support::Conflicting),
            imitation_conflict: self.running && !self.paused && self.imitate && self.support == Support::Conflicting,
            imitation_supported: self.imitation_counts[0],
            imitation_insufficient: self.imitation_counts[1],
            imitation_conflicting: self.imitation_counts[2],
            teach_pending: self.running && !self.imitate && self.replace_pending,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample(action: Action) -> Sample {
        Sample { time: 0.0, dx: 10.0, dy: 20.0, action, record: None }
    }

    fn model_rows() -> Value {
        Value::Array((0..12).map(|i| json!([i as f64 * 0.035, 10.0, 20.0,
            if i < 6 { -1 } else { 1 }])).collect())
    }

    #[test]
    fn readiness_requires_enough_distinct_recorded_actions() {
        let mut practice = Practice::default();
        assert!(!practice.training_ready() && !practice.samples_need_variety());
        assert!(practice.start(false));
        practice.set_manual_input(-1, true);
        for _ in 0..MIN_SAMPLES - 1 { practice.tick(1); }
        assert!(!practice.training_ready() && !practice.samples_need_variety());
        practice.tick(1);
        assert!(!practice.training_ready() && practice.samples_need_variety());
        practice.stop();
        assert!(!practice.training_ready() && practice.samples_need_variety());
        assert!(practice.training_sources(&practice.rows()).is_none());

        assert!(practice.start(false));
        assert!(!practice.training_ready() && !practice.samples_need_variety());
        practice.set_manual_input(-1, true);
        practice.tick(1);
        assert_eq!(practice.rows.len(), 1);
        for index in 1..MIN_SAMPLES {
            practice.set_manual_input(if index % 2 == 0 { 0 } else { 1 }, false);
            practice.tick(1);
        }
        assert!(practice.training_ready() && !practice.samples_need_variety());
        practice.stop();
        assert!(practice.training_ready());
        assert!(practice.training_sources(&practice.rows()).is_some());
    }

    #[test]
    fn readiness_compares_numeric_values_without_using_the_installed_model() {
        let mut practice = Practice::default();
        assert!(practice.install_model(&model_rows()));
        let installed = practice.trained_rows();
        assert!(!practice.training_ready() && !practice.samples_need_variety());
        assert!(practice.start(false));
        for index in 0..MIN_SAMPLES {
            if index % 2 == 0 { practice.set_manual_input(0, true); }
            else { practice.set_analog(-0.0); }
            practice.tick(1);
        }
        assert!(!practice.training_ready() && practice.samples_need_variety());
        practice.set_analog(0.25);
        practice.tick(1);
        assert!(practice.training_ready() && !practice.samples_need_variety());
        assert!(practice.training_sources(&practice.rows()).is_some());
        practice.stop();
        assert_eq!(practice.trained_rows(), installed);
        assert!(practice.start(false));
        // A round with no valid input preserves the previous ledger on stop.
        assert!(!practice.training_ready() && !practice.samples_need_variety());
        practice.stop();
        assert!(practice.training_ready());
        assert_eq!(practice.trained_rows(), installed);
    }

    #[test]
    fn readiness_and_sources_reject_invalid_ledger_metadata() {
        let mut practice = Practice::default();
        assert!(practice.start(false));
        for index in 0..MIN_SAMPLES {
            practice.set_manual_input(if index % 2 == 0 { -1 } else { 1 }, true);
            practice.tick(1);
        }
        practice.stop();
        assert!(practice.training_ready());
        let saved = practice.rows[2];
        for invalid in [
            Sample { record: None, ..saved },
            Sample { record: Some(SampleRecord { id: 0, ..saved.record.unwrap() }), ..saved },
            Sample { record: Some(SampleRecord { source: SampleSource::Controller, ..saved.record.unwrap() }), ..saved },
            Sample { action: Action::Discrete(2), ..saved },
            Sample { time: f64::NAN, ..saved },
            Sample { dx: f64::INFINITY, ..saved },
        ] {
            practice.rows[2] = invalid;
            assert!(!practice.training_ready() && !practice.samples_need_variety());
            assert!(practice.training_sources(&practice.rows()).is_none());
        }
        practice.rows[2] = saved;
        assert!(practice.training_ready());
    }

    #[test]
    fn training_sources_follow_recorded_events_and_reject_mismatched_replies() {
        let mut practice = Practice::default();
        assert!(practice.start(false));
        for _ in 0..3 {
            practice.set_manual_input(-1, true);
            practice.tick(35);
            practice.set_manual_input(1, false);
            practice.tick(35);
            practice.set_analog(0.0);
            practice.tick(35);
            practice.set_input(0);
            practice.tick(35);
        }
        practice.stop();
        let rows = practice.rows();
        let expected = json!([
            "manual_keyboard", "manual_pointer", "manual_game_controller", "unknown",
            "manual_keyboard", "manual_pointer", "manual_game_controller", "unknown",
            "manual_keyboard", "manual_pointer", "manual_game_controller", "unknown"
        ]);
        assert_eq!(practice.training_sources(&rows), Some(expected));
        assert!(rows[2][3].is_f64());
        assert!(rows[3][3].is_i64());

        let mut changed = rows.clone();
        changed.as_array_mut().unwrap().swap(0, 1);
        assert!(practice.training_sources(&changed).is_none());
        changed = rows.clone();
        changed[2][3] = json!(0);
        assert!(practice.training_sources(&changed).is_none());
        changed = rows.clone();
        changed[0][3] = json!(-1.0);
        assert!(practice.training_sources(&changed).is_none());
        changed = rows.clone();
        changed.as_array_mut().unwrap().pop();
        assert!(practice.training_sources(&changed).is_none());
        changed = rows.clone();
        changed[1][1] = json!(999.0);
        assert!(practice.training_sources(&changed).is_none());
    }

    #[test]
    fn training_sources_use_relative_time_and_narrow_float_tolerance() {
        let mut practice = Practice::default();
        assert!(practice.start(false));
        for index in 0..MIN_SAMPLES {
            practice.set_manual_input(if index % 2 == 0 { -1 } else { 1 }, true);
            practice.tick(35);
        }
        practice.stop();
        for sample in &mut practice.rows { sample.time += 10.0; }
        let origin = practice.rows[0].time;
        let rows = Value::Array(practice.rows.iter().map(|sample| {
            json!([sample.time - origin, sample.dx, sample.dy, sample.action.json()])
        }).collect());
        assert!(practice.training_sources(&rows).is_some());
        assert!(practice.training_sources(&practice.rows()).is_none());
        let value = rows[1][0].as_f64().unwrap();
        let mut changed = rows.clone();
        changed[1][0] = json!(f64::from_bits(value.to_bits() + 2));
        assert!(practice.training_sources(&changed).is_some());
        changed[1][0] = json!(f64::from_bits(value.to_bits() + 3));
        assert!(practice.training_sources(&changed).is_none());
        changed[1][0] = json!(0);
        assert!(practice.training_sources(&changed).is_none());
    }

    #[test]
    fn replacement_pause_and_capacity_keep_record_ids_aligned() {
        let mut practice = Practice::default();
        assert!(practice.start(false));
        practice.set_manual_input(-1, true);
        practice.tick(35);
        let first = practice.rows[0].record.unwrap().id;
        practice.pause(true);
        practice.tick(35);
        practice.pause(false);
        practice.tick(35);
        assert_eq!(practice.rows[1].action, Action::Discrete(0));
        assert_eq!(practice.rows[1].record.unwrap().source, SampleSource::Unknown);
        practice.stop();
        assert!(practice.start(false));
        practice.stop();
        assert_eq!(practice.rows.len(), 2);
        assert!(practice.start(false));
        practice.set_analog(0.0);
        practice.tick(1);
        assert_eq!(practice.rows.len(), 1);
        assert!(practice.rows[0].record.unwrap().id > first);
        assert_eq!(practice.rows[0].record.unwrap().source, SampleSource::Controller);
        for _ in 1..CAPACITY { practice.tick(1); }
        let last = practice.rows.last().unwrap().record.unwrap().id;
        practice.tick(1);
        assert!(!practice.running);
        assert_eq!(practice.rows.len(), CAPACITY);
        assert_eq!(practice.rows.last().unwrap().record.unwrap().id, last);
    }

    #[test]
    fn recording_requires_running_unpaused_valid_input() {
        let mut practice = Practice::default();
        assert!(!practice.start(true));
        assert!(practice.start(false));
        assert!(!practice.start(false));
        practice.set_input(-1);
        practice.tick(35);
        practice.set_analog(0.0);
        practice.tick(35);
        assert!(practice.rows()[0][3].is_i64());
        assert!(practice.rows()[1][3].is_f64());
        practice.pause(true);
        practice.tick(35);
        practice.pause(false);
        practice.set_analog(f64::INFINITY);
        practice.tick(35);
        assert!(practice.snapshot().paused);
        assert_eq!(practice.snapshot().samples, 2);
        practice.stop();
        assert!(practice.start(false));
        practice.stop();
        assert_eq!(practice.snapshot().samples, 2);
        assert!(practice.start(false));
        practice.tick(35);
        assert_eq!(practice.snapshot().samples, 1);
    }

    #[test]
    fn model_validation_is_atomic_and_keeps_raw_rows_separate() {
        let mut practice = Practice::default();
        let valid = model_rows();
        assert!(practice.install_model(&valid));
        assert!(practice.start(false));
        practice.set_analog(0.25);
        practice.tick(35);
        assert!(!practice.install_model(&valid));
        practice.stop();
        let raw = practice.rows();
        let mut invalid = valid.clone();
        invalid[11][2] = json!(-1.0);
        assert!(!practice.install_model(&invalid));
        invalid = valid.clone();
        invalid[1][0] = json!(-1.0);
        assert!(!practice.install_model(&invalid));
        invalid = valid.clone();
        invalid[1][3] = json!(true);
        assert!(!practice.install_model(&invalid));
        invalid = Value::Array((0..12).map(|i| json!([i, 0, 0, 0])).collect());
        assert!(!practice.install_model(&invalid));
        assert_eq!(practice.trained_rows(), valid);
        assert_eq!(practice.rows(), raw);
    }

    #[test]
    fn feedback_counts_only_advancing_imitation_and_preserves_pending_teach() {
        let mut p = Practice::default();
        let model = model_rows();
        assert!(p.install_model(&model));
        assert!(p.start(false));
        assert!(p.snapshot().teach_pending);
        p.set_manual_input(-1, true);
        p.tick(1);
        assert!(!p.snapshot().teach_pending);
        p.stop();
        let rows = p.rows();
        assert!(p.start(false));
        assert!(p.snapshot().teach_pending);
        assert_eq!(p.rows(), rows);
        p.pause(true);
        p.tick(1);
        assert!(p.snapshot().teach_pending);
        p.stop();
        assert!(p.start(true));
        assert_eq!(p.imitation_counts, [0; 3]);
        p.tick(1); // The installed model is outside this position's support.
        assert_eq!(p.imitation_counts, [0, 1, 0]);
        let dx = COURSE[p.drops] - p.x;
        let dy = (PAD_CENTER_Y - p.y).max(0.0);
        let base = Sample { dx, dy, ..sample(Action::Discrete(-1)) };
        p.model = vec![base; 6];
        p.model.extend(vec![Sample { action: Action::Discrete(1), ..base }; 6]);
        p.tick(1);
        assert_eq!(p.imitation_counts, [0, 1, 1]);
        let neutral = Sample { dx: COURSE[p.drops] - p.x, dy: (PAD_CENTER_Y - p.y).max(0.0),
            action: Action::Discrete(0), ..base };
        p.model = vec![neutral; 3];
        p.tick(1);
        assert_eq!(p.imitation_counts, [1, 1, 1]); // Observed neutral is supported.
        assert!(!p.start(true));
        p.pause(true);
        p.tick(1);
        p.pause(false);
        p.tick(MAX_GAP_MS + 1);
        assert_eq!(p.imitation_counts, [1, 1, 1]);
        p.stop();
        assert_eq!(p.imitation_counts, [1, 1, 1]);
        assert!(!p.snapshot().unsupported);
        assert!(!p.install_model(&json!([])));
        assert_eq!(p.imitation_counts, [1, 1, 1]);
        assert!(p.install_model(&model));
        assert_eq!(p.imitation_counts, [0; 3]);
    }

    #[test]
    fn prediction_respects_support_ties_and_action_types() {
        assert_eq!(predict(&[], 10.0, 20.0).1, Support::Untrained);
        let few = vec![sample(Action::Discrete(1)); 2];
        assert_eq!(predict(&few, 10.0, 20.0).1, Support::Insufficient);
        let mut tied = vec![sample(Action::Discrete(-1)); 6];
        tied.extend(vec![sample(Action::Discrete(1)); 6]);
        assert_eq!(predict(&tied, 10.0, 20.0).1, Support::Conflicting);
        assert_eq!(predict(&tied, 100.0, 20.0).1, Support::Insufficient);
        let mut analog = vec![sample(Action::Analog(-1.0)); 6];
        analog.extend(vec![sample(Action::Analog(1.0)); 6]);
        assert_eq!(predict(&analog, 10.0, 20.0).1, Support::Conflicting);
        let neutral = vec![sample(Action::Analog(0.0)); 3];
        assert_eq!(predict(&neutral, 10.0, 20.0), (Some(0.0), Support::Supported));
        let right = vec![sample(Action::Discrete(1)); 3];
        assert_eq!(predict(&right, 10.0, 20.0), (Some(1.0), Support::Supported));
    }

    #[test]
    fn delayed_frames_and_invalid_inputs_do_not_record() {
        let mut practice = Practice::default();
        assert!(practice.start(false));
        practice.tick(MAX_GAP_MS + 1);
        assert!(practice.snapshot().paused);
        assert_eq!(practice.snapshot().samples, 0);
        practice.pause(false);
        practice.set_input(2);
        practice.tick(35);
        assert_eq!(practice.snapshot().samples, 0);
        practice.pause(false);
        practice.set_analog(1.01);
        practice.tick(35);
        assert_eq!(practice.snapshot().samples, 0);
    }

    #[test]
    fn completed_rounds_do_not_mutate_the_frozen_model() {
        let mut practice = Practice::default();
        let model = model_rows();
        assert!(practice.install_model(&model));
        assert!(practice.start(true));
        practice.tick(35);
        assert!(practice.snapshot().unsupported);
        assert_eq!(practice.snapshot().samples, 0);
        for _ in 0..1000 {
            if !practice.snapshot().running { break; }
            practice.tick(35);
        }
        assert!(!practice.snapshot().running);
        assert_eq!(practice.snapshot().rounds, 1);
        assert!(practice.start(false));
        practice.set_input(0);
        for _ in 0..1000 {
            if !practice.snapshot().running { break; }
            practice.tick(35);
        }
        assert_eq!(practice.snapshot().rounds, 2);
        assert_eq!(practice.trained_rows(), model);
        assert!(practice.snapshot().samples >= MIN_SAMPLES as i32);
    }

    #[test]
    fn capacity_is_bounded_without_overwriting_the_model() {
        let mut practice = Practice::default();
        let model = model_rows();
        assert!(practice.install_model(&model));
        assert!(practice.start(false));
        practice.replace_pending = false;
        practice.rows = vec![sample(Action::Discrete(0)); CAPACITY];
        practice.tick(35);
        assert!(!practice.snapshot().running);
        assert_eq!(practice.snapshot().samples, CAPACITY as i32);
        assert_eq!(practice.trained_rows(), model);
    }

    // OpenAI-Codex_MotionAV: Model the independent controller poll and practice tick clocks.
    struct MotionClock {
        now: u64,
        next_poll: u64,
        tick_ms: u64,
        poll_first: bool,
    }

    impl MotionClock {
        fn new(practice: &mut Practice, tick_ms: u64, phase: u64, poll_first: bool) -> Self {
            assert!(phase < 20 && tick_ms > 0 && tick_ms <= MAX_GAP_MS);
            // A verified first poll precedes the first advancing tick.
            practice.set_analog(-1.0);
            Self { now: phase, next_poll: 20, tick_ms, poll_first }
        }

        fn advance(&mut self, practice: &mut Practice, input: Option<f64>) {
            let end = self.now + self.tick_ms;
            while self.next_poll < end || (self.poll_first && self.next_poll == end) {
                if let Some(value) = input {
                    practice.set_analog(value);
                }
                self.next_poll += 20;
            }
            practice.tick(self.tick_ms);
            self.now = end;
        }

        fn fresh_poll(&mut self, practice: &mut Practice, value: f64) {
            self.now = self.next_poll;
            self.next_poll += 20;
            practice.set_analog(value);
        }
    }

    fn motion_demonstration(
        tick_ms: u64, phase: u64, poll_first: bool, extra: usize, extended: bool,
    ) -> Practice {
        let mut practice = Practice::default();
        assert!(practice.start(false));
        let origin = practice.snapshot().player_x;
        let mut clock = MotionClock::new(&mut practice, tick_ms, phase, poll_first);
        let mut reached = false;
        for _ in 0..80 {
            clock.advance(&mut practice, Some(-1.0));
            let view = practice.snapshot();
            if view.samples >= 16 && origin - view.player_x >= 0.26 {
                reached = true;
                break;
            }
        }
        assert!(reached);
        for _ in 0..extra {
            clock.advance(&mut practice, Some(-1.0));
        }
        if extended {
            // A longer left demonstration supplies support beyond the acceptance boundary.
            for _ in 0..40 {
                if practice.snapshot().samples >= 40 { break; }
                clock.advance(&mut practice, Some(-1.0));
            }
        }
        let left_count = practice.rows.len();
        assert!(left_count >= 16);
        assert!(practice.rows.iter().all(|row| row.action.value() == -1.0));

        practice.pause(true);
        let paused_rows = practice.rows();
        let paused_x = practice.snapshot().player_x;
        // A release during pause must not add a demonstration or move the pad.
        for _ in 0..3 { clock.advance(&mut practice, Some(0.0)); }
        assert!(practice.snapshot().paused);
        assert_eq!(practice.rows(), paused_rows);
        assert_eq!(practice.snapshot().player_x, paused_x);
        practice.pause(false);
        assert_eq!(practice.rows(), paused_rows);
        clock.fresh_poll(&mut practice, 1.0);
        for _ in 0..8 { clock.advance(&mut practice, Some(1.0)); }
        assert_eq!(practice.rows.len(), left_count + 8);
        assert!(practice.rows[left_count..].iter().all(|row| row.action.value() == 1.0));
        clock.fresh_poll(&mut practice, 0.0);
        for _ in 0..4 { clock.advance(&mut practice, Some(0.0)); }
        assert_eq!(practice.rows.len(), left_count + 12);
        assert!(practice.rows[left_count + 8..].iter().all(|row| row.action.value() == 0.0));
        practice.stop();
        assert!(practice.training_ready());
        let rows = practice.rows();
        let sources = practice.training_sources(&rows).expect("recorded demonstration");
        assert!(sources.as_array().unwrap().iter().all(|source| source == "manual_game_controller"));
        practice
    }

    #[test]
    fn motion_demonstration_handles_poll_order_and_pause_without_extra_samples() {
        for tick_ms in [15, 16, 17, 19, 20, 21, 24] {
            for phase in [0, 1, 7, 19] {
                for poll_first in [false, true] {
                    for extra in 0..=2 {
                        let practice = motion_demonstration(tick_ms, phase, poll_first, extra, false);
                        let left = practice.rows.iter().take_while(|row| row.action.value() == -1.0).count();
                        assert!(left >= 16);
                        assert_eq!(practice.rows.len(), left + 12);
                    }
                }
            }
        }
    }

    fn autonomous_left(practice: &mut Practice, tick_ms: u64, phase: u64, poll_first: bool) -> Vec<f32> {
        let recorded = practice.rows();
        assert!(practice.start(true));
        let origin = practice.snapshot().player_x;
        // No demonstration input is supplied during autonomous playback.
        let mut clock = MotionClock { now: phase, next_poll: 20, tick_ms, poll_first };
        let mut positions = Vec::new();
        let mut previous = origin;
        let mut reached = false;
        for _ in 0..80 {
            let before = practice.snapshot();
            clock.advance(practice, None);
            let after = practice.snapshot();
            assert!(after.running && !after.paused && !after.unsupported);
            assert_eq!(after.imitation_supported, before.imitation_supported + 1);
            assert_eq!(after.imitation_insufficient, 0);
            assert_eq!(after.imitation_conflicting, 0);
            assert!(after.player_x < previous);
            previous = after.player_x;
            positions.push(previous);
            if positions.len() >= 16 && origin - previous >= 0.26 {
                reached = true;
                break;
            }
        }
        assert!(reached && positions.len() >= 2);
        let before_gap = practice.snapshot();
        practice.tick(MAX_GAP_MS + 1);
        let paused = practice.snapshot();
        assert!(paused.running && paused.paused);
        assert_eq!(paused.player_x, before_gap.player_x);
        assert_eq!(paused.imitation_supported, before_gap.imitation_supported);
        practice.tick(tick_ms);
        assert_eq!(practice.snapshot().player_x, paused.player_x);
        practice.pause(false);
        clock.advance(practice, None);
        assert_eq!(practice.snapshot().imitation_supported, paused.imitation_supported + 1);
        assert!(practice.snapshot().player_x < paused.player_x);
        practice.stop();
        assert_eq!(practice.rows(), recorded);
        positions
    }

    #[test]
    fn motion_demonstration_trains_and_cold_reload_moves_without_teacher_input() {
        for (train_ms, phase, poll_first) in [
            (15, 0, true), (16, 1, false), (19, 7, true), (20, 19, false), (24, 0, false),
        ] {
            for playback_ms in [15, 16, 17, 19, 20, 21, 24] {
                let mut warm = motion_demonstration(train_ms, phase, poll_first, 0, true);
                let rows = warm.rows();
                assert!(warm.install_model(&rows));
                let encoded = serde_json::to_string(&warm.trained_rows()).unwrap();
                let decoded: Value = serde_json::from_str(&encoded).unwrap();
                let mut cold = Practice::default();
                assert!(cold.install_model(&decoded));
                let warm_positions = autonomous_left(&mut warm, playback_ms, phase, poll_first);
                let cold_positions = autonomous_left(&mut cold, playback_ms, phase, poll_first);
                assert_eq!(warm_positions.len(), cold_positions.len());
                for (a, b) in warm_positions.iter().zip(cold_positions.iter()) {
                    assert!((a - b).abs() < 0.000001);
                }
            }
        }
    }

    #[test]
    fn motion_abstention_and_delayed_tick_do_not_move_or_record() {
        let mut practice = Practice::default();
        let initial = practice.snapshot();
        let dx = COURSE[0] - practice.x;
        let dy = PAD_CENTER_Y - practice.y;
        let conflicting = Value::Array((0..12).map(|index| {
            json!([index as f64 * 0.016, dx, dy, if index < 6 { -1 } else { 1 }])
        }).collect());
        assert!(practice.install_model(&conflicting));
        assert!(practice.start(true));
        practice.tick(16);
        let conflict = practice.snapshot();
        assert!(conflict.imitation_conflict);
        assert_eq!(conflict.imitation_conflicting, 1);
        assert_eq!(conflict.player_x, initial.player_x);
        assert_eq!(conflict.samples, 0);
        practice.tick(MAX_GAP_MS + 1);
        let paused = practice.snapshot();
        assert!(paused.paused);
        assert_eq!(paused.imitation_conflicting, 1);
        assert_eq!(paused.player_x, conflict.player_x);
        practice.stop();
        assert!(practice.install_model(&model_rows()));
        assert!(practice.start(true));
        practice.tick(16);
        let unsupported = practice.snapshot();
        assert!(unsupported.unsupported && !unsupported.imitation_conflict);
        assert_eq!(unsupported.imitation_insufficient, 1);
        assert_eq!(unsupported.player_x, initial.player_x);
        assert_eq!(unsupported.samples, 0);
    }

    #[test]
    fn keyboard_short_demonstration_supports_warm_and_reloaded_left() {
        // OpenAI-Codex_MotionAV: Record only the demonstrated route and explicit releases.
        for teach_ms in [16, 20, 24] {
            let mut teacher = Practice::default();
            assert!(teacher.start(false));
            let origin = teacher.snapshot().player_x;
            teacher.set_manual_input(-1, true);
            for _ in 0..80 {
                teacher.tick(teach_ms);
                let view = teacher.snapshot();
                if view.samples >= 16 && origin - view.player_x >= 0.26 {
                    break;
                }
            }
            let left = teacher.snapshot();
            assert!(left.samples >= 16 && origin - left.player_x >= 0.26);
            teacher.pause(true);
            let paused_rows = teacher.rows();
            teacher.set_manual_input(0, true);
            teacher.tick(teach_ms);
            assert_eq!(teacher.rows(), paused_rows);
            assert_eq!(teacher.snapshot().player_x, left.player_x);
            teacher.pause(false);
            teacher.set_manual_input(1, true);
            for _ in 0..8 { teacher.tick(teach_ms); }
            teacher.set_manual_input(0, true);
            for _ in 0..4 { teacher.tick(teach_ms); }
            teacher.stop();

            let rows = teacher.rows();
            let entries = rows.as_array().unwrap();
            let left_count = left.samples as usize;
            assert_eq!(entries.len(), left_count + 12);
            let sources = teacher.training_sources(&rows).unwrap();
            let sources = sources.as_array().unwrap();
            assert_eq!(sources.len(), entries.len());
            for (index, (entry, source)) in entries.iter().zip(sources).enumerate() {
                let expected = if index < left_count { -1 } else if index < left_count + 8 { 1 } else { 0 };
                assert_eq!(entry[3].as_i64(), Some(expected));
                assert_eq!(source.as_str(), Some("manual_keyboard"));
                for field in 0..3 {
                    assert!(entry[field].as_f64().is_some_and(f64::is_finite));
                }
            }

            let encoded = serde_json::to_string(&rows).unwrap();
            let decoded: Value = serde_json::from_str(&encoded).unwrap();
            let decoded_entries = decoded.as_array().unwrap();
            assert_eq!(decoded_entries.len(), entries.len());
            for (original, restored) in entries.iter().zip(decoded_entries) {
                for field in 0..3 {
                    let a = original[field].as_f64().unwrap();
                    let b = restored[field].as_f64().unwrap();
                    assert!((a - b).abs() <= 1e-12 * a.abs().max(1.0));
                }
                assert_eq!(original[3].as_i64(), restored[3].as_i64());
            }
            assert!(teacher.install_model(&rows));
            let mut cold = Practice::default();
            assert!(cold.install_model(&decoded));
            for play_ms in [16, 20, 24] {
                let mut positions = Vec::new();
                for practice in [&mut teacher, &mut cold] {
                    assert!(practice.start(true));
                    let mut previous = practice.snapshot().player_x;
                    let mut observed = Vec::new();
                    // No keyboard events are supplied to imitation.
                    for tick in 1..=2 {
                        practice.tick(play_ms);
                        let view = practice.snapshot();
                        assert!(view.running && !view.paused && !view.unsupported);
                        assert_eq!(view.imitation_supported, tick);
                        assert_eq!(view.imitation_insufficient, 0);
                        assert_eq!(view.imitation_conflicting, 0);
                        assert!(view.player_x < previous);
                        previous = view.player_x;
                        observed.push(previous);
                    }
                    practice.stop();
                    positions.push(observed);
                }
                assert_eq!(positions[0], positions[1]);
            }
            assert_eq!(teacher.rows(), rows);
            assert_eq!(cold.snapshot().samples, 0);
        }
    }
}
