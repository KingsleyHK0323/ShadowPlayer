//! Isolated data centre commit and recovery regressions.
//! OpenAI-Codex_main_regression

use super::*;

// Only register files this test created in its new, private fixture directories.
struct Store {
    parent: PathBuf,
    root: PathBuf,
    files: Vec<PathBuf>,
}

impl Store {
    fn new() -> (Self, DataController) {
        let parent = create_root(&std::env::temp_dir()).unwrap();
        let root = create_root(&parent).unwrap();
        let initial = save_index(&root, blank(&root).unwrap()).unwrap();
        let mut controller = DataController::default();
        controller.load_root(root.clone(), initial);
        let files = vec![index_path(&root, 1)];
        (Self { parent, root, files }, controller)
    }

    fn put(&mut self, path: PathBuf, bytes: &[u8]) -> PathBuf {
        assert!(path.starts_with(&self.parent));
        write_new(&path, bytes).unwrap();
        self.files.push(path.clone());
        path
    }

    fn review(&mut self, controller: &mut DataController, bytes: &[u8]) -> (PathBuf, Item) {
        let path = self.put(self.parent.join(format!("{}.txt", new_id().unwrap())), bytes);
        controller.input_path = path.to_str().unwrap().to_owned();
        controller.name = "Test recording".into();
        controller.owner = "g1.0123456789abcdef0123456789abcdef".into();
        controller.source = format!("{}.s1", controller.owner);
        let (reviewed, item) = controller.import_draft().unwrap();
        assert_eq!(reviewed, path);
        (reviewed, item)
    }

    fn record_copy(&mut self, controller: &DataController) -> Item {
        let index = controller.index.as_ref().unwrap();
        let item = index.items.last().unwrap();
        self.files.extend([index_path(&self.root, index.generation), blob_path(&self.root, item)]);
        item.clone()
    }

    fn import(&mut self, controller: &mut DataController, bytes: &[u8]) -> Item {
        let (path, item) = self.review(controller, bytes);
        controller.apply(Plan::Import(path, item)).unwrap();
        self.record_copy(controller)
    }
}

impl Drop for Store {
    fn drop(&mut self) {
        for path in &self.files {
            let _ = fs::remove_file(path);
        }
        let _ = fs::remove_dir(&self.root);
        let _ = fs::remove_dir(&self.parent);
    }
}

#[test]
fn changed_source_and_stale_review_cannot_publish_an_import() {
    let (mut store, mut controller) = Store::new();
    let (source, item) = store.review(&mut controller, b"first");
    let before = managed_bytes(&store.root);
    fs::write(&source, b"later").unwrap();
    assert_eq!(controller.apply(Plan::Import(source.clone(), item)), Err("changed"));
    assert_eq!(managed_bytes(&store.root), before);

    let (path, reviewed) = controller.import_draft().unwrap();
    let mut other = controller.index.clone().unwrap();
    other.game_mb = Some(3);
    save_index(&store.root, other).unwrap();
    store.files.push(index_path(&store.root, 2));
    let committed = managed_bytes(&store.root);
    assert_eq!(controller.apply(Plan::Import(path, reviewed)), Err("changed"));
    assert_eq!(managed_bytes(&store.root), committed);
    assert_eq!(current_index(&store.root).unwrap().game_mb, Some(3));
    assert_eq!(controller.index.as_ref().unwrap().generation, 1);
    assert_eq!(fs::read(source).unwrap(), b"later");
}

#[test]
fn second_destination_collision_rolls_back_only_the_new_copy() {
    let (mut store, mut controller) = Store::new();
    let (a, first) = store.review(&mut controller, b"alpha");
    let (b, second) = store.review(&mut controller, b"beta");
    let occupied = store.put(blob_path(&store.root, &second), b"keep existing");
    let before = managed_bytes(&store.root);
    let mut next = controller.index.clone().unwrap();
    next.items.extend([first.clone(), second.clone()]);
    let writes = vec![
        (first.clone(), BlobSource::Bytes(fs::read(&a).unwrap())),
        (second, BlobSource::Bytes(fs::read(&b).unwrap())),
    ];
    assert_eq!(controller.commit_import(next, writes), Err("exists"));
    assert!(!blob_path(&store.root, &first).exists());
    assert_eq!(managed_bytes(&store.root), before);
    assert_eq!(fs::read_dir(&store.root).unwrap().count(), 2);
    assert_eq!(fs::read(occupied).unwrap(), b"keep existing");
    assert_eq!(fs::read(a).unwrap(), b"alpha");
    assert_eq!(fs::read(b).unwrap(), b"beta");
    assert!(current_index(&store.root).unwrap().items.is_empty());
}

#[test]
fn unreadable_history_preserves_unsettled_transaction_and_both_originals() {
    let (mut store, mut controller) = Store::new();
    controller.apply(Plan::Limits(None, Some(2), None)).unwrap();
    store.files.push(index_path(&store.root, 2));
    let history = index_path(&store.root, 1);
    fs::write(&history, b"{").unwrap();
    let (a, first) = store.review(&mut controller, b"alpha");
    let (b, second) = store.review(&mut controller, b"beta");
    let occupied = store.put(blob_path(&store.root, &second), b"keep existing");
    let mut next = controller.index.clone().unwrap();
    next.items.extend([first.clone(), second.clone()]);
    let writes = vec![
        (first.clone(), BlobSource::Bytes(fs::read(&a).unwrap())),
        (second.clone(), BlobSource::Bytes(fs::read(&b).unwrap())),
    ];
    assert_eq!(controller.commit_import(next, writes), Err("transaction"));
    let journal = PathBuf::from(&controller.result_path);
    assert_eq!(journal.parent(), Some(store.root.as_path()));
    let staged = blob_path(&store.root, &first);
    store.files.extend([journal.clone(), staged.clone()]);
    assert_eq!(fs::read(&journal).unwrap(), serde_json::to_vec(&(2u32, [&first, &second])).unwrap());
    let saved = current_index(&store.root).unwrap();
    assert!(read_interrupted_import(&store.root, &saved, &journal).is_err());
    assert_eq!(saved.generation, 2);
    assert!(saved.items.is_empty());
    assert_eq!(fs::read(history).unwrap(), b"{");
    assert_eq!(fs::read(occupied).unwrap(), b"keep existing");
    assert_eq!(fs::read(staged).unwrap(), b"alpha");
    assert_eq!(fs::read(a).unwrap(), b"alpha");
    assert_eq!(fs::read(b).unwrap(), b"beta");
}

#[test]
fn interrupted_import_requires_complete_copies_and_the_reviewed_transaction() {
    let (mut store, mut controller) = Store::new();
    let (source, item) = store.review(&mut controller, b"complete");
    let index = controller.index.clone().unwrap();
    let journal = store.put(store.root.join(format!("transaction-{}.json", new_id().unwrap())), b"[1,");
    assert!(read_interrupted_import(&store.root, &index, &journal).is_err());
    let mut record = serde_json::to_vec(&(index.generation, [&item])).unwrap();
    fs::write(&journal, &record).unwrap();
    assert!(read_interrupted_import(&store.root, &index, &journal).is_err());
    let blob = store.put(blob_path(&store.root, &item), b"incompl.");
    assert!(read_interrupted_import(&store.root, &index, &journal).is_err());
    fs::write(&blob, b"complete").unwrap();
    let (_, digest, guard) = read_interrupted_import(&store.root, &index, &journal).unwrap();
    assert_eq!(controller.apply(Plan::RecoverImport(journal.clone(), digest.clone())), Err("changed"));
    assert_eq!(latest_generation(&store.root), Some(1));
    drop(guard);
    record.push(b'\n');
    fs::write(&journal, &record).unwrap();
    assert_eq!(controller.apply(Plan::RecoverImport(journal.clone(), digest)), Err("changed"));
    assert_eq!(latest_generation(&store.root), Some(1));

    let (_, reviewed, _) = read_interrupted_import(&store.root, &index, &journal).unwrap();
    controller.apply(Plan::RecoverImport(journal.clone(), reviewed)).unwrap();
    store.files.push(index_path(&store.root, 2));
    let saved = current_index(&store.root).unwrap();
    assert_eq!(saved.generation, 2);
    assert_eq!(saved.items.len(), 1);
    assert_eq!(saved.items[0].id, item.id);
    assert_eq!(item_bytes(&store.root, &saved.items[0]).unwrap(), b"complete");
    assert!(read_interrupted_import(&store.root, &saved, &journal).is_err());
    assert_eq!(fs::read(source).unwrap(), b"complete");
    assert_eq!(fs::read(journal).unwrap(), record);
}

#[test]
fn only_explicit_recovery_can_publish_over_a_corrupt_checkpoint() {
    let (mut store, mut controller) = Store::new();
    let (source, item) = store.review(&mut controller, b"original");
    controller.apply(Plan::Import(source.clone(), item.clone())).unwrap();
    let checkpoint = index_path(&store.root, 2);
    store.files.extend([checkpoint.clone(), blob_path(&store.root, &item)]);
    let good = fs::read(&checkpoint).unwrap();
    let unused = store.put(store.root.join(format!("stage-index-{}.json", new_id().unwrap())), b"{");
    assert_eq!(current_index(&store.root).unwrap().generation, 2);
    controller.apply(Plan::Limits(None, Some(8), None)).unwrap();
    let damaged = index_path(&store.root, 3);
    store.files.push(damaged.clone());
    fs::write(&damaged, b"{").unwrap();
    assert!(current_index(&store.root).is_none());
    assert_eq!(controller.apply(Plan::Limits(None, Some(9), None)), Err("changed"));
    assert_eq!(latest_generation(&store.root), Some(3));
    let (prior, latest) = recover_index(&store.root).unwrap();
    assert_eq!((prior.generation, latest), (2, 3));
    controller.apply(Plan::Recover(store.root.clone(), latest, prior.generation)).unwrap();
    store.files.push(index_path(&store.root, 4));
    let saved = current_index(&store.root).unwrap();
    assert_eq!(saved.generation, 4);
    assert_eq!(item_bytes(&store.root, &saved.items[0]).unwrap(), b"original");
    assert_eq!(fs::read(checkpoint).unwrap(), good);
    for path in [damaged, unused] { assert_eq!(fs::read(path).unwrap(), b"{"); }
    assert_eq!(fs::read(source).unwrap(), b"original");
}

#[test]
fn failed_batch_backup_removes_only_its_staged_copy_and_can_be_retried() {
    let (mut store, mut controller) = Store::new();
    let first = store.import(&mut controller, b"first");
    let second = store.import(&mut controller, b"second");
    let damaged = blob_path(&store.root, &second);
    fs::write(&damaged, b"broken").unwrap();
    let before = managed_bytes(&store.root);
    let plan = Plan::Backup(vec![first.clone(), second.clone()]);
    assert_eq!(controller.apply(plan), Err("corrupt"));
    assert_eq!(managed_bytes(&store.root), before);
    assert_eq!(fs::read_dir(&store.root).unwrap().count(), 5);
    assert_eq!(fs::read(&damaged).unwrap(), b"broken");
    assert_eq!(item_bytes(&store.root, &first).unwrap(), b"first");
    assert_eq!(latest_generation(&store.root), Some(3));

    fs::write(&damaged, b"second").unwrap();
    let mut stale = DataController::default();
    stale.load_root(store.root.clone(), current_index(&store.root).unwrap());
    controller.apply(Plan::Backup(vec![second.clone()])).unwrap();
    let backup = store.record_copy(&controller);
    assert_eq!(backup.backup_of.as_ref(), Some(&second.id));
    let after = managed_bytes(&store.root);
    assert_eq!(stale.apply(Plan::Backup(vec![first])), Err("changed"));
    assert_eq!(managed_bytes(&store.root), after);
    controller.apply(Plan::Restore(vec![backup.clone()])).unwrap();
    let restored = store.record_copy(&controller);
    assert_eq!(restored.zone, second.zone);
    assert_ne!(restored.blob, second.blob);
    assert_ne!(restored.blob, backup.blob);
    for item in [second, backup, restored] {
        assert_eq!(item_bytes(&store.root, &item).unwrap(), b"second");
    }
    assert_eq!(current_index(&store.root).unwrap().generation, 5);
}

#[test]
fn missing_sync_dependency_does_not_leave_an_unindexed_copy() {
    let (mut remote, mut peer) = Store::new();
    let dependency = remote.import(&mut peer, b"base");
    peer.dependencies = dependency.id.clone();
    let child = remote.import(&mut peer, b"child");
    let (mut store, mut controller) = Store::new();
    let sync = |item: &Item| Plan::Sync {
        peer: remote.root.clone(), generation: 3, remote: item.clone(), local: None,
    };
    assert_eq!(controller.apply(sync(&child)), Err("dependency"));
    assert_eq!(fs::read_dir(&store.root).unwrap().count(), 1);
    for item in [dependency, child] {
        controller.apply(sync(&item)).unwrap();
        let local = store.record_copy(&controller);
        assert_eq!(local.id, item.id);
        assert_eq!(local.dependencies, item.dependencies);
        assert_ne!(local.blob, item.blob);
        assert_eq!(item_bytes(&store.root, &local).unwrap(), item_bytes(&remote.root, &item).unwrap());
    }
    assert_eq!(current_index(&store.root).unwrap().items.len(), 2);
}

#[test]
fn store_copy_verifies_each_shared_blob_and_rejects_inconsistent_references() {
    let (mut store, mut controller) = Store::new();
    let first = store.import(&mut controller, b"shared");
    let mut alias = first.clone();
    alias.id = new_id().unwrap();
    alias.name = "Second reference".into();
    let mut next = controller.index.clone().unwrap();
    next.items.push(alias);
    controller.commit_index(next).unwrap();
    store.files.push(index_path(&store.root, 3));

    controller.apply(Plan::CopyStore(store.parent.clone())).unwrap();
    let destination = PathBuf::from(&controller.result_path);
    assert_eq!(destination.parent(), Some(store.parent.as_path()));
    assert_ne!(destination, store.root);
    let copied = current_index(&destination).unwrap();
    assert_eq!(copied.items.len(), 2);
    assert_eq!(fs::read_dir(&destination).unwrap().count(), 2);
    for item in copied.items {
        assert_eq!(item_bytes(&destination, &item).unwrap(), b"shared");
    }
    fs::remove_file(blob_path(&destination, &first)).unwrap();
    fs::remove_file(index_path(&destination, 1)).unwrap();
    fs::remove_dir(&destination).unwrap();

    let mut inconsistent = controller.index.clone().unwrap();
    inconsistent.items[1].digest = sha256(b"broken");
    controller.commit_index(inconsistent).unwrap();
    store.files.push(index_path(&store.root, 4));
    let before = fs::read_dir(&store.parent).unwrap().count();
    assert_eq!(controller.apply(Plan::CopyStore(store.parent.clone())), Err("corrupt"));
    assert_eq!(fs::read_dir(&store.parent).unwrap().count(), before);
    assert_eq!(item_bytes(&store.root, &first).unwrap(), b"shared");
}
