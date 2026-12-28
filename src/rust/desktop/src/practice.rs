//! Numeric Signal Catch practice and a frozen, local PlayStyle predictor.
//! OpenAI-Codex_Practice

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

#[derive(Clone, Copy, Debug)]
struct Sample {
    time: f64,
    dx: f64,
    dy: f64,
    action: Action,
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
}

/// The host owns consent, focus and input. Pausing must follow loss of focus.
/// Only explicit Teach input records examples; the installed model is separate.
pub struct Practice {
    rows: Vec<Sample>,
    model: Vec<Sample>,
    model_rows: Value,
    input: Option<Action>,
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
}

impl Default for Practice {
    fn default() -> Self {
        Self {
            rows: Vec::new(),
            model: Vec::new(),
            model_rows: json!([]),
            input: Some(Action::Discrete(0)),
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
        self.support = if self.model.is_empty() { Support::Untrained } else { Support::Insufficient };
        true
    }

    pub fn stop(&mut self) {
        self.running = false;
        self.paused = false;
        self.input = Some(Action::Discrete(0));
        self.replace_pending = false;
    }

    pub fn pause(&mut self, paused: bool) {
        if self.running {
            self.paused = paused;
            if paused {
                self.input = self.input.map(Action::released);
            }
        }
    }

    pub fn set_input(&mut self, action: i32) {
        if !self.running || self.paused { return; }
        self.input = if (-1..=1).contains(&action) { Some(Action::Discrete(action)) } else { None };
    }

    /// Preserve the floating-point label, including 0.0. Invalid input is not a label.
    pub fn set_analog(&mut self, action: f64) {
        if !self.running || self.paused { return; }
        self.input = if action.is_finite() && (-1.0..=1.0).contains(&action) {
            Some(Action::Analog(action))
        } else {
            None
        };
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
            prediction.unwrap_or(0.0)
        } else {
            let Some(input) = self.input else {
                self.paused = true;
                return;
            };
            if self.replace_pending {
                self.rows.clear();
                self.replace_pending = false;
            }
            if self.rows.len() >= CAPACITY {
                self.stop();
                return;
            }
            self.rows.push(Sample { time: self.time, dx, dy, action: input });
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

    /// Raw examples for the host's train operation, independent of the installed model.
    pub fn rows(&self) -> Value {
        Value::Array(self.rows.iter().map(|sample| sample.json()).collect())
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
            parsed.push(Sample { time, dx, dy, action });
        }
        let first = parsed[0].action.value();
        if !parsed.iter().any(|sample| sample.action.value() != first) {
            return false;
        }
        self.model = parsed;
        self.model_rows = rows.clone();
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
            unsupported: self.imitate && self.support != Support::Supported,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample(action: Action) -> Sample {
        Sample { time: 0.0, dx: 10.0, dy: 20.0, action }
    }

    fn model_rows() -> Value {
        Value::Array((0..12).map(|i| json!([i as f64 * 0.035, 10.0, 20.0,
            if i < 6 { -1 } else { 1 }])).collect())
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
}
