//! Controlled worker handoffs using new temporary folders only.
//! OpenAI-Codex_main_regression

use super::*;
use super::super::{blank, blob_path, create_root, current_index, index_path, item_bytes,
    latest_generation, new_id, save_index, save_index_with_gate, write_new, Item};
use std::{fs, path::PathBuf, sync::Barrier, time::{Duration, Instant}};

const TIMEOUT: Duration = Duration::from_secs(15);

struct Fixture {
    parent: PathBuf,
    root: PathBuf,
    extra: Vec<PathBuf>,
}

impl Fixture {
    fn open() -> (Self, DataController) {
        let parent = create_root(&std::env::temp_dir()).unwrap();
        let root = create_root(&parent).unwrap();
        let initial = save_index(&root, blank(&root).unwrap()).unwrap();
        let mut owner = DataController::default();
        owner.session.load_root(root.clone(), initial);
        owner.session.status = "review";
        (Self { parent, root, extra: Vec::new() }, owner)
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        for path in &self.extra { let _ = fs::remove_file(path); }
        let _ = fs::remove_file(index_path(&self.root, 1));
        let _ = fs::remove_dir(&self.root);
        let _ = fs::remove_dir(&self.parent);
    }
}

// The timeout only protects a stalled test. Assertions use ordered events,
// not assumptions about how quickly the filesystem or worker responds.
fn drain(owner: &mut DataController, current: bool) {
    let deadline = Instant::now() + TIMEOUT;
    while owner.busy() {
        owner.poll(current);
        if owner.busy() {
            assert!(Instant::now() < deadline, "missing data receipt");
            std::thread::sleep(Duration::from_millis(1));
        }
    }
    assert!(!owner.write_pending());
    assert!(!owner.poll(current), "an already consumed reply must not replay");
}

#[test]
fn file_previews_are_background_reads_and_direct_controls_stay_local() {
    for op in ["data-check-capacity", "data-recover", "data-create", "data-open", "data-peer",
        "data-copy-store", "data-import", "data-verify", "data-export", "data-recover-import",
        "data-import-package", "data-sync-start", "data-sync-next"] {
        assert!(!Request::preview(op, "").expect("background preview").may_write(), "{op}");
    }
    assert!(Request::preview("data-context", "1|verify").is_some());
    for op in ["data-use-game", "data-folder", "data-cancel", "data-confirm", "data-resolve"] {
        assert!(Request::preview(op, "").is_none(), "{op}");
    }
    assert_eq!(Gate::new(false).begin(Path::new("unused")), Err("invalid"));
}

#[test]
fn cancellation_before_first_mutation_wins_and_retains_the_exit_guard() {
    let (fixture, mut owner) = Fixture::open();
    let mut work = owner.session.clone();
    let release = Arc::new(Barrier::new(2));
    let barrier = release.clone();
    let (started, ready) = mpsc::channel();
    let (report, result) = mpsc::channel();
    owner.job = Some(Job::launch(owner.game.clone(), true, move |gate| {
        work.gate = gate;
        started.send(()).unwrap();
        barrier.wait();
        // Invoke the storage code directly so the write gate itself is exercised.
        report.send(work.apply(Plan::Limits(None, Some(2), None))).unwrap();
        work
    }).unwrap());
    ready.recv_timeout(TIMEOUT).unwrap();
    owner.poll(true);
    assert!(owner.busy() && owner.write_pending());
    owner.retire(false);
    assert_eq!(owner.session.status, "cancelling");
    assert!(owner.write_pending());
    release.wait();
    assert_eq!(result.recv_timeout(TIMEOUT).unwrap(), Err("cancelled"));
    drain(&mut owner, true);
    assert_eq!(owner.session.status, "cancelled");
    assert_eq!(latest_generation(&fixture.root), Some(1));
    assert_eq!(fs::read_dir(&fixture.root).unwrap().count(), 1);
    assert!(owner.receipt.is_none());
}

#[test]
fn revoked_preview_cannot_publish_its_ready_confirmation() {
    let (fixture, mut owner) = Fixture::open();
    let mut work = owner.session.clone();
    work.root_path = fixture.root.to_string_lossy().into_owned();
    let release = Arc::new(Barrier::new(2));
    let barrier = release.clone();
    let (started, ready) = mpsc::channel();
    owner.job = Some(Job::launch(owner.game.clone(), false, move |gate| {
        work.gate = gate;
        let data = Request::preview("data-open", "").unwrap().run(work);
        started.send(data.pending.is_some()).unwrap();
        barrier.wait();
        data
    }).unwrap());
    assert!(ready.recv_timeout(TIMEOUT).unwrap());
    assert!(owner.busy() && !owner.write_pending());
    owner.retire(true);
    release.wait();
    drain(&mut owner, true);
    assert!(owner.session.pending.is_none() && owner.session.review_text.is_empty());
    assert_eq!(owner.session.status, "stopped");
}

#[test]
fn after_commit_stop_cannot_lose_or_resubmit_the_original_receipt() {
    let (mut fixture, mut owner) = Fixture::open();
    let mut work = owner.session.clone();
    let release = Arc::new(Barrier::new(2));
    let barrier = release.clone();
    let (committed, ready) = mpsc::channel();
    owner.job = Some(Job::launch(owner.game.clone(), true, move |gate| {
        work.gate = gate;
        let data = Request::Confirm(Plan::Limits(None, Some(2), None), None).run(work);
        committed.send(data.status).unwrap();
        barrier.wait();
        data
    }).unwrap());
    assert_eq!(ready.recv_timeout(TIMEOUT).unwrap(), "done");
    fixture.extra.push(index_path(&fixture.root, 2));
    owner.retire(false);
    assert_eq!(owner.session.status, "writing");
    owner.submit(Request::Confirm(Plan::Limits(None, Some(3), None), None));
    owner.retire(true);
    owner.game = "different-source".into();
    owner.session = Snapshot::default();
    owner.poll(false);
    assert!(owner.busy() && owner.write_pending());
    release.wait();
    drain(&mut owner, false);
    let receipt = owner.receipt.as_ref().unwrap();
    assert_eq!(receipt.status, "done");
    assert_eq!(Path::new(&receipt.path), fixture.root.as_path());
    assert!(owner.visible_receipt().is_none());
    assert!(owner.session.root.is_none() && owner.session.index.is_none());
    assert!(owner.session.pending.is_none());
    let saved = current_index(&fixture.root).unwrap();
    assert_eq!((saved.generation, saved.game_mb), (2, Some(2)));
}

#[test]
fn lost_reply_after_publication_is_unknown_and_never_retried() {
    let (mut fixture, mut owner) = Fixture::open();
    let gate = Gate::new(true);
    let mut next = owner.session.index.clone().unwrap();
    next.game_mb = Some(3);
    save_index_with_gate(&fixture.root, next, &gate).unwrap();
    fixture.extra.push(index_path(&fixture.root, 2));
    let (tx, reply) = mpsc::sync_channel(1);
    drop(tx);
    owner.job = Some(Job { game: Some(owner.game.clone()), gate, retired: false, reply });
    assert!(owner.write_pending());
    drain(&mut owner, true);
    assert_eq!(owner.session.status, "unknown");
    let receipt = owner.receipt.as_ref().unwrap();
    assert_eq!(receipt.status, "unknown");
    assert_eq!(Path::new(&receipt.path), fixture.root.as_path());
    assert_eq!(owner.session.index.as_ref().unwrap().generation, 1);
    assert_eq!(latest_generation(&fixture.root), Some(2));
    assert!(owner.session.pending.is_none());
}

#[test]
fn renewed_consent_without_a_game_does_not_reveal_sealed_paths() {
    let (mut fixture, mut owner) = Fixture::open();
    owner.submit(Request::Confirm(Plan::Limits(None, Some(3), None), None));
    drain(&mut owner, true);
    fixture.extra.push(index_path(&fixture.root, 2));
    assert!(owner.game.is_empty() && owner.visible_receipt().is_some());
    owner.withdraw();
    assert!(owner.game.is_empty() && owner.visible_receipt().is_none());
    assert!(owner.session.root.is_none() && owner.session.result_path.is_empty());

    // Losing consent while the reply is still in flight must seal that reply too.
    let gate = Gate::new(true);
    gate.begin(&fixture.root).unwrap();
    let (tx, reply) = mpsc::sync_channel(1);
    owner.job = Some(Job { game: Some(String::new()), gate, retired: false, reply });
    owner.withdraw();
    assert!(owner.write_pending());
    drop(tx);
    drain(&mut owner, true);
    assert_eq!(owner.receipt.as_ref().unwrap().status, "unknown");
    assert!(owner.visible_receipt().is_none());
}

#[test]
fn confirmed_background_import_publishes_once_and_keeps_the_original() {
    let (mut fixture, mut owner) = Fixture::open();
    let path = fixture.parent.join(format!("shadowplayer-{}.txt", new_id().unwrap()));
    write_new(&path, b"local sample").unwrap();
    fixture.extra.push(path.clone());
    owner.session.input_path = path.to_str().unwrap().into();
    owner.session.owner = "g1.0123456789abcdef0123456789abcdef".into();
    owner.session.name = "Test sample".into();
    owner.submit(Request::preview("data-import", "").unwrap());
    assert!(owner.busy() && !owner.write_pending());
    drain(&mut owner, true);
    let plan = owner.session.pending.take().unwrap();
    assert!(matches!(&plan, Plan::Import(..)));
    owner.submit(Request::Confirm(plan, None));
    assert!(owner.busy() && owner.write_pending());
    drain(&mut owner, true);
    assert_eq!(owner.session.status, "done");
    let index = current_index(&fixture.root).unwrap();
    assert_eq!((index.generation, index.items.len()), (2, 1));
    let item = &index.items[0];
    fixture.extra.extend([index_path(&fixture.root, 2), blob_path(&fixture.root, item)]);
    assert_eq!(item_bytes(&fixture.root, item).unwrap(), b"local sample");
    assert_eq!(fs::read(path).unwrap(), b"local sample");
    assert_eq!(fs::read_dir(&fixture.root).unwrap().count(), 3);
    assert_eq!(owner.receipt.as_ref().unwrap().status, "done");
}

#[test]
fn sync_conflicts_require_an_explicit_choice_each_round_and_apply_both_only_once() {
    fn seed(fixture: &mut Fixture, owner: &mut DataController, id: &str, bytes: &[u8]) -> Item {
        let original = fixture.parent.join("source.txt");
        write_new(&original, bytes).unwrap();
        fixture.extra.push(original.clone());
        owner.session.input_path = original.to_str().unwrap().into();
        owner.session.owner = "g1.0123456789abcdef0123456789abcdef".into();
        owner.session.source = format!("{}.s1", owner.session.owner);
        owner.session.name = "Same recording".into();
        let (source, mut item) = owner.session.import_draft().unwrap();
        item.id = id.to_owned();
        owner.submit(Request::Confirm(Plan::Import(source, item.clone()), None));
        drain(owner, true);
        assert_eq!(owner.session.status, "done");
        fixture.extra.extend([index_path(&fixture.root, 2), blob_path(&fixture.root, &item)]);
        item
    }
    fn ask(owner: &mut DataController) {
        owner.submit(Request::preview("data-sync-start", "").unwrap());
        drain(owner, true);
        assert!(matches!(&owner.session.pending, Some(Plan::Sync { local: Some(_), .. })));
    }

    let (mut local, mut owner) = Fixture::open();
    let (mut remote, mut peer) = Fixture::open();
    let id = new_id().unwrap();
    let left = seed(&mut local, &mut owner, &id, b"alpha");
    let right = seed(&mut remote, &mut peer, &id, b"bravo");
    let original_local_index = fs::read(index_path(&local.root, 2)).unwrap();
    let original_peer_index = fs::read(index_path(&remote.root, 2)).unwrap();
    owner.submit(Request::Confirm(Plan::Peer(remote.root.clone()), None));
    drain(&mut owner, true);
    ask(&mut owner);
    assert!(!owner.answer_review("data-confirm", ""));
    assert!(!owner.answer_review("data-resolve", ""));
    assert!(!owner.busy());
    owner.retire(false);
    assert!(!owner.answer_review("data-resolve", "both"));
    assert_eq!(fs::read_dir(&local.root).unwrap().count(), 3);
    assert_eq!(latest_generation(&local.root), Some(2));

    ask(&mut owner);
    assert!(owner.answer_review("data-resolve", "local"));
    drain(&mut owner, true);
    owner.submit(Request::preview("data-sync-next", "").unwrap());
    drain(&mut owner, true);
    assert!(owner.session.pending.is_none());
    assert_eq!(owner.session.status, "equal");
    assert_eq!(fs::read_dir(&local.root).unwrap().count(), 3);
    assert_eq!(latest_generation(&local.root), Some(2));
    assert_eq!(fs::read(index_path(&local.root, 2)).unwrap(), original_local_index);

    ask(&mut owner);
    assert!(owner.answer_review("data-resolve", "both"));
    assert!(!owner.answer_review("data-resolve", "both"));
    drain(&mut owner, true);
    assert!(!owner.answer_review("data-resolve", "both"));
    let saved = current_index(&local.root).unwrap();
    assert_eq!((saved.generation, saved.items.len()), (3, 2));
    let imported = saved.items.iter().find(|i| i.id != id).unwrap();
    local.extra.extend([index_path(&local.root, 3), blob_path(&local.root, imported)]);
    assert!(saved.items.contains(&left));
    assert_ne!(imported.blob, left.blob);
    assert_eq!(imported.owner, right.owner);
    assert_eq!(imported.source, right.source);
    assert_eq!(item_bytes(&local.root, &left).unwrap(), b"alpha");
    assert_eq!(item_bytes(&local.root, imported).unwrap(), b"bravo");
    assert_eq!(fs::read_dir(&local.root).unwrap().count(), 5);
    assert_eq!(fs::read_dir(&remote.root).unwrap().count(), 3);
    assert_eq!(fs::read(index_path(&remote.root, 2)).unwrap(), original_peer_index);
    assert_eq!(item_bytes(&remote.root, &right).unwrap(), b"bravo");
    assert_eq!(fs::read(local.parent.join("source.txt")).unwrap(), b"alpha");
    assert_eq!(fs::read(remote.parent.join("source.txt")).unwrap(), b"bravo");
}
