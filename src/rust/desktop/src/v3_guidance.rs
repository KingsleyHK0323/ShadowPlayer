//! Local, optional guide progress and a strictly allowlisted diagnostic preview.
//! OpenAI-Codex_SourceCode01

use crate::{Desk, DeskWindow, GuidanceState};
use super::v3_runtime::guidance_file;
use slint::{ComponentHandle, ModelRc, VecModel};
use std::io::{Read, Seek, SeekFrom, Write};

const LESSONS: usize = 10;
const RECORD_SIZE: usize = 12;
const MAX_RECORDS: usize = 4096;
const MAGIC: &[u8; 4] = b"SPG1";
const VALID_BITS: u32 = (1 << 22) - 1;
const DESTINATIONS: [i32; LESSONS] = [0, 8, 1, 2, 2, 3, 5, 9, 10, 6];
const ANSWERS: [i32; LESSONS] = [1, 0, 1, 0, 1, 0, 1, 0, 1, 0];

#[derive(Clone, Copy, Default, Debug, PartialEq, Eq)]
struct Progress {
    steps: [u8; LESSONS],
    disabled: bool,
    opened: bool,
}

#[derive(Clone, Copy)]
enum Change {
    Opened,
    Disabled(bool),
    Step(usize, u8),
}

impl Progress {
    fn apply(&mut self, change: Change) {
        match change {
            Change::Opened => self.opened = true,
            Change::Disabled(value) => self.disabled = value,
            Change::Step(index, value) if index < LESSONS && matches!(value, 1 | 2) => self.steps[index] = value,
            _ => (),
        }
    }

    fn encode(self) -> [u8; RECORD_SIZE] {
        let mut bits = ((self.disabled as u32) << 20) | ((self.opened as u32) << 21);
        for (index, step) in self.steps.into_iter().enumerate() {
            bits |= u32::from(step) << (index * 2);
        }
        let mut record = [0; RECORD_SIZE];
        record[..4].copy_from_slice(MAGIC);
        record[4..8].copy_from_slice(&bits.to_le_bytes());
        record[8..].copy_from_slice(&(!bits).to_le_bytes());
        record
    }

    fn decode(record: &[u8]) -> Option<Self> {
        if record.len() != RECORD_SIZE || &record[..4] != MAGIC { return None; }
        let bits = u32::from_le_bytes(record[4..8].try_into().ok()?);
        let inverse = u32::from_le_bytes(record[8..12].try_into().ok()?);
        if bits & !VALID_BITS != 0 || inverse != !bits { return None; }
        let mut result = Self { disabled: bits & (1 << 20) != 0, opened: bits & (1 << 21) != 0,
            ..Self::default() };
        for (index, step) in result.steps.iter_mut().enumerate() {
            *step = ((bits >> (index * 2)) & 3) as u8;
            if *step == 3 { return None; }
        }
        Some(result)
    }
}

fn decode_history(bytes: &[u8]) -> Result<(Progress, usize), ()> {
    if bytes.len() % RECORD_SIZE != 0 || bytes.len() > MAX_RECORDS * RECORD_SIZE { return Err(()); }
    let mut progress = Progress::default();
    for record in bytes.chunks_exact(RECORD_SIZE) {
        progress = Progress::decode(record).ok_or(())?;
    }
    Ok((progress, bytes.len() / RECORD_SIZE))
}

fn read_history(file: &mut std::fs::File) -> Result<(Progress, usize), ()> {
    file.seek(SeekFrom::Start(0)).map_err(|_| ())?;
    let mut bytes = Vec::new();
    (&mut *file).take((MAX_RECORDS * RECORD_SIZE + 1) as u64).read_to_end(&mut bytes).map_err(|_| ())?;
    decode_history(&bytes)
}

fn load() -> Result<Progress, ()> {
    let Some(mut file) = guidance_file(false).map_err(|_| ())? else { return Ok(Progress::default()); };
    file.try_lock_shared().map_err(|_| ())?;
    read_history(&mut file).map(|(progress, _)| progress)
}

fn save(change: Change) -> Result<Progress, ()> {
    let mut file = guidance_file(true).map_err(|_| ())?.ok_or(())?;
    file.try_lock().map_err(|_| ())?;
    let (mut progress, count) = read_history(&mut file)?;
    if count >= MAX_RECORDS { return Err(()); }
    progress.apply(change);
    file.seek(SeekFrom::End(0)).map_err(|_| ())?;
    file.write_all(&progress.encode()).and_then(|_| file.sync_data()).map_err(|_| ())?;
    Ok(progress)
}

#[derive(Default)]
pub(crate) struct GuidanceController {
    progress: Progress,
    loaded: bool,
    expanded: bool,
    quick: bool,
    selected: usize,
    answer: Option<i32>,
    diagnostics: bool,
    include: [bool; 4],
    preview: String,
    published_route: Option<bool>,
    published_progress: Option<[u8; LESSONS]>,
    published_include: Option<[bool; 4]>,
    // 0 has no save yet, 1 saved, 2 session only, 3 local storage unavailable.
    storage: i32,
}

fn index(value: &str, limit: usize) -> Option<usize> {
    let n = value.parse::<usize>().ok()?;
    (n < limit && n.to_string() == value).then_some(n)
}

impl GuidanceController {
    fn change(&mut self, change: Change) {
        self.progress.apply(change);
        match save(change) {
            Ok(progress) => { self.progress = progress; self.storage = 1; }
            Err(()) => self.storage = 2,
        }
    }

    pub(crate) fn sync(&mut self, ui: &DeskWindow) {
        if ui.global::<Desk>().get_consented() && !self.loaded {
            self.loaded = true;
            match load() {
                Ok(progress) => self.progress = progress,
                Err(()) => self.storage = 3,
            }
        }
        let state = ui.global::<GuidanceState>();
        state.set_expanded(self.expanded);
        state.set_quick(self.quick);
        if self.published_route != Some(self.quick) {
            let route: Vec<i32> = (0..LESSONS).filter(|i| self.in_route(*i)).map(|i| i as i32).collect();
            state.set_route(ModelRc::new(VecModel::from(route)));
            self.published_route = Some(self.quick);
        }
        state.set_selected(self.selected as i32);
        state.set_answer(self.answer.unwrap_or(-1));
        state.set_answer_correct(self.answer == Some(ANSWERS[self.selected]));
        if self.published_progress != Some(self.progress.steps) {
            state.set_progress(ModelRc::new(VecModel::from(self.progress.steps.map(i32::from).to_vec())));
            self.published_progress = Some(self.progress.steps);
        }
        state.set_disabled(self.progress.disabled);
        state.set_first_visit(!self.progress.opened);
        state.set_storage_status(self.storage);
        state.set_diagnostics(self.diagnostics);
        if self.published_include != Some(self.include) {
            state.set_include(ModelRc::new(VecModel::from(self.include.to_vec())));
            self.published_include = Some(self.include);
        }
        state.set_preview(self.preview.as_str().into());
    }

    pub(crate) fn stop(&mut self, ui: &DeskWindow) {
        self.expanded = false;
        self.answer = None;
        self.diagnostics = false;
        self.include = [false; 4];
        self.preview.clear();
        self.sync(ui);
    }

    pub(crate) fn destination(&self, value: &str) -> Option<i32> {
        let index = index(value, LESSONS)?;
        (self.expanded && self.selected == index).then_some(DESTINATIONS[index])
    }

    fn preview(&mut self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        self.preview = diagnostic_preview(self.include, desk.get_consented(), desk.get_emergency(),
            desk.get_running(), desk.get_paused(), desk.get_authorized());
    }

    pub(crate) fn handle(&mut self, ui: &DeskWindow, op: &str, value: &str) {
        let desk = ui.global::<Desk>();
        if !desk.get_consented() || desk.get_emergency() || desk.get_confirming() || desk.get_page() != 0 { return; }
        match (op, value) {
            ("guidance-open" | "guidance-quick", "") => {
                self.expanded = true;
                self.quick = op == "guidance-quick";
                if !self.progress.opened {
                    self.change(Change::Opened);
                }
                self.selected = (0..LESSONS).find(|i| self.in_route(*i) && self.progress.steps[*i] == 0).unwrap_or(0);
                self.answer = None;
            }
            ("guidance-full", "") if self.expanded => { self.quick = false; self.answer = None; }
            ("guidance-close", "") => self.expanded = false,
            ("guidance-disable", "") => {
                self.change(Change::Disabled(true));
                self.expanded = false;
            }
            ("guidance-enable", "") => self.change(Change::Disabled(false)),
            ("guidance-select", value) if self.expanded => {
                if let Some(index) = index(value, LESSONS) {
                    if self.in_route(index) { self.selected = index; self.answer = None; }
                }
            }
            ("guidance-answer", value) if self.expanded => {
                if let Some((lesson, answer)) = value.split_once(':') {
                    if index(lesson, LESSONS) == Some(self.selected) {
                        self.answer = match answer { "yes" => Some(1), "no" => Some(0), _ => None };
                    }
                }
            }
            ("guidance-skip" | "guidance-complete", value) if self.expanded
                && index(value, LESSONS) == Some(self.selected)
                && (op == "guidance-skip" || self.answer == Some(ANSWERS[self.selected])) => {
                let step = if op == "guidance-skip" { 1 } else { 2 };
                self.change(Change::Step(self.selected, step));
                self.selected = (1..=LESSONS).map(|offset| (self.selected + offset) % LESSONS)
                    .find(|index| self.in_route(*index)).unwrap_or(0);
                self.answer = None;
            }
            ("guidance-diagnostic-open", "") => {
                self.diagnostics = true;
                self.include = [false; 4];
                self.preview(ui);
            }
            ("guidance-diagnostic-close", "") => {
                self.diagnostics = false;
                self.include = [false; 4];
                self.preview.clear();
            }
            ("guidance-category", value) if self.diagnostics => {
                if let Some(index) = index(value, self.include.len()) {
                    self.include[index] = !self.include[index];
                    self.preview(ui);
                }
            }
            ("guidance-refresh", "") if self.diagnostics => self.preview(ui),
            _ => (),
        }
        self.sync(ui);
    }

    fn in_route(&self, index: usize) -> bool {
        !self.quick || matches!(index, 0 | 1 | 3 | 4 | 5)
    }
}

// Only fixed platform constants and boolean state enter this preview.
fn diagnostic_preview(include: [bool; 4], consent: bool, emergency: bool,
                      running: bool, paused: bool, authorized: bool) -> String {
    let mut lines = Vec::new();
    if include[0] { lines.push(format!("App package version: {}", env!("CARGO_PKG_VERSION"))); }
    if include[1] { lines.push(format!("Platform: {} / {}", std::env::consts::OS, std::env::consts::ARCH)); }
    if include[2] { lines.push(format!("Consent: {}\nEmergency stop: {}", consent, emergency)); }
    if include[3] { lines.push(format!("Running: {}\nPaused: {}\nCapture authorized: {}", running, paused, authorized)); }
    lines.join("\n")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn records_preserve_each_lesson_and_prompt_choice() {
        let mut progress = Progress::default();
        progress.apply(Change::Opened);
        progress.apply(Change::Disabled(true));
        progress.apply(Change::Step(0, 1));
        progress.apply(Change::Step(9, 2));
        let record = progress.encode();
        assert_eq!(Progress::decode(&record), Some(progress));
        assert_eq!(decode_history(&[record.as_slice(), record.as_slice()].concat()), Ok((progress, 2)));
        assert!(decode_history(&record[..11]).is_err());
        let mut damaged = record;
        damaged[8] ^= 1;
        assert!(Progress::decode(&damaged).is_none());
    }

    #[test]
    fn destinations_require_the_selected_open_lesson() {
        let mut guide = GuidanceController::default();
        assert_eq!(guide.destination("1"), None);
        guide.expanded = true;
        guide.selected = 1;
        assert_eq!(guide.destination("1"), Some(8));
        assert_eq!(guide.destination("01"), None);
        assert_eq!(guide.destination("2"), None);
    }

    #[test]
    fn diagnostic_categories_are_explicit_and_have_no_free_text_input() {
        assert!(diagnostic_preview([false; 4], true, false, true, false, true).is_empty());
        let safety = diagnostic_preview([false, false, true, false], true, false, true, false, true);
        assert_eq!(safety, "Consent: true\nEmergency stop: false");
        assert!(!safety.contains("Platform"));
        let activity = diagnostic_preview([false, false, false, true], true, false, true, false, true);
        assert_eq!(activity, "Running: true\nPaused: false\nCapture authorized: true");
    }
}
