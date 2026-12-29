"""Session-scoped capabilities for local video storage review."""

# OpenAI-Codex_SourceCode01
# OpenAI-Codex_SourceCode02_StorageRelink58
# OpenAI-Codex_VideoBatchBinding
# OpenAI-Codex_RecoveryServiceV

import json
import re
import secrets
import threading
from time import monotonic

from shadowplayer_worker.workspace.video_registry import (
    VideoRegistry, VideoUseLeases, _digest, _identity, _ref, _split, _review_proof, bind_independent_result, inspect_source,
)
from shadowplayer_worker.workspace.video_storage_io import StorageError, VideoStorageService, _stage_path
from shadowplayer_worker.workspace.studio_repository import _key
from pathlib import Path
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, replace


def _batch_json(value):
    # Compare typed JSON values, including bool/int and int/float differences.
    data = json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).encode("ascii")
    if len(data) > 8 * 1024 * 1024:
        raise ValueError("invalid_binding")
    return data



def _reply(status, *, stage="", token="", info=None, error=""):
    return {"status": status, "stage": stage, "token": token, "info": info or {}, "error": error}


def _error(exc):
    code = exc.code if isinstance(exc, StorageError) else "verification_failed"
    if type(code) is not str or re.fullmatch(r"[a-z_]{1,48}", code) is None:
        code = "verification_failed"
    # Recovery paths are disclosed only in an explicit review challenge.
    return _reply("error", error=code)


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
        self._checked_batches = {}
        self._generation = 0
        self._lock = threading.RLock()

    @property
    def use_leases(self):
        """Return the shared lease service only when storage is wired."""
        if type(self._use_leases) is not VideoUseLeases:
            raise StorageError("usage_unverified")
        return self._use_leases

    @staticmethod
    def _batch_state(repository, game):
        from shadowplayer_worker.app.native_video import _empty, _state

        revision, value = repository.read(game, "video")
        if type(revision) is not int or revision < 0 or (value is None) != (revision == 0):
            raise StorageError("registry_changed")
        state = _empty() if value is None else value
        _state(state)
        return revision, state

    @contextmanager
    def checked_batch(self, payload, *, repository, game, expected_revision, start_ms, end_ms,
                      existing, single=False):
        """Issue a session-bound proof while the selected sources remain leased.

        The host must use this wrapper for binding. A tuple constructed by a
        caller, or one from the standalone validator, cannot authorize a write.
        """
        from shadowplayer_worker.app.native_video_batch import checked_batch

        try:
            with self._lock:
                _ref(game, "0" * 32)
                if type(expected_revision) is not int or expected_revision < 0:
                    raise StorageError("invalid_binding")
                if type(existing) is not list or len(existing) > 256:
                    raise StorageError("invalid_binding")
                original = _batch_json(existing)
                registry, key = self._registry(repository)
                revision, state = self._batch_state(repository, game)
                if revision != expected_revision or _batch_json(state["clips"]) != original:
                    raise StorageError("registry_changed")
                # Unlinked clips have no path to compare. They still count
                # towards capacity and remain in the bound snapshot.
                if type(payload) is not dict or type(payload.get("clips")) is not list:
                    raise StorageError("invalid_binding")
                if len(existing) + len(payload["clips"]) > 256:
                    raise StorageError("invalid_binding")
                paths = [c for c in json.loads(original) if c.get("path")]
                leases, generation = self.use_leases, self._generation
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            raise StorageError("invalid_binding") from None

        publication = {}
        try:
            with ExitStack() as stack:
                try:
                    checked = stack.enter_context(checked_batch(
                        payload, start_ms=start_ms, end_ms=end_ms, existing=paths,
                        use_leases=leases, single=single,
                    ))
                except (OSError, ValueError, TypeError, KeyError, RecursionError):
                    raise StorageError("invalid_binding") from None
                with self._lock:
                    if generation != self._generation:
                        raise StorageError("registry_changed")
                    proof = (checked, repository, game, expected_revision, registry, key,
                             start_ms, end_ms, original, generation, threading.get_ident(), publication)
                    self._checked_batches[id(checked)] = proof
                try:
                    yield checked
                finally:
                    with self._lock:
                        if self._checked_batches.get(id(checked)) is proof:
                            del self._checked_batches[id(checked)]
        except BaseException:
            # Even a lease-release failure after publication must fail closed.
            if publication:
                with self._lock:
                    remaining = dict(registry.sources)
                    for ref, file in publication.items():
                        if remaining.get(ref) is file:
                            del remaining[ref]
                    registry.sources = remaining
                    try:
                        self._invalidate()
                    finally:
                        raise StorageError("commit_unknown") from None
            raise

    @contextmanager
    def bind_checked_batch(self, repository, game, expected_revision, rows, checked):
        """Publish bindings only after one verified repository write and readback.

        The caller performs exactly one repository.write inside the context.
        A failure after entry has an unknown commit outcome and must not retry.
        """
        with self._lock:
            proof = self._checked_batches.get(id(checked))
            if (proof is None or proof[0] is not checked or proof[1] is not repository
                    or proof[2] != game or proof[3] != expected_revision
                    or type(expected_revision) is not int or proof[9] != self._generation
                    or proof[10] != threading.get_ident()):
                raise StorageError("invalid_binding")
            del self._checked_batches[id(checked)]
            try:
                registry, key = self._registry(repository)
                if registry is not proof[4] or key != proof[5]:
                    raise StorageError("registry_changed")
                revision, state = self._batch_state(repository, game)
                if revision != expected_revision or _batch_json(state["clips"]) != proof[8]:
                    raise StorageError("registry_changed")
                if type(rows) not in (list, tuple) or not 1 <= len(rows) <= 16 or len(rows) != len(checked):
                    raise StorageError("invalid_binding")
                bindings = {}
                clean_rows = []
                for row, file in zip(rows, checked):
                    if (type(row) is not dict or set(row) != {"id", "sha256", "path", "start", "end", "masks", "area"}
                            or type(row["start"]) is not int or type(row["end"]) is not int
                            or (row["start"], row["end"]) != (proof[6], proof[7])
                            or row["path"] != file.path or row["sha256"] != file.digest
                            or type(row["masks"]) is not list or row["masks"] or row["area"] is not None):
                        raise StorageError("invalid_binding")
                    ref = _ref(game, row["id"])
                    if ref in bindings or ref in registry.sources or ref in registry.attested or ref in registry.results:
                        raise StorageError("already_bound")
                    for bound in registry.sources.values():
                        if (bound.path == file.path or _identity(bound) == _identity(file)) and bound != file:
                            raise StorageError("registry_changed")
                    bindings[ref] = file
                    clean_rows.append(dict(row, masks=[]))
                with registry.transaction() as tx:
                    if any(intent.reference_id in bindings for intent, _ in tx.pending_intents()):
                        raise StorageError("recovery_required")
                expected = json.loads(_batch_json(state))
                expected["clips"].extend(clean_rows)
                from shadowplayer_worker.app.native_video import _state
                _state(expected)
                expected_bytes = _batch_json(expected)
                published = dict(registry.sources)
                published.update(bindings)
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                raise StorageError("invalid_binding") from None

            try:
                yield
                revision, value = self._batch_state(repository, game)
                if revision != expected_revision + 1 or _batch_json(value) != expected_bytes:
                    raise StorageError("registry_changed")
                self._invalidate()
                proof[11].update(bindings)
                registry.sources = published
            except BaseException:
                # A write may already have reached disk. Never publish a
                # partial binding or retry the operation automatically.
                try:
                    self._invalidate()
                finally:
                    raise StorageError("commit_unknown") from None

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

    @contextmanager
    def review_guard(self, repository, game_id, clip_id, revision, state, proposal_id, sequence, *, rejected=False):
        """Verify local evidence before a review write and hold the source through it."""
        with self._lock:
            registry, _ = self._registry(repository)
            ref = _ref(game_id, clip_id)
            current_revision, clip = self._clip(repository, game_id, clip_id)
            source = registry.sources.get(ref)
            if (current_revision != revision or source is None or self._use_leases is None
                    or source.path != clip["path"] or source.digest != clip["sha256"]):
                raise StorageError("source_not_bound")
            if rejected:
                from shadowplayer_worker.app.native_video import _model
                book, features, _ = _model(state)
                proposal = book.get_proposal(proposal_id)
                history = book.review_history(proposal_id)
                if (proposal is None or not history or history[-1].sequence != sequence
                        or history[-1].reviewer_id != "local_user" or history[-1].decision != "reject"
                        or not any(f.evidence_id == proposal.evidence_id and f.clip_id == clip_id
                                   and f.clip_sha256 == source.digest for f in features)):
                    raise StorageError("unverified_review")
            else:
                _review_proof(state, clip_id, source.digest, proposal_id, sequence)
            with self._use_leases.hold(source):
                if self._clip(repository, game_id, clip_id) != (revision, clip):
                    raise StorageError("registry_changed")
                yield

    def _recovery_record(self, registry, ref, clip, intent_id=None, *, verify=False):
        # Only this session's unambiguous, owned source-removal intent is eligible.
        with registry.transaction() as tx:
            pending = [(i, state) for i, state in tx.pending_intents() if i.reference_id == ref]
            if not pending:
                if intent_id is not None:
                    raise StorageError("untrusted_journal")
                return None
            if len(pending) != 1:
                raise StorageError("manual_recovery_required")
            intent, state = pending[0]
            source = registry.sources.get(ref)
            if (intent.intent_id not in registry.owned_intents or state not in ("prepared", "staged")
                    or intent_id is not None and intent.intent_id != intent_id
                    or tx.get_intent(intent.intent_id) != (intent, state)
                    or intent.action != "delete_source" or source is None or intent.target != source
                    or source.path != clip["path"] or source.digest != clip["sha256"]
                    or intent.staging_path != _stage_path(source, intent.intent_id)):
                raise StorageError("manual_recovery_required")
        if verify:
            if self._use_leases is None:
                raise StorageError("usage_unverified")
            # Ambiguous prepared/staged locations are never adopted automatically.
            absent = intent.staging_path if state == "prepared" else source.path
            try:
                Path(absent).lstat()
            except FileNotFoundError:
                pass
            else:
                raise StorageError("manual_recovery_required")
            file = source if state == "prepared" else replace(source, path=intent.staging_path)
            with self._use_leases.hold(file):
                pass
        return intent, state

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
        self._checked_batches.clear()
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
                    try:
                        recovery = self._recovery_record(registry, ref, clip)
                        recoveries = ([{"id": recovery[0].intent_id, "state": recovery[1]}]
                                      if recovery else [])
                        manual = False
                    except (StorageError, OSError, ValueError):
                        recoveries, manual = [], True
                    shared = None
                    if (not recoveries and not manual and source is not None
                            and source.path == clip["path"] and source.digest == clip["sha256"]):
                        try:
                            # Selection only reads registry metadata. Physical checks
                            # belong to the explicitly confirmed storage operation.
                            with registry.transaction() as tx:
                                references = []
                                for game, (_, document) in tx.docs.items():
                                    for row in (document or {}).get("clips", ()):
                                        if not row["path"]:
                                            continue
                                        bound = registry.sources.get(_ref(game, row["id"]))
                                        if (bound is None or bound.path != row["path"]
                                                or bound.digest != row["sha256"]):
                                            raise StorageError("incomplete_registry")
                                        references.append(bound)
                            shared = sum(_identity(item) == _identity(source) for item in references)
                        except (StorageError, OSError, ValueError, AttributeError):
                            pass
                    return _reply("ok", info={"path": clip["path"], "bytes": source.size if source else None,
                                               "shared_references": shared,
                                               "bound": source is not None,
                                               "result_ready": ref in registry.results and
                                               registry.results[ref].source_revision == revision,
                                               "persistent_cache": False, "recoveries": recoveries,
                                               "manual_recovery_required": manual})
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
                    if kind != "recovery" and self._recovery_record(registry, ref, clip) is not None:
                        self._discard(item)
                        raise StorageError("recovery_required")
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
                        expected, fingerprint, intent_id, state, digest = payload
                        record = self._recovery_record(registry, ref, clip, intent_id, verify=True)
                        if (record is None or revision != expected or _digest(clip) != fingerprint
                                or record[1] != state or _digest(asdict(record[0])) != digest):
                            raise StorageError("registry_changed")
                        intent = record[0]
                        file = (replace(intent.target, path=intent.staging_path)
                                if state == "staged" else intent.target)
                        with self._use_leases.hold(file):
                            try:
                                VideoStorageService(registry, staging=str(Path(intent.target.path).parent)).restore_pending(
                                    intent_id, confirmed=True)
                                with registry.transaction() as tx:
                                    finished = tx.get_intent(intent_id)
                                if finished is None or finished[0] != intent or finished[1] not in ("aborted", "restored"):
                                    raise StorageError("recovery_uncertain")
                            except Exception:
                                raise StorageError("recovery_uncertain") from None
                        return _reply("ok", info={"operation": "restore"})
                    if self._recovery_record(registry, ref, clip) is not None:
                        self._discard(item)
                        raise StorageError("recovery_required")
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
                    record = self._recovery_record(registry, ref, clip, token, verify=True)
                    if record is None:
                        raise StorageError("untrusted_journal")
                    intent, state = record
                    ticket = self._ticket(key, game_id, clip_id, "recovery", "restore",
                                          (revision, _digest(clip), intent.intent_id, state, _digest(asdict(intent))))
                    return _reply("confirm", stage="restore", token=ticket,
                                  info={"path": intent.target.path, "staging_path": intent.staging_path,
                                        "intent_id": intent.intent_id, "intent_state": state})
                if token:
                    raise StorageError("invalid_token")
                if action in ("review-delete", "review-unlink", "review-cache"):
                    if self._recovery_record(registry, ref, clip) is not None:
                        raise StorageError("recovery_required")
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
