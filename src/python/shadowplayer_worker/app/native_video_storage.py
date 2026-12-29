"""Session-scoped capabilities for local video storage review."""

# OpenAI-Codex_SourceCode01
# OpenAI-Codex_SourceCode02_StorageRelink58

import re
import secrets
import threading
from time import monotonic

from shadowplayer_worker.workspace.video_registry import (
    VideoRegistry, VideoUseLeases, _digest, _identity, _ref, _split, _review_proof, bind_independent_result, inspect_source,
)
from shadowplayer_worker.workspace.video_storage_io import StorageError, VideoStorageService
from shadowplayer_worker.workspace.studio_repository import _key
from pathlib import Path
from contextlib import ExitStack, contextmanager
from dataclasses import replace


def _reply(status, *, stage="", token="", info=None, error=""):
    return {"status": status, "stage": stage, "token": token, "info": info or {}, "error": error}


def _error(exc):
    code = exc.code if isinstance(exc, StorageError) else "verification_failed"
    if type(code) is not str or re.fullmatch(r"[a-z_]{1,48}", code) is None:
        code = "verification_failed"
    info = {"recovery_path": exc.recovery_name} if isinstance(exc, StorageError) and exc.recovery_name else {}
    return _reply("error", error=code, info=info)


class NativeVideoStorage:
    """Host-only storage boundary. Bind only after explicit successful UI actions.

    The host must call close on page exit or shutdown. confirm-review represents
    a separate affirmative user action; cancel-review is the default.
    """

    def __init__(self, *, clock=monotonic, use_leases=None):
        if use_leases is not None and type(use_leases) is not VideoUseLeases:
            raise TypeError("invalid_use_leases")
        self._use_leases = use_leases
        self._clock = clock
        self._registries = {}
        self._pending = {}
        self._generation = 0
        self._lock = threading.RLock()

    def _registry(self, repository):
        repository._check_root()
        key = tuple(sorted((_key(Path(p)) for p in (repository._root, *repository._other_roots))))
        if key not in self._registries:
            self._registries[key] = VideoRegistry(repository)
        for registered in self._registries[key].repositories:
            registered._check_root()
        return self._registries[key], key

    @staticmethod
    def _clip(repository, game, clip):
        _ref(game, clip)
        revision, value = repository.read(game, "video")
        if value is None:
            raise StorageError("unknown_reference")
        from shadowplayer_worker.app.native_video import _state
        _state(value)
        matches = [c for c in value["clips"] if c["id"] == clip]
        if len(matches) != 1:
            raise StorageError("unknown_reference")
        return revision, matches[0]

    @contextmanager
    def relink_guard(self, repository, game_id, clip_id, path, sha256):
        """Bind only the newly selected source after the host's successful write.

        An unbound persisted path is never opened. Hold each distinct verified
        source through the write and publish no capability on failure.
        """
        with self._lock:
            self._invalidate()
            registry, _ = self._registry(repository)
            ref = _ref(game_id, clip_id)
            revision, clip = self._clip(repository, game_id, clip_id)
            old = registry.sources.pop(ref, None)
            registry.attested.pop(ref, None)
            registry.results.pop(ref, None)
            if old is not None and (old.path != clip["path"] or old.digest != clip["sha256"]):
                raise StorageError("registry_changed")
            if (type(path) is not str or str(Path(path)) != path
                    or type(sha256) is not str or sha256 != clip["sha256"]):
                raise StorageError("invalid_binding")
            if self._use_leases is None:
                raise StorageError("usage_unverified")
            selected = inspect_source(path, sha256)
            with ExitStack() as leases:
                if old is not None:
                    leases.enter_context(self._use_leases.hold(old))
                if old is None or _identity(old) != _identity(selected):
                    leases.enter_context(self._use_leases.hold(selected))
                self._registry(repository)
                if self._clip(repository, game_id, clip_id) != (revision, clip):
                    raise StorageError("registry_changed")
                if inspect_source(path, sha256) != selected:
                    raise StorageError("registry_changed")
                # An unfinished storage transaction must be resolved before relinking.
                with registry.transaction() as tx:
                    if any(intent.reference_id == ref for intent, _ in tx.pending_intents()):
                        raise StorageError("recovery_required")
                yield
                self._registry(repository)
                _, updated = self._clip(repository, game_id, clip_id)
                if (updated["path"] != path or updated["sha256"] != sha256
                        or inspect_source(path, sha256) != selected):
                    raise StorageError("registry_changed")
                registry.sources[ref] = selected

    @contextmanager
    def use(self, repository, game_id, clip_id):
        """Host-only lease around the entire decoder or preview lifetime."""
        with self._lock:
            if self._use_leases is None:
                raise StorageError("usage_unverified")
            registry, _ = self._registry(repository)
            ref = _ref(game_id, clip_id)
            _, clip = self._clip(repository, game_id, clip_id)
            source = registry.sources.get(ref)
            if source is None or source.path != clip["path"] or source.digest != clip["sha256"]:
                raise StorageError("source_not_bound")
            lease = self._use_leases.hold(source)
            lease.__enter__()
        try:
            yield
        finally:
            lease.__exit__(None, None, None)

    def bind_source(self, repository, game_id, clip_id, path, sha256):
        """Bind only the exact path just accepted by add-clip or relink."""
        with self._lock:
            try:
                registry, _ = self._registry(repository)
                ref = _ref(game_id, clip_id)
                revision, clip = self._clip(repository, game_id, clip_id)
                if (type(path) is not str or clip["path"] != path or clip["sha256"] != sha256
                        or str(Path(path)) != path):
                    raise StorageError("invalid_binding")
                if ref in registry.sources:
                    raise StorageError("already_bound")
                if self._use_leases is None:
                    raise StorageError("usage_unverified")
                source = inspect_source(path, sha256)
                with self._use_leases.hold(source):
                    self._registry(repository)
                    if self._clip(repository, game_id, clip_id) != (revision, clip):
                        raise StorageError("registry_changed")
                    self._invalidate()
                    registry.sources[ref] = source
                    registry.attested.pop(ref, None)
                    registry.results.pop(ref, None)
                return _reply("ok", info={"bytes": source.size})
            except (StorageError, OSError, ValueError, TypeError, KeyError) as exc:
                return _error(exc)

    def attest_review(self, repository, game_id, clip_id, proposal_id, sequence):
        """Call only after a successful explicit local review, never for an import.

        The host must obtain the changed proposal and sequence from that action's
        before/after snapshots. Reconfirm imported reviews individually if needed.
        """
        with self._lock:
            try:
                registry, _ = self._registry(repository)
                ref = _ref(game_id, clip_id)
                source = registry.sources.get(ref)
                _, state = repository.read(game_id, "video")
                _, clip = self._clip(repository, game_id, clip_id)
                if source is None or clip["path"] != source.path or clip["sha256"] != source.digest:
                    raise StorageError("source_not_bound")
                if source is None or state is None or type(proposal_id) is not str or type(sequence) is not int:
                    raise StorageError("unverified_review")
                proof, _, _, _ = _review_proof(state, clip_id, source.digest, proposal_id, sequence)
                self._invalidate()
                registry.attested.setdefault(ref, set()).add(proof)
                registry.results.pop(ref, None)
                return _reply("ok")
            except (StorageError, OSError, ValueError, TypeError, KeyError) as exc:
                return _error(exc)

    def bind_result(self, repository, game_id, path):
        """Bind only after the host's explicit successful independent export."""
        with self._lock:
            try:
                registry, _ = self._registry(repository)
                if type(game_id) is not str or re.fullmatch(r"[0-9a-f]{32}", game_id) is None:
                    raise StorageError("invalid_reference")
                refs = bind_independent_result(registry, repository, game_id, path)
                self._invalidate()
                return _reply("ok", info={"bound": len(refs)})
            except (StorageError, OSError, ValueError, TypeError, KeyError) as exc:
                return _error(exc)

    def _invalidate(self):
        self._generation += 1
        for item in self._pending.values():
            self._discard(item)
        self._pending.clear()

    def expire(self):
        """Release expired review tickets without performing an operation."""
        with self._lock:
            now = self._clock()
            for token, item in list(self._pending.items()):
                if item[5] <= now or item[7] != self._generation:
                    self._discard(self._pending.pop(token))

    def revoke(self):
        """Invalidate page/session authority; active leases last until their use ends."""
        with self._lock:
            self._invalidate()
            for registry in self._registries.values():
                registry.close()

    def _ticket(self, key, game, clip, kind, stage, payload):
        self.expire()
        now = self._clock()
        if len(self._pending) >= 64:
            raise StorageError("too_many_requests")
        token = secrets.token_urlsafe(32)
        self._pending[token] = (key, game, clip, kind, stage, now + 120, payload, self._generation)
        return token

    @staticmethod
    def _discard(item):
        kind, payload = item[3], item[6]
        if kind == "delete":
            service, inner = payload
            try:
                service.confirm(inner, False)
            except StorageError:
                pass

    def _challenge(self, key, game, clip, service, challenge):
        token = self._ticket(key, game, clip, "delete", challenge.stage, (service, challenge.token))
        return _reply("confirm", stage=challenge.stage, token=token,
                      info={"path": challenge.target_path, "bytes": challenge.plan.reclaim_upper_bound,
                            "references": len(challenge.plan.affected_references)})

    def handle(self, action, *, repository, game_id, clip_id, token=""):
        """Return a fixed response schema. No path argument authorizes deletion."""
        with self._lock:
            try:
                self.expire()
                registry, key = self._registry(repository)
                ref = _ref(game_id, clip_id)
                revision, clip = self._clip(repository, game_id, clip_id)
                if action == "info":
                    if token:
                        raise StorageError("invalid_token")
                    source = registry.sources.get(ref)
                    with registry.transaction() as tx:
                        pending = [(i, s) for i, s in tx.pending_intents() if i.reference_id == ref]
                    recoveries = [{"id": i.intent_id, "state": s} for i, s in pending
                                  if i.intent_id in registry.owned_intents and s in ("prepared", "staged")]
                    shared = None
                    if source is not None and source.path == clip["path"] and source.digest == clip["sha256"]:
                        try:
                            from shadowplayer_worker.workspace.video_storage import _identity
                            with registry.transaction() as tx:
                                entries = tx.snapshot().entries
                            shared = sum(_identity(e.reference.source) == _identity(source) for e in entries)
                        except (StorageError, OSError, ValueError):
                            pass
                    return _reply("ok", info={"path": clip["path"], "bytes": source.size if source else None,
                                               "shared_references": shared,
                                               "bound": source is not None,
                                               "result_ready": ref in registry.results and
                                               registry.results[ref].source_revision == revision,
                                               "persistent_cache": False, "recoveries": recoveries,
                                               "manual_recovery_required": len(recoveries) != len(pending)})
                if action == "cancel-review":
                    item = self._pending.get(token)
                    if item is None or item[:3] != (key, game_id, clip_id) or item[7] != self._generation:
                        raise StorageError("invalid_token")
                    self._discard(self._pending.pop(token))
                    return _reply("cancelled")
                if action == "confirm-review":
                    item = self._pending.pop(token, None)
                    if item is None:
                        raise StorageError("invalid_token")
                    if item[:3] != (key, game_id, clip_id) or item[5] <= self._clock() or item[7] != self._generation:
                        self._discard(item)
                        raise StorageError("invalid_token")
                    kind, stage, payload = item[3], item[4], item[6]
                    if kind == "delete":
                        service, inner = payload
                        source = registry.sources.get(ref)
                        if self._use_leases is None or source is None:
                            self._discard(item)
                            raise StorageError("usage_unverified")
                        try:
                            with self._use_leases.hold(source):
                                next_step = service.confirm(inner, True)
                        except StorageError:
                            self._discard(item)
                            raise
                        if next_step is not None:
                            return self._challenge(key, game_id, clip_id, service, next_step)
                        self._invalidate()
                        registry.sources.pop(ref, None)
                        registry.attested.pop(ref, None)
                        registry.results.pop(ref, None)
                        return _reply("ok", info={"operation": "delete_source"})
                    if kind == "recovery":
                        intent_id, parent = payload
                        if intent_id not in registry.owned_intents:
                            raise StorageError("untrusted_journal")
                        if self._use_leases is None:
                            raise StorageError("usage_unverified")
                        with registry.transaction() as tx:
                            record = tx.get_intent(intent_id)
                        if record is None or record[1] not in ("prepared", "staged"):
                            raise StorageError("untrusted_journal")
                        intent, state = record
                        file = (replace(intent.target, path=intent.staging_path)
                                if state == "staged" else intent.target)
                        with self._use_leases.hold(file):
                            VideoStorageService(registry, staging=parent).restore_pending(intent_id, confirmed=True)
                        return _reply("ok", info={"operation": "restore"})
                    expected, fingerprint = payload
                    if revision != expected or _digest(clip) != fingerprint:
                        raise StorageError("registry_changed")
                    if kind == "unlink":
                        with registry.transaction() as tx:
                            tx.unlink(game_id, clip_id, expected)
                        self._invalidate()
                        registry.sources.pop(ref, None)
                        registry.attested.pop(ref, None)
                        registry.results.pop(ref, None)
                    return _reply("ok", info={"operation": "unlink_reference" if kind == "unlink"
                                               else "clear_cache", "persistent_cache": False})
                if action == "review-recovery":
                    with registry.transaction() as tx:
                        record = tx.get_intent(token)
                    if (record is None or record[1] not in ("prepared", "staged")
                            or _split(record[0].reference_id) != (game_id, clip_id)):
                        raise StorageError("untrusted_journal")
                    if self._use_leases is None:
                        raise StorageError("usage_unverified")
                    intent = record[0]
                    parent = str(Path(intent.target.path).parent)
                    ticket = self._ticket(key, game_id, clip_id, "recovery", "restore",
                                          (intent.intent_id, parent))
                    return _reply("confirm", stage="restore", token=ticket,
                                  info={"path": intent.target.path, "staging_path": intent.staging_path})
                if token:
                    raise StorageError("invalid_token")
                if action == "review-delete":
                    source = registry.sources.get(ref)
                    if source is None:
                        raise StorageError("source_not_bound")

                    if self._use_leases is None:
                        raise StorageError("usage_unverified")
                    service = VideoStorageService(registry, staging=str(Path(source.path).parent), clock=self._clock)
                    with self._use_leases.hold(source):
                        challenge = service.begin(ref, "delete_source")
                    return self._challenge(key, game_id, clip_id, service, challenge)
                if action in ("review-unlink", "review-cache"):
                    kind = "unlink" if action == "review-unlink" else "cache"
                    ticket = self._ticket(key, game_id, clip_id, kind, "confirm", (revision, _digest(clip)))
                    return _reply("confirm", stage="confirm", token=ticket,
                                  info={"path": clip["path"] if kind == "unlink" else "",
                                        "persistent_cache": False})
                raise StorageError("invalid_action")
            except (StorageError, OSError, ValueError, TypeError, KeyError, IndexError) as exc:
                return _error(exc)

    def close(self):
        with self._lock:
            self.revoke()
            self._registries.clear()
