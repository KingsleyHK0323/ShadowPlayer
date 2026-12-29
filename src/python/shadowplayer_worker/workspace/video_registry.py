"""Durable, session-bound video storage registry over the studio repository.

Stored paths are data, never authority. Only explicit session bindings can
supply file capabilities to the physical-removal service.
"""

# OpenAI-Codex_SourceCode01
# OpenAI-Codex_VideoResultBounded58
# OpenAI-Codex_WindowProofX
# OpenAI-Codex_InventoryRegistryY
# OpenAI-Codex_VideoGroupAF
# OpenAI-Codex_ReceiptGuardAI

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
    confirmations_valid, plan_removal, result_available,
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
    """Fingerprint the exact locally reviewed evidence, scope and feature."""
    video = _video()
    if type(sequence) is not int or sequence < 1:
        raise StorageError("unverified_review")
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
    evidence = book.get_evidence(feature.evidence_id)
    clips = [c for c in state["clips"] if c["id"] == clip_id and c["sha256"] == source_digest]
    if scope is None or evidence is None or len(clips) != 1:
        raise StorageError("unverified_review")
    clip = clips[0]
    at = feature.frame.at_ms
    window = (evidence.start_ms, evidence.end_ms)
    standard = (max(clip["start"], at - 1000), min(clip["end"], at + 1001))
    if (scope.clip_id != clip_id or evidence.scope_id != scope.id
            or (scope.start_ms, scope.end_ms) != (clip["start"], clip["end"])
            or not scope.start_ms <= at < scope.end_ms
            or window not in ((at, at + 1), standard)
            or not evidence.start_ms <= truth.link.input_ms < evidence.end_ms):
        raise StorageError("unverified_review")
    # A session proof must not survive replacement by another valid window.
    proof = _digest((asdict(truth), feature._data(), asdict(scope), asdict(evidence)))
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
    members: tuple[str, ...] = ()


def _bundle_marker(game, result_id, archive, portable_digest, candidates):
    # OpenAI-Codex_VideoResultBounded58
    return {"role": "video-result/2", "game": game, "result_id": result_id,
            "archive_sha256": archive.digest, "portable_sha256": portable_digest,
            "members": [{"reference": ref, "source_sha256": source.digest,
                         "source_identity": _digest(asdict(source)), "attestations": list(proofs),
                         "prediction_label": label, "prediction_support": support}
                        for ref, source, label, support, proofs in candidates]}


def _intent_data(intent):
    # JSON arrays preserve the exact approval order without weakening the store.
    data = asdict(intent)
    data["approvals"] = [asdict(approval) for approval in intent.approvals]
    return data


def _intent(raw):
    try:
        data = dict(raw)
        if (type(data["approvals"]) is not list or any(
                type(a) is not dict or set(a) != {"plan_id", "stage", "confirmed"}
                or type(a["plan_id"]) is not str or type(a["stage"]) is not str
                or type(a["confirmed"]) is not bool for a in data["approvals"])):
            raise ValueError()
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


# OpenAI-Codex_JournalReadAK: Inspect only the selected game's guarded, in-memory journal.
def mapping_needs_manual_recovery(repository, game_id, revision) -> bool:
    """Return a conservative reminder; this grants no recovery or file capability."""
    if type(repository) is not StudioRepository:
        return True
    return _mapping_needs_manual_recovery(repository, game_id, revision)


# OpenAI-Codex_JournalReadAK: Keep guarded journal inspection separate from the public type gate.
def _mapping_needs_manual_recovery(repository, game_id, revision) -> bool:
    if (type(game_id) is not str or _HEX.fullmatch(game_id) is None
            or type(revision) is not int or not 0 <= revision <= 2**63 - 1):
        return True
    try:
        # Match StudioRepository.read's guard and load in the same critical section.
        with repository._guard() as exists:
            if not exists:
                return True
            store, _, _ = repository._load(game_id)
            try:
                current, value = store.read_document("video")
                if type(current) is not int or current != revision:
                    return True
                if value is None:
                    return current != 0 or _journal(store) is not None
                if current <= 0:
                    return True
                # Historical sync times remain opaque in this read-only reminder.
                state = _video()._state(value, read_legacy_sync=True)
                clips = {clip["id"]: clip for clip in state["clips"]}
                row = _journal(store)
                if row is None:
                    return False
                records = {}
                for record in row["payload"]["records"]:
                    intent = _intent(record["intent"])
                    game, clip = _split(intent.reference_id)
                    stages = ("review", "delete_source") if intent.action == "delete_source" else ("confirm",)
                    if (game != game_id or clip not in clips or clips[clip]["sha256"] != intent.target.digest
                            or intent.intent_id in records or type(intent.revision) is not str
                            or _SHA.fullmatch(intent.revision) is None
                            or len(intent.approvals) != len(stages)
                            or any(a.plan_id != intent.plan_id or a.stage != stage or a.confirmed is not True
                                   for a, stage in zip(intent.approvals, stages))):
                        return True
                    if (intent.action == "delete_source"
                            and (not result_available(intent.result, intent.target)
                                 or intent.result.source_reference_id != intent.reference_id)):
                        return True
                    records[intent.intent_id] = record["state"]
                # A terminal record is only conclusive when its event history agrees.
                transitions = {"prepared": {"staged", "aborted", "restored"},
                               "staged": {"restored", "committed"}, "committed": {"finalized"}}
                last = {}
                for event in row["payload"]["events"]:
                    intent_id, status = event["id"], event["state"]
                    if intent_id not in records:
                        return True
                    previous = last.get(intent_id)
                    if ((previous is None and status != "prepared")
                            or (previous is not None and status not in transitions.get(previous, ()))):
                        return True
                    last[intent_id] = status
                return last != records or any(status not in _TERMINAL for status in records.values())
            finally:
                store.close()
    except Exception:
        # An unavailable or changed store must never be treated as a clean journal.
        return True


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
        # Inventory evidence never grants a source capability.
        self.inventory: dict[str, tuple[int, str, FileEvidence]] = {}
        self.attested: dict[str, set[str]] = {}
        self.results: dict[str, BoundResult] = {}
        self.owned_intents: set[str] = set()
        # Archive identities are comparison evidence only, never capabilities.
        self.archive_history: dict[str, set[FileEvidence]] = {}
        self.retired_archives: set[FileEvidence] = set()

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
        self.inventory.clear()
        self.attested.clear()
        self.results.clear()
        self.owned_intents.clear()
        self.archive_history.clear()
        self.retired_archives.clear()

    def check_archive(self, archive):
        """Reject retired exports, including aliases and replaced paths."""
        retained = len(self.retired_archives) + sum(len(items) for items in self.archive_history.values())
        for old in self.retired_archives:
            if (_identity(old) == _identity(archive)
                    or (old.platform, _path_key(old)) == (archive.platform, _path_key(archive))):
                raise StorageError("independent_result_stale")
        if retained >= 2048:
            raise StorageError("too_many_requests")

    def remember_archive(self, result_id, archive):
        self.check_archive(archive)
        self.archive_history.setdefault(result_id, set()).add(archive)

    def retire_result(self, reference):
        """Drop the whole result group without modifying any persistent file."""
        binding = self.results.get(reference)
        if binding is None:
            return
        result_id = binding.receipt.result_id
        self.retired_archives.update(self.archive_history.pop(result_id, ()))
        for ref, other in list(self.results.items()):
            if other.receipt.result_id == result_id:
                self.retired_archives.add(other.archive)
                del self.results[ref]


class _Transaction:
    def __init__(self, registry, handles):
        self.registry = registry
        self.repo = registry.repository
        self.handles = handles
        self._held_files = {}
        self._held_target = None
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

    @contextmanager
    def hold_target(self, target, check):
        # The storage service already holds the exclusive deletion handle.
        if self._held_target is not None or not callable(check):
            raise StorageError("invalid_intent")
        self._held_target = (target, check)
        try:
            check()
            yield
        finally:
            self._held_target = None

    def reference_rows(self):
        """Resolve registered metadata without opening unselected files.

        Inventory receipts are valid only for the exact document revision and
        row. A genuine binding always takes precedence, even when invalid.
        """
        rows, paths, identities, files = [], {}, {}, {}
        for game, (revision, value) in sorted(self.docs.items()):
            for clip in (value or {}).get("clips", ()):
                path = clip["path"]
                if not path:
                    continue
                if (not Path(path).is_absolute() or str(Path(path)) != path
                        or ".." in Path(path).parts or path.startswith(("//", "\\\\")) or any(c in path for c in "*?[]")):
                    raise StorageError("incomplete_registry")
                ref = _ref(game, clip["id"])
                normalized = os.path.normcase(os.path.normpath(path))
                identity = (path, clip["sha256"])
                if normalized in paths and paths[normalized] != identity:
                    raise StorageError("registry_changed")
                paths[normalized] = identity
                source = self.registry.sources.get(ref)
                if source is None:
                    receipt = self.registry.inventory.get(ref)
                    if receipt is not None and receipt[:2] == (revision, _digest(clip)):
                        source = receipt[2]
                if source is not None:
                    if source.path != path or source.digest != clip["sha256"] or source.links != 1:
                        raise StorageError("registry_changed")
                    try:
                        physical = _identity(source)
                    except ValueError:
                        raise StorageError("registry_changed") from None
                    if path in files and files[path] != source:
                        raise StorageError("registry_changed")
                    files[path] = source
                    previous = identities.get(physical)
                    if previous is not None and previous != identity:
                        raise StorageError("registry_changed")
                    identities[physical] = identity
                rows.append((ref, clip, source))
        return tuple(rows)


    def delete_reference_files(self, reference_id):
        """Freeze only currently registered, explicitly verified peer identities."""
        rows = self.reference_rows()
        selected = [source for ref, _, source in rows if ref == reference_id]
        if (len(selected) != 1 or selected[0] is None
                or self.registry.sources.get(reference_id) != selected[0]):
            raise StorageError("source_not_bound")
        files = []
        for ref, _, source in rows:
            if source is None:
                raise StorageError("incomplete_registry")
            if ref == reference_id:
                # The selected source is verified through its held staging handle.
                continue
            files.append(source)
            binding = self.registry.results.get(ref)
            if binding is not None:
                game, _ = _split(ref)
                if (binding.source_revision != self.docs[game][0]
                        or binding.receipt.source_reference_id != ref
                        or binding.receipt.source_digest != source.digest):
                    raise StorageError("independent_result_stale")
                files.extend((binding.receipt.file, binding.archive))
        return tuple(dict.fromkeys(files))

    def snapshot(self):
        entries = []
        stamps = []
        staged = {}
        for intent, state in self._records().values():
            if intent.intent_id in self.registry.owned_intents and state in ("staged", "committed"):
                if intent.reference_id in staged:
                    raise StorageError("invalid_journal")
                staged[intent.reference_id] = intent
        for game, (revision, value) in sorted(self.docs.items()):
            stamps.append((game, revision, _digest(value)))
        for ref, clip, source in self.reference_rows():
            if source is None:
                raise StorageError("incomplete_registry")
            pending = staged.get(ref)
            if pending is not None:
                if (pending.target != source or self.registry.sources.get(ref) != source
                        or self._held_target is None or self._held_target[0] != source):
                    raise StorageError("recovery_required")
                self._held_target[1]()
            elif self._held_target is not None and self._held_target[0] == source:
                self._held_target[1]()
            # Other files are represented by verified session metadata only.
            # The selected removal target and its result are verified separately.
            result = self.registry.results.get(ref)
            group = result.receipt.result_id if result and result.members else None
            entries.append(Registration(VideoReference(ref, source), False,
                                        result.receipt.file if result else None, group))
        media = [entry.reference.source for entry in entries]
        results = [entry for entry in entries if entry.result is not None]
        for index, entry in enumerate(results):
            file = entry.result
            def aliases(other):
                return (_identity(file) == _identity(other)
                        or (file.platform, _path_key(file)) == (other.platform, _path_key(other)))
            if any(aliases(other) for other in media):
                raise StorageError("result_is_media")
            for other in results[:index]:
                if aliases(other.result) and (file != other.result or entry.result_group is None
                        or entry.result_group != other.result_group):
                    raise StorageError("result_is_media")
            if file.links != 1:
                raise StorageError("independent_result_unverified")
            # Result files are verified only for the explicitly selected target.
        bindings = [(key, asdict(value)) for key, value in sorted(self.registry.sources.items())]
        results = [(key, asdict(value)) for key, value in sorted(self.registry.results.items())]
        inventory = [(key, revision, fingerprint, asdict(file))
                     for key, (revision, fingerprint, file) in sorted(self.registry.inventory.items())]
        return RegistrySnapshot(_digest((stamps, bindings, results, inventory)), tuple(entries))

    def _hold(self, file):
        pair = self._held_files.get(file)
        if pair is None:
            pair = self.handles.enter_context(_open_verified(file))
            self._held_files[file] = pair
        _check_open_path(pair[0], pair[1], file)
        return pair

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
        if receipt.source_reference_id != reference_id or not result_available(receipt, source):
            raise StorageError("independent_result_unverified")
        marker = {"role": "video-result/1", "result_id": receipt.result_id,
                  "source_reference": reference_id, "source_digest": source.digest,
                  "archive_sha256": binding.archive.digest}
        if binding.members:
            members = binding.members
            if (type(members) is not tuple or not 2 <= len(members) <= 256
                    or members != tuple(sorted(set(members))) or reference_id not in members):
                raise StorageError("independent_result_unverified")
            candidates = []
            for ref in members:
                member_game, member_clip = _split(ref)
                other = self.registry.results.get(ref)
                media = self.registry.sources.get(ref)
                if (member_game != game or other is None or media is None
                        or other.members != members or other.archive != binding.archive
                        or other.source_revision != revision
                        or other.portable_digest != binding.portable_digest
                        or other.receipt.file != receipt.file
                        or other.receipt.result_id != receipt.result_id
                        or other.receipt.revision != receipt.revision
                        or other.receipt.source_reference_id != ref
                        or not result_available(other.receipt, media)
                        or other.attestations != tuple(sorted(self.registry.attested.get(ref, ())))
                        or not any(c["id"] == member_clip and c["sha256"] == media.digest
                                   and c["path"] == media.path for c in current["clips"])):
                    raise StorageError("independent_result_unverified")
                candidates.append((ref, media, other.receipt.prediction_label,
                                   other.receipt.prediction_support, other.attestations))
            marker = _bundle_marker(game, receipt.result_id, binding.archive,
                                    binding.portable_digest, candidates)
        # Retain both handles for the transaction, including across a staged move.
        self._hold(binding.archive)
        fd, parent = self._hold(receipt.file)
        store = LearningStore.from_bytes(_bytes_from_handle(fd, receipt.file.size), game)
        try:
            if _canonical(store.get(1)["payload"]) != _canonical(marker):
                raise StorageError("independent_result_unverified")
            result_revision, state = store.read_document("video")
            if (result_revision != receipt.revision or state is None
                    or _digest(state) != binding.portable_digest):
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
            journal["records"].append({"intent": _intent_data(intent), "state": state})
        if len(journal["events"]) >= 2048:
            raise StorageError("journal_limit")
        journal["events"].append({"id": intent.intent_id, "state": state})
        self._save(game, journal, video)

    def persist_intent(self, intent):
        if (intent.intent_id in self._records() or intent.action != "delete_source"
                or self.registry.sources.get(intent.reference_id) != intent.target):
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
        if self.registry.sources.get(reference_id) != intent.target:
            raise StorageError("source_not_bound")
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
    """Bind an explicitly exported snapshot; never trust a disk file by name."""
    if type(archive_path) is not str or Path(archive_path).suffix.casefold() != ".spvideo":
        raise StorageError("invalid_archive")
    data = repo.read_import(archive_path)
    if len(data) > 8 * 1024 * 1024:
        raise StorageError("invalid_archive")
    archive = inspect_file(archive_path, sha256(data).hexdigest())
    registry.check_archive(archive)
    video = _video()
    outer = video._fields(video._json(data), "body sha256")
    body = video._fields(outer["body"], "format game_id state model_sha256")
    if (outer["sha256"] != video._digest(body) or body["format"] != "shadowplayer-video-v1"
            or body["game_id"] != game):
        raise StorageError("invalid_archive")
    portable = video._state(body["state"])
    _, _, model = video._model(portable)
    if sha256(model.to_bytes()).hexdigest() != body["model_sha256"]:
        raise StorageError("invalid_archive")
    portable_digest = _digest(portable)
    # One registry lease covers all roots, source identities and publication.
    with registry.transaction() as tx:
        if tx.repos.get(game) is not repo:
            raise StorageError("unknown_game")
        revision, current = tx.docs[game]
        if current is None or _canonical(portable) != _canonical(video._portable(current)):
            raise StorageError("registry_changed")
        afd, aparent = tx.handles.enter_context(_open_verified(archive))
        _check_open_path(afd, aparent, archive)
        snapshot = tx.snapshot()
        candidates, held = [], []
        for ref, source in sorted(registry.sources.items()):
            source_game, clip = _split(ref)
            if source_game != game:
                continue
            matches = [c for c in current["clips"] if c["id"] == clip
                       and c["sha256"] == source.digest and c["path"] == source.path]
            if len(matches) != 1:
                raise StorageError("registry_changed")
            proofs = tuple(sorted(registry.attested.get(ref, ())))
            if not proofs:
                continue
            for entry in snapshot.entries:
                if entry.reference.reference_id == ref:
                    continue
                other = entry.reference.source
                if (_identity(source) == _identity(other)
                        or (source.platform, _path_key(source)) == (other.platform, _path_key(other))):
                    raise StorageError("shared_file")
            fd, parent = tx.handles.enter_context(_open_verified(source))
            _check_open_path(fd, parent, source)
            held.append((fd, parent, source))
            label, support = _prediction(portable, clip, source.digest, proofs)
            candidates.append((ref, source, label, support, proofs))
        if not candidates:
            raise StorageError("source_not_bound")
        members = tuple(item[0] for item in candidates)
        prior = {ref: b for ref, b in registry.results.items()
                 if b.archive.digest == archive.digest or _identity(b.archive) == _identity(archive)
                 or (b.archive.platform, _path_key(b.archive)) == (archive.platform, _path_key(archive))}
        if prior:
            if set(prior) != set(members):
                raise StorageError("independent_result_stale")
            for ref, source, label, support, proofs in candidates:
                bound = prior[ref]
                if (bound.archive.digest != archive.digest or bound.source_revision != revision
                        or bound.portable_digest != portable_digest or bound.attestations != proofs
                        or bound.members != (members if len(members) > 1 else ())
                        or bound.receipt.source_digest != source.digest
                        or bound.receipt.prediction_label != label or bound.receipt.prediction_support != support
                        or tx.verify_result(ref) != bound.receipt):
                    raise StorageError("independent_result_stale")
            # A separately exported copy is accepted only after the old binding
            # and both archives have been verified. No file is replaced.
            try:
                registry.results.update({ref: replace(bound, archive=archive) for ref, bound in prior.items()})
                for ref in members:
                    if tx.verify_result(ref) != prior[ref].receipt:
                        raise StorageError("independent_result_unverified")
                registry.remember_archive(next(iter(prior.values())).receipt.result_id, archive)
            except Exception:
                registry.results.update(prior)
                raise
            return members
        result_id = uuid.uuid4().hex
        marker = (_bundle_marker(game, result_id, archive, portable_digest, candidates)
                  if len(members) > 1 else
                  {"role": "video-result/1", "result_id": result_id,
                   "source_reference": members[0], "source_digest": candidates[0][1].digest,
                   "archive_sha256": archive.digest})
        store = LearningStore.create(game)
        try:
            store.add("session", marker)
            result_revision = store.write_document("video", 0, portable, "Independent video result")
            data_bytes = store.to_bytes()
        finally:
            store.close()
        target_dir = repo._path(game).parent
        directory_id = _directory_id(target_dir)
        target = target_dir / ("video-result-" + result_id + ".spdb")
        for fd, parent, source in held:
            _check_open_path(fd, parent, source)
        _check_open_path(afd, aparent, archive)
        if _directory_id(target_dir) != directory_id:
            raise StorageError("registry_changed")
        repo._check_namespace()
        write_verified_exclusive(target, data_bytes)
        result_file = inspect_file(str(target), sha256(data_bytes).hexdigest())
        if _directory_id(target_dir) != directory_id:
            raise StorageError("registry_changed")
        new = {}
        for ref, source, label, support, proofs in candidates:
            receipt = ResultReceipt(result_file, result_file.digest, True, True, True, "sqlite",
                                    result_id, result_revision, ref, source.digest, label, support)
            new[ref] = BoundResult(receipt, archive, revision, portable_digest, proofs,
                                   members if len(members) > 1 else ())
        # A failed readback leaves the exclusive file intact but grants no capability.
        previous = registry.results.copy()
        registry.results.update(new)
        try:
            for ref in members:
                if tx.verify_result(ref) != new[ref].receipt:
                    raise StorageError("independent_result_unverified")
            registry.remember_archive(result_id, archive)
        except Exception:
            registry.results = previous
            raise
        return members
