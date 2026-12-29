"""Durable, session-bound video storage registry over the studio repository.

Stored paths are data, never authority. Only explicit session bindings can
supply file capabilities to the physical-removal service.
"""

# OpenAI-Codex_SourceCode01

from contextlib import contextmanager, ExitStack
import ctypes
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import errno
import json
import os
from pathlib import Path
import re
import uuid

from .learning_store_v2 import LearningStore, MAX_BYTES
from .studio_repository import StudioRepository, _components, _directory_id
from .learning_workspace import _reject_sensitive_relative
from .video_storage import (
    Approval, FileEvidence, ResultReceipt, VideoReference, _identity, _path_key,
    confirmations_valid, plan_removal,
)
from .video_storage_io import (
    Registration, RegistrySnapshot, RemovalIntent, StorageError, _check_open_path,
    _open_verified, _stage_path,
)
from shadowplayer_worker.privacy.verified_storage import write_verified_exclusive

_ROLE = "video-storage-registry/1"
_TERMINAL = frozenset(("restored", "aborted", "finalized"))
_STATES = _TERMINAL | {"prepared", "staged", "committed"}
_HEX = re.compile(r"[0-9a-f]{32}")
_SHA = re.compile(r"[0-9a-f]{64}")


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def _digest(value):
    return sha256(_canonical(value)).hexdigest()


def _ref(game, clip):
    if type(game) is not str or type(clip) is not str or not _HEX.fullmatch(game) or not _HEX.fullmatch(clip):
        raise StorageError("invalid_reference")
    return game + "/" + clip


def _split(reference):
    if type(reference) is not str or reference.count("/") != 1:
        raise StorageError("invalid_reference")
    game, clip = reference.split("/")
    _ref(game, clip)
    return game, clip


def inspect_file(path, digest):
    """Verify only an explicitly supplied local path against an expected digest."""
    if type(path) is not str or type(digest) is not str or not _SHA.fullmatch(digest):
        raise StorageError("invalid_binding")
    raw = Path(path)
    _components(raw)
    info = raw.lstat()
    file = FileEvidence(str(raw), info.st_dev, info.st_ino, info.st_size, digest, info.st_nlink,
                        True, False, "windows" if os.name == "nt" else "posix")
    _identity(file)
    with _open_verified(file):
        pass
    return file


def inspect_source(path, digest):
    """Accept only an explicitly bound ordinary local video, never app storage."""
    if type(path) is not str:
        raise StorageError("invalid_binding")
    raw = Path(path)
    if (raw.suffix.casefold() not in (".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi")
            or any(p.casefold().startswith((".shadowplayer-", ".pending-", ".stage-", ".restore-"))
                   for p in raw.parts[1:])):
        raise StorageError("invalid_binding")
    _reject_sensitive_relative(Path(*raw.parts[1:]))
    file = inspect_file(path, digest)
    with _open_verified(file) as (fd, parent):
        _check_open_path(fd, parent, file)
        os.lseek(fd, 0, os.SEEK_SET)
        head = os.read(fd, 12)
        if not (head[4:8] == b"ftyp" or head[:4] == b"\x1a\x45\xdf\xa3"
                or (head[:4] == b"RIFF" and head[8:12] == b"AVI ")):
            raise StorageError("invalid_binding")
    return file


def _bytes_from_handle(fd, size):
    if not 0 < size <= MAX_BYTES:
        raise StorageError("result_limit")
    os.lseek(fd, 0, os.SEEK_SET)
    data = bytearray()
    while len(data) < size:
        block = os.read(fd, min(1024 * 1024, size - len(data)))
        if not block:
            raise StorageError("file_identity")
        data.extend(block)
    return bytes(data)


def _video():
    # The controller is imported lazily to avoid a storage/controller import cycle.
    from shadowplayer_worker.app import native_video
    return native_video


def _review_proof(state, clip_id, source_digest, proposal_id, sequence):
    """Fingerprint one locally attested review and its exact numeric evidence."""
    video = _video()
    book, features, _ = video._model(state)
    truth = next((t for t in book.confirmed_truths()
                  if t.proposal_id == proposal_id and t.review_sequence == sequence), None)
    feature = next((f for f in features if truth is not None and f.evidence_id == truth.evidence_id
                    and f.clip_id == clip_id and f.clip_sha256 == source_digest), None)
    if truth is None or feature is None:
        raise StorageError("unverified_review")
    history = book.review_history(proposal_id)
    if not history or history[-1].sequence != sequence or history[-1].reviewer_id != "local_user":
        raise StorageError("unverified_review")
    scope = book.get_scope(feature.scope_id)
    proof = _digest((asdict(truth), feature._data(), asdict(scope)))
    return proof, truth, feature, scope


def _prediction(state, clip_id, source_digest, attestations):
    from shadowplayer_worker.learning.video_learning import VideoModel, _distance, _DISTANCE_LIMIT
    video = _video()
    video._state(state)
    book, features, model = video._model(state)
    accepted = []
    for truth in book.confirmed_truths():
        try:
            proof, truth, feature, scope = _review_proof(
                state, clip_id, source_digest, truth.proposal_id, truth.review_sequence)
        except StorageError:
            continue
        if proof in attestations:
            accepted.append((truth, feature, scope))
    if len(accepted) < 2:
        raise StorageError("independent_result_unverified")
    encoded = model.to_bytes()
    reloaded = VideoModel.from_bytes(encoded, trusted_reviews=True)
    if reloaded.to_bytes() != encoded:
        raise StorageError("independent_result_unverified")
    for truth, feature, scope in accepted:
        predicted = reloaded.predict(feature.frame, scope, feature.masks)
        label = (truth.link.binding_id, truth.link.object_id, truth.link.card_id)
        support = {f.frame.at_ms for t, f, s in accepted
                   if (t.link.binding_id, t.link.object_id, t.link.card_id) == label
                   and s.rect == scope.rect and sorted(f.masks) == sorted(feature.masks)
                   and _distance(feature.frame, f.frame) <= _DISTANCE_LIMIT}
        if predicted.status == "predicted" and predicted.label == label and len(support) >= 2:
            return _digest(label), len(support)
    raise StorageError("independent_result_unverified")


@dataclass(frozen=True)
class BoundResult:
    receipt: ResultReceipt
    archive: FileEvidence
    source_revision: int
    portable_digest: str
    attestations: tuple[str, ...]


def _intent(raw):
    try:
        data = dict(raw)
        data["target"] = FileEvidence(**data["target"])
        data["approvals"] = tuple(Approval(**a) for a in data["approvals"])
        if data["result"] is not None:
            result = dict(data["result"])
            result["file"] = FileEvidence(**result["file"])
            data["result"] = ResultReceipt(**result)
        intent = RemovalIntent(**data)
        _split(intent.reference_id)
        _identity(intent.target)
        if (intent.action not in ("delete_source", "clear_cache")
                or not _SHA.fullmatch(intent.plan_id)
                or intent.staging_path != _stage_path(intent.target, intent.intent_id)):
            raise ValueError()
        return intent
    except (TypeError, KeyError, ValueError):
        raise StorageError("invalid_journal") from None


def _journal(store):
    rows = [row for row in store.list_items(kind="session")
            if type(row["payload"]) is dict and row["payload"].get("role") == _ROLE]
    if len(rows) > 1:
        raise StorageError("invalid_journal")
    if not rows:
        return None
    row = rows[0]
    value = row["payload"]
    if (set(value) != {"role", "records", "events"} or type(value["records"]) is not list
            or type(value["events"]) is not list or len(value["records"]) > 256
            or len(value["events"]) > 2048):
        raise StorageError("invalid_journal")
    ids = set()
    for record in value["records"]:
        if type(record) is not dict or set(record) != {"intent", "state"} or record["state"] not in _STATES:
            raise StorageError("invalid_journal")
        intent = _intent(record["intent"])
        if intent.intent_id in ids:
            raise StorageError("invalid_journal")
        ids.add(intent.intent_id)
    for event in value["events"]:
        if (type(event) is not dict or set(event) != {"id", "state"}
                or type(event["id"]) is not str or event["state"] not in _STATES):
            raise StorageError("invalid_journal")
    return row


@contextmanager
def _extra_lease(repo):
    # Match the repository's namespace lock without nesting its process-wide
    # non-reentrant writer lock. The first repository guard holds that lock.
    identity = repo._namespace_id()
    if identity is None:
        raise StorageError("incomplete_registry")
    if os.name == "nt":
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateMutexW
        create.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        create.restype = wintypes.HANDLE
        wait = kernel.WaitForSingleObject
        wait.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        wait.restype = wintypes.DWORD
        release, close = kernel.ReleaseMutex, kernel.CloseHandle
        release.argtypes = close.argtypes = [wintypes.HANDLE]
        release.restype = close.restype = wintypes.BOOL
        key = sha256(os.path.normcase(str(repo._namespace / "learning.spdb")).encode("utf-8")).hexdigest()
        handle = create(None, False, "Local\\ShadowPlayer.WorkspaceDatabase." + key)
        if not handle:
            raise StorageError("registry_busy")
        acquired = False
        try:
            acquired = wait(handle, 0) in (0, 0x80)
            if not acquired:
                raise StorageError("registry_busy")
            if repo._namespace_id() != identity:
                raise StorageError("registry_changed")
            repo._namespace_identity = identity
            yield
        finally:
            repo._namespace_identity = None
            if acquired:
                release(handle)
            close(handle)
    elif __import__("sys").platform.startswith("linux"):
        import fcntl
        fd = os.open(repo._namespace, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if (os.fstat(fd).st_dev, os.fstat(fd).st_ino) != identity:
                raise StorageError("registry_changed")
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise StorageError("registry_busy") from None
            if repo._namespace_id() != identity:
                raise StorageError("registry_changed")
            repo._namespace_identity = identity
            try:
                yield
            finally:
                repo._namespace_identity = None
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
    else:
        raise StorageError("unsupported_platform")


class VideoUseLeases:
    """Cooperate across studio processes; this cannot detect unrelated programs.

    All studio decoders and previews must hold a lease for their entire use.
    A conflicting lease is rejected rather than waited on.
    """

    @contextmanager
    def hold(self, file):
        identity = _identity(file)
        if os.name == "nt":
            from ctypes import wintypes
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            create, wait = kernel.CreateSemaphoreW, kernel.WaitForSingleObject
            release, close = kernel.ReleaseSemaphore, kernel.CloseHandle
            create.argtypes = [ctypes.c_void_p, wintypes.LONG, wintypes.LONG, wintypes.LPCWSTR]
            create.restype = wintypes.HANDLE
            wait.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            wait.restype = wintypes.DWORD
            release.argtypes = [wintypes.HANDLE, wintypes.LONG, ctypes.c_void_p]
            release.restype = wintypes.BOOL
            close.argtypes = [wintypes.HANDLE]
            close.restype = wintypes.BOOL
            name = "Local\\ShadowPlayer.VideoUse." + _digest(identity)
            handle = create(None, 1, 1, name)
            if not handle:
                raise StorageError("usage_unverified")
            acquired = False
            try:
                acquired = wait(handle, 0) == 0
                if not acquired:
                    raise StorageError("source_in_use")
                with _open_verified(file) as (fd, parent):
                    _check_open_path(fd, parent, file)
                yield
            finally:
                if acquired:
                    release(handle, 1, None)
                close(handle)
        elif __import__("sys").platform.startswith("linux") and file.platform == "posix":
            import fcntl
            with _open_verified(file) as (fd, parent):
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as error:
                    code = "source_in_use" if error.errno in (errno.EACCES, errno.EAGAIN) else "usage_unverified"
                    raise StorageError(code) from None
                try:
                    _check_open_path(fd, parent, file)
                    yield
                finally:
                    fcntl.flock(fd, fcntl.LOCK_UN)
        else:
            raise StorageError("usage_unverified")


class VideoRegistry:
    """All explicitly registered roots and volatile session bindings."""

    def __init__(self, repository):
        self.repository = repository
        roots = (repository._root, *repository._other_roots)
        self.repositories = [repository] + [
            StudioRepository(root, registered_roots=roots) for root in repository._other_roots
        ]
        if len({repo._root_id for repo in self.repositories}) != len(self.repositories):
            raise StorageError("incomplete_registry")
        self.repositories.sort(key=lambda repo: os.path.normcase(str(repo._root)))
        self.sources: dict[str, FileEvidence] = {}
        self.attested: dict[str, set[str]] = {}
        self.results: dict[str, BoundResult] = {}
        self.owned_intents: set[str] = set()

    @contextmanager
    def transaction(self):
        # The repository lease covers all games and every durable publication.
        for repo in self.repositories:
            repo._check_root()
        with self.repositories[0]._guard() as exists:
            if not exists:
                raise StorageError("incomplete_registry")
            with ExitStack() as leases:
                for repo in self.repositories[1:]:
                    leases.enter_context(_extra_lease(repo))
                with ExitStack() as handles:
                    yield _Transaction(self, handles)

    def close(self):
        self.sources.clear()
        self.attested.clear()
        self.results.clear()
        self.owned_intents.clear()


class _Transaction:
    def __init__(self, registry, handles):
        self.registry = registry
        self.repo = registry.repository
        self.handles = handles
        self.docs = {}
        self.journals = {}
        self.repos = {}
        self._refresh()

    def _refresh(self):
        self.docs, self.journals, self.repos = {}, {}, {}
        for repo in self.registry.repositories:
            for game in repo._game_ids():
                if game in self.repos:
                    raise StorageError("ambiguous_game")
                self.repos[game] = repo
                store, _, _ = repo._load(game)
                try:
                    revision, value = store.read_document("video")
                    if value is not None:
                        _video()._state(value)
                    self.docs[game] = (revision, value)
                    self.journals[game] = _journal(store)
                finally:
                    store.close()

    def _records(self):
        records = {}
        for game, row in self.journals.items():
            if row is None:
                continue
            for record in row["payload"]["records"]:
                intent = _intent(record["intent"])
                if _split(intent.reference_id)[0] != game or intent.intent_id in records:
                    raise StorageError("invalid_journal")
                records[intent.intent_id] = (intent, record["state"])
        return records

    def snapshot(self):
        entries = []
        stamps = []
        staged = {i.reference_id: i.target for i, state in self._records().values()
                  if i.intent_id in self.registry.owned_intents and state in ("staged", "committed")}
        for game, (revision, value) in sorted(self.docs.items()):
            stamps.append((game, revision, _digest(value)))
            if value is None:
                continue
            for clip in value["clips"]:
                if not clip["path"]:
                    continue
                ref = _ref(game, clip["id"])
                source = self.registry.sources.get(ref)
                if source is None or source.digest != clip["sha256"] or source.path != clip["path"]:
                    raise StorageError("incomplete_registry")
                # Reopen explicit bindings, never paths supplied by a document.
                # A staged target is held and checked by the storage transaction.
                if staged.get(ref) != source:
                    with _open_verified(source) as (fd, parent):
                        _check_open_path(fd, parent, source)
                result = self.registry.results.get(ref)
                entries.append(Registration(VideoReference(ref, source), False,
                                            result.receipt.file if result else None))
        media = [entry.reference.source for entry in entries]
        result_files = [entry.result for entry in entries if entry.result is not None]
        for index, file in enumerate(result_files):
            if any(_identity(file) == _identity(other)
                   or (file.platform, _path_key(file)) == (other.platform, _path_key(other))
                   for other in (*media, *result_files[:index])):
                raise StorageError("result_is_media")
            with _open_verified(file) as (fd, parent):
                _check_open_path(fd, parent, file)
        bindings = [(key, asdict(value)) for key, value in sorted(self.registry.sources.items())]
        results = [(key, asdict(value)) for key, value in sorted(self.registry.results.items())]
        return RegistrySnapshot(_digest((stamps, bindings, results)), tuple(entries))

    def verify_result(self, reference_id):
        binding = self.registry.results.get(reference_id)
        source = self.registry.sources.get(reference_id)
        if binding is None or source is None:
            return None
        receipt = binding.receipt
        game, clip = _split(reference_id)
        revision, current = self.docs[game]
        if (current is None or revision != binding.source_revision
                or _digest(_video()._portable(current)) != binding.portable_digest):
            raise StorageError("independent_result_stale")
        if receipt.source_reference_id != reference_id or receipt.source_digest != source.digest:
            raise StorageError("independent_result_unverified")
        # Keep both archive and SQLite handles open until the lease is released.
        afd, aparent = self.handles.enter_context(_open_verified(binding.archive))
        _check_open_path(afd, aparent, binding.archive)
        fd, parent = self.handles.enter_context(_open_verified(receipt.file))
        _check_open_path(fd, parent, receipt.file)
        data = _bytes_from_handle(fd, receipt.file.size)
        store = LearningStore.from_bytes(data, game)
        try:
            marker = store.get(1)["payload"]
            if marker != {"role": "video-result/1", "result_id": receipt.result_id,
                          "source_reference": reference_id, "source_digest": source.digest,
                          "archive_sha256": binding.archive.digest}:
                raise StorageError("independent_result_unverified")
            revision, state = store.read_document("video")
            if revision != receipt.revision or state is None:
                raise StorageError("independent_result_unverified")
            label, support = _prediction(state, clip, source.digest, binding.attestations)
            if label != receipt.prediction_label or support != receipt.prediction_support:
                raise StorageError("independent_result_unverified")
        finally:
            store.close()
        return receipt

    def _save(self, game, journal, video=None):
        repo = self.repos[game]
        target = repo._path(game)
        directory_id = _directory_id(target.parent)
        store, original, stamp = repo._load(game)
        try:
            old = _journal(store)
            if old != self.journals[game]:
                raise StorageError("registry_changed")
            if old is None:
                store.add("session", journal)
            else:
                store.update(old["id"], journal, expected_revision=old["revision"])
            if video is not None:
                revision, _ = store.read_document("video")
                if revision != self.docs[game][0]:
                    raise StorageError("registry_changed")
                _video()._state(video)
                store.write_document("video", revision, video, "Video storage reference")
            replacement = store.to_bytes()
        finally:
            store.close()
        repo._publish(game, target, directory_id, original, stamp, replacement)
        self._refresh()

    def _change(self, intent, state, *, video=None):
        game, _ = _split(intent.reference_id)
        old = self.journals[game]
        journal = (json.loads(_canonical(old["payload"])) if old else
                   {"role": _ROLE, "records": [], "events": []})
        found = [r for r in journal["records"] if r["intent"]["intent_id"] == intent.intent_id]
        if found:
            if len(found) != 1 or _intent(found[0]["intent"]) != intent:
                raise StorageError("invalid_journal")
            found[0]["state"] = state
        else:
            if state != "prepared" or len(journal["records"]) >= 256:
                raise StorageError("journal_limit")
            journal["records"].append({"intent": asdict(intent), "state": state})
        if len(journal["events"]) >= 2048:
            raise StorageError("journal_limit")
        journal["events"].append({"id": intent.intent_id, "state": state})
        self._save(game, journal, video)

    def persist_intent(self, intent):
        if intent.intent_id in self._records() or intent.action != "delete_source":
            raise StorageError("invalid_intent")
        snapshot = self.snapshot()
        entries = [e for e in snapshot.entries if e.reference.reference_id == intent.reference_id]
        if (snapshot.revision != intent.revision or len(entries) != 1
                or entries[0].reference.source != intent.target
                or self.verify_result(intent.reference_id) != intent.result
                or intent.staging_path != _stage_path(intent.target, intent.intent_id)):
            raise StorageError("invalid_intent")
        plan = plan_removal(tuple(e.reference for e in snapshot.entries), intent.reference_id,
                            intent.action, intent.result)
        if plan.plan_id != intent.plan_id or not confirmations_valid(plan, intent.approvals):
            raise StorageError("invalid_intent")
        self._change(intent, "prepared")
        self.registry.owned_intents.add(intent.intent_id)

    def get_intent(self, intent_id):
        if intent_id not in self.registry.owned_intents:
            return None
        return self._records().get(intent_id)

    def pending_intents(self):
        return tuple(pair for pair in self._records().values() if pair[1] not in _TERMINAL)

    def set_intent_state(self, intent_id, expected, state):
        record = self.get_intent(intent_id)
        allowed = {("prepared", "staged"), ("prepared", "aborted"), ("prepared", "restored"),
                   ("staged", "restored"), ("committed", "finalized")}
        if record is None or record[1] != expected or (expected, state) not in allowed:
            raise StorageError("invalid_intent_state")
        self._change(record[0], state)

    def _unlink_video(self, game, clip):
        revision, value = self.docs[game]
        if value is None:
            raise StorageError("unknown_reference")
        updated = json.loads(_canonical(value))
        matches = [c for c in updated["clips"] if c["id"] == clip]
        if len(matches) != 1:
            raise StorageError("unknown_reference")
        matches[0]["path"], matches[0]["area"] = "", None
        return updated

    def commit(self, revision, reference_id, action, *, intent_id=None):
        snapshot = self.snapshot()
        record = self.get_intent(intent_id)
        if (snapshot.revision != revision or action != "delete_source" or record is None
                or record[1] != "staged" or record[0].reference_id != reference_id):
            raise StorageError("registry_changed")
        intent = record[0]
        if self.verify_result(reference_id) != intent.result:
            raise StorageError("independent_result_unverified")
        game, clip = _split(reference_id)
        self._change(intent, "committed", video=self._unlink_video(game, clip))

    def unlink(self, game, clip, expected_revision):
        if game not in self.docs or self.docs[game][0] != expected_revision:
            raise StorageError("registry_changed")
        value = self.docs[game][1]
        if value is None or not any(c["id"] == clip for c in value["clips"]):
            raise StorageError("unknown_reference")
        if any(_split(i.reference_id) == (game, clip) for i, _ in self.pending_intents()):
            raise StorageError("recovery_required")
        old = self.journals[game]
        journal = (json.loads(_canonical(old["payload"])) if old else
                   {"role": _ROLE, "records": [], "events": []})
        self._save(game, journal, self._unlink_video(game, clip))


def bind_independent_result(registry, repo, game, archive_path):
    """Create immutable SQLite snapshots after verifying an explicit video export."""
    if type(archive_path) is not str or Path(archive_path).suffix.casefold() != ".spvideo":
        raise StorageError("invalid_archive")
    data = repo.read_import(archive_path)
    if len(data) > 8 * 1024 * 1024:
        raise StorageError("invalid_archive")
    archive = inspect_file(archive_path, sha256(data).hexdigest())
    video = _video()
    outer = video._fields(video._json(data), "body sha256")
    body = video._fields(outer["body"], "format game_id state model_sha256")
    if (outer["sha256"] != video._digest(body) or body["format"] != "shadowplayer-video-v1"
            or body["game_id"] != game):
        raise StorageError("invalid_archive")
    revision, current = repo.read(game, "video")
    if current is None or _canonical(body["state"]) != _canonical(video._portable(current)):
        raise StorageError("registry_changed")
    portable = video._state(body["state"])
    _, _, model = video._model(portable)
    if sha256(model.to_bytes()).hexdigest() != body["model_sha256"]:
        raise StorageError("invalid_archive")
    candidates = []
    for ref, source in registry.sources.items():
        source_game, clip = _split(ref)
        if source_game != game:
            continue
        matches = [c for c in current["clips"] if c["id"] == clip and c["sha256"] == source.digest
                   and c["path"] == source.path]
        if len(matches) != 1:
            raise StorageError("registry_changed")
        proofs = tuple(sorted(registry.attested.get(ref, ())))
        if not proofs:
            continue
        label, support = _prediction(portable, clip, source.digest, proofs)
        with _open_verified(source):
            pass
        candidates.append((ref, source, label, support, proofs))
    if not candidates:
        raise StorageError("source_not_bound")
    new = {}
    with repo._guard() as exists:
        if not exists:
            raise StorageError("unknown_game")
        original, _, _ = repo._load(game)
        try:
            if _canonical(original.read_document("video")) != _canonical((revision, current)):
                raise StorageError("registry_changed")
        finally:
            original.close()
        target_dir = repo._path(game).parent
        directory_id = _directory_id(target_dir)
        for ref, source, label, support, proofs in candidates:
            result_id = uuid.uuid4().hex
            store = LearningStore.create(game)
            try:
                store.add("session", {"role": "video-result/1", "result_id": result_id,
                                      "source_reference": ref, "source_digest": source.digest,
                                      "archive_sha256": archive.digest})
                result_revision = store.write_document("video", 0, portable, "Independent video result")
                data_bytes = store.to_bytes()
            finally:
                store.close()
            target = target_dir / ("video-result-" + result_id + ".spdb")
            if _directory_id(target_dir) != directory_id:
                raise StorageError("registry_changed")
            repo._check_namespace()
            write_verified_exclusive(target, data_bytes)
            result_file = inspect_file(str(target), sha256(data_bytes).hexdigest())
            receipt = ResultReceipt(result_file, result_file.digest, True, True, True, "sqlite",
                                    result_id, result_revision, ref, source.digest, label, support)
            new[ref] = BoundResult(receipt, archive, revision, _digest(portable), proofs)
        if _directory_id(target_dir) != directory_id:
            raise StorageError("registry_changed")
    # Verify every new result before granting any session capability.
    previous = registry.results.copy()
    registry.results.update(new)
    try:
        with registry.transaction() as tx:
            for ref in new:
                tx.verify_result(ref)
    except Exception:
        registry.results = previous
        raise
    return tuple(sorted(new))
