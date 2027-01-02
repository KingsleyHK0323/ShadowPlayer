//! Single-flight data operations. No window, drag token or UI callback crosses this boundary.
//! OpenAI-Codex_main_regression

use super::{DataController, Plan, Snapshot};
use std::path::Path;
use std::sync::{atomic::{AtomicU8, Ordering}, mpsc, Arc, OnceLock};

const CHECKING: u8 = 0;
const CANCELLED: u8 = 1;
const WRITING: u8 = 2;

/// The first filesystem mutation and cancellation compete for the same state.
/// Once a write owns the gate, the transaction (including rollback) must drain.
#[derive(Clone)]
pub(super) struct Gate {
    state: Arc<AtomicU8>,
    destination: Arc<OnceLock<String>>,
    may_write: bool,
}

impl Gate {
    pub(super) fn new(may_write: bool) -> Self {
        Self {
            state: Arc::new(AtomicU8::new(CHECKING)),
            destination: Arc::new(OnceLock::new()),
            may_write,
        }
    }

    pub(super) fn begin(&self, target: &Path) -> Result<(), &'static str> {
        if !self.may_write { return Err("invalid") }
        if self.writing() { return Ok(()) }
        // Keep the first path even if the worker disconnects after this point.
        let _ = self.destination.set(target.to_string_lossy().into_owned());
        self.state.compare_exchange(CHECKING, WRITING, Ordering::AcqRel, Ordering::Acquire)
            .map(|_| ()).map_err(|_| "cancelled")
    }

    fn cancel(&self) {
        let _ = self.state.compare_exchange(CHECKING, CANCELLED, Ordering::AcqRel, Ordering::Acquire);
    }

    pub(super) fn cancelled(&self) -> bool { self.state.load(Ordering::Acquire) == CANCELLED }
    fn writing(&self) -> bool { self.state.load(Ordering::Acquire) == WRITING }
}

pub(super) enum Request {
    Preview(String, String),
    Confirm(Plan, Option<String>),
}

impl Request {
    pub(super) fn preview(op: &str, value: &str) -> Option<Self> {
        // Only data reads belong here. Opening a folder remains a direct user action.
        let needs_io = matches!(op,
            "data-check-capacity" | "data-recover" | "data-create" | "data-open" | "data-peer" |
            "data-copy-store" | "data-import" | "data-verify" | "data-export" |
            "data-recover-import" | "data-import-package" | "data-sync-start" | "data-sync-next")
            || (op == "data-context" && value.split_once('|').is_some_and(|(_, v)| v == "verify"));
        needs_io.then(|| Self::Preview(op.into(), value.into()))
    }

    fn may_write(&self) -> bool {
        !matches!(self, Self::Preview(..) | Self::Confirm(Plan::Open(_) | Plan::Peer(_), _))
    }

    fn run(self, mut data: Snapshot) -> Snapshot {
        if data.gate.cancelled() { return data }
        match self {
            Self::Preview(op, value) => data.prepare(&op, &value),
            Self::Confirm(plan, choice) => {
                data.sync_choice = choice;
                match data.apply(plan) {
                    Ok(()) if data.status == "review" => data.status = "done",
                    Ok(()) => {}
                    Err(reason) => data.status = reason,
                }
                data.sync_choice = None;
            }
        }
        data
    }
}

pub(super) struct Receipt {
    // None permanently seals the private path. Some("") is the unbound game.
    game: Option<String>,
    pub(super) status: &'static str,
    pub(super) path: String,
}

pub(super) struct Job {
    game: Option<String>,
    gate: Gate,
    retired: bool,
    reply: mpsc::Receiver<Snapshot>,
}

impl Job {
    fn launch(game: String, may_write: bool, operation: impl FnOnce(Gate) -> Snapshot + Send + 'static)
        -> Result<Self, &'static str>
    {
        let gate = Gate::new(may_write);
        let worker_gate = gate.clone();
        // Each operation owns its receiver. There is no shared reply queue to replay.
        let (tx, reply) = mpsc::sync_channel(1);
        std::thread::Builder::new().name("shadowplayer-data".into()).spawn(move || {
            let outcome = operation(worker_gate);
            let _ = tx.send(outcome);
        }).map_err(|_| "worker-unavailable")?;
        Ok(Self { game: Some(game), gate, retired: false, reply })
    }

    pub(super) fn phase(&self) -> &'static str {
        if self.gate.writing() { "writing" }
        else if self.gate.cancelled() { "cancelling" }
        else { "checking" }
    }
}

impl DataController {
    pub(super) fn withdraw(&mut self) {
        self.retire(true);
        if let Some(job) = &mut self.job { job.game = None; }
        if let Some(receipt) = &mut self.receipt { receipt.game = None; }
        self.game.clear();
        self.session = Snapshot::default();
    }

    pub(super) fn visible_receipt(&self) -> Option<&Receipt> {
        self.receipt.as_ref().filter(|r| r.game.as_deref() == Some(self.game.as_str()))
    }

    pub(crate) fn busy(&self) -> bool { self.job.is_some() }

    // Block exit/navigation even during preflight. A worker may pass the gate
    // between an ordinary status check and the window closing.
    pub(crate) fn write_pending(&self) -> bool {
        self.job.as_ref().is_some_and(|job| job.gate.may_write)
    }

    pub(super) fn answer_review(&mut self, op: &str, value: &str) -> bool {
        if self.busy() { return false }
        let Some(plan) = self.session.pending.as_ref() else { return false };
        let conflict = matches!(plan, Plan::Sync { local: Some(_), .. });
        if conflict {
            if op != "data-resolve" || !matches!(value, "local" | "newer" | "both") { return false }
        } else if op != "data-confirm" || !value.is_empty() { return false }
        let plan = self.session.pending.take().expect("reviewed data operation");
        self.submit(Request::Confirm(plan, conflict.then(|| value.to_owned())));
        true
    }

    pub(super) fn submit(&mut self, request: Request) {
        if self.busy() { return }
        self.session.pending = None;
        self.session.review_text.clear();
        self.session.result_path.clear();
        let mut snapshot = self.session.clone();
        let job = Job::launch(self.game.clone(), request.may_write(), move |gate| {
            snapshot.gate = gate;
            request.run(snapshot)
        });
        match job {
            Ok(job) => {
                self.session.status = "checking";
                self.job = Some(job);
            }
            Err(reason) => self.session.status = reason,
        }
    }

    pub(super) fn retire(&mut self, detached: bool) {
        if let Some(job) = &mut self.job {
            job.retired |= detached;
            job.gate.cancel();
            self.session.status = job.phase();
        }
        self.session.pending = None;
        self.session.sync_choice = None;
        self.session.review_text.clear();
        self.session.resolved.clear();
    }

    /// Consume at most one response and never wait for a worker or a file lock.
    pub(super) fn poll(&mut self, current: bool) -> bool {
        let Some(job) = &mut self.job else { return false };
        let same_scope = job.game.as_deref() == Some(self.game.as_str());
        if !current || !same_scope {
            job.retired = true;
            job.gate.cancel();
        }
        let outcome = match job.reply.try_recv() {
            Ok(value) => Some(value),
            Err(mpsc::TryRecvError::Empty) => {
                let phase = job.phase();
                if self.session.status == phase { return false }
                self.session.status = phase;
                return true
            }
            Err(mpsc::TryRecvError::Disconnected) => None,
        };
        let job = self.job.take().expect("single data job");
        if job.gate.cancelled() {
            if same_scope { self.session.status = if job.retired { "stopped" } else { "cancelled" }; }
            return true
        }
        if job.gate.writing() {
            let status = outcome.as_ref().map_or("unknown", |data| data.status);
            let target = job.gate.destination.get().cloned().unwrap_or_default();
            let path = match outcome.as_ref() {
                Some(data) if !data.result_path.is_empty() => data.result_path.clone(),
                // A settled import removes its own journal. Report the store instead.
                Some(_) if Path::new(&target).file_name().and_then(|n| n.to_str())
                    .is_some_and(|n| n.starts_with("transaction-") && n.ends_with(".json")) =>
                    Path::new(&target).parent().unwrap_or(Path::new(&target)).to_string_lossy().into_owned(),
                _ => target,
            };
            self.receipt = Some(Receipt { game: job.game.clone(), status, path });
        }
        if job.retired || !same_scope {
            // A committed result is retained above, but it cannot reopen a folder,
            // restore a selection, or resurrect a confirmation after revocation.
            if same_scope { self.session.status = "stopped"; }
        } else if let Some(data) = outcome {
            self.session = data;
        } else {
            self.session.status = if job.gate.writing() { "unknown" } else { "worker-unavailable" };
        }
        true
    }
}

#[cfg(test)]
#[path = "v3_data_job_tests.rs"]
mod tests;
