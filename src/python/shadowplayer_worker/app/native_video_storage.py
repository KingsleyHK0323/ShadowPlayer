"""Session-scoped capabilities for local video storage review."""

# OpenAI-Codex_SourceCode01
# OpenAI-Codex_SourceCode02_StorageRelink58
# OpenAI-Codex_VideoBatchBinding
# OpenAI-Codex_RecoveryServiceV
# OpenAI-Codex_InventoryRegistryY
# OpenAI-Codex_InventoryCountZ
# OpenAI-Codex_VideoGroupAF
# OpenAI-Codex_StorageInfoAI
# OpenAI-Codex_RelinkMoveAK

import json
import os
import re
import secrets
import threading
from time import monotonic, sleep

from shadowplayer_worker.workspace.video_registry import (
    VideoRegistry, VideoUseLeases, _digest, _identity, _ref, _split, _review_proof, bind_independent_result, inspect_source,
)
from shadowplayer_worker.workspace.video_storage_io import StorageError, VideoStorageService, _stage_path
from shadowplayer_worker.workspace.studio_repository import _key
from shadowplayer_worker.workspace.learning_workspace_store import WorkspaceBusy
from pathlib import Path
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, replace


# OpenAI-Codex_ParallelReadAL
@contextmanager
def _named_semaphore(name):
    """Acquire a cooperating Windows gate without waiting."""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create, wait = kernel.CreateSemaphoreW, kernel.WaitForSingleObject
    release, close = kernel.ReleaseSemaphore, kernel.CloseHandle
    create.argtypes = (ctypes.c_void_p, wintypes.LONG, wintypes.LONG, wintypes.LPCWSTR)
    create.restype = wintypes.HANDLE
    wait.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    wait.restype = wintypes.DWORD
    release.argtypes = (wintypes.HANDLE, wintypes.LONG, ctypes.c_void_p)
    release.restype = wintypes.BOOL
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    handle = create(None, 1, 1, name)
    if not handle:
        error = ctypes.get_last_error()
        raise StorageError("source_in_use" if error == 6 else "usage_unverified")
    acquired = False
    try:
        result = wait(handle, 0)
        if result == 0x102:
            raise StorageError("source_in_use")
        if result != 0:
            raise StorageError("usage_unverified")
        acquired = True
        yield
    finally:
        try:
            if acquired and not release(handle, 1, None):
                raise StorageError("usage_unverified")
        finally:
            if not close(handle):
                raise StorageError("usage_unverified")


@contextmanager
def _reader_presence(name):
    """Hold the named event while reading; a semaphore of this name excludes it."""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create, close = kernel.CreateEventW, kernel.CloseHandle
    create.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
    create.restype = wintypes.HANDLE
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    ctypes.set_last_error(0)
    handle = create(None, True, False, name)
    error = ctypes.get_last_error()
    if not handle:
        # Named kernel objects share a namespace across object types.
        raise StorageError("source_in_use" if error == 6 else "usage_unverified")
    try:
        if error not in (0, 183):
            raise StorageError("usage_unverified")
        yield
    finally:
        if not close(handle):
            raise StorageError("usage_unverified")


def _clip_inventory(tx, rows, repository, game, revision, clip):
    """Project verified transaction metadata for this game without opening media."""
    if (tx.repos[game]._root_id != repository._root_id
            or tx.docs[game][0] != revision or clip not in tx.docs[game][1]["clips"]):
        raise StorageError("registry_changed")
    counts, identities, selected, seen = {}, {}, {}, set()
    for ref, row, source in rows:
        row_game, clip_id = _split(ref)
        if (ref in seen or row["id"] != clip_id or source is None
                or source.path != row["path"] or source.digest != row["sha256"]
                or source.links != 1):
            raise StorageError("registry_changed")
        seen.add(ref)
        identity = _identity(source)
        metadata = (source.path, source.digest, source.size, source.links)
        if identity in identities and identities[identity] != metadata:
            raise StorageError("registry_changed")
        identities[identity] = metadata
        counts[identity] = counts.get(identity, 0) + 1
        if row_game == game:
            if tx.repos[row_game]._root_id != repository._root_id or clip_id in selected:
                raise StorageError("registry_changed")
            selected[clip_id] = (source, identity)
    if len(selected) > 256:
        raise StorageError("registry_changed")
    return {clip_id: {"path": source.path, "sha256": source.digest, "bytes": source.size,
                      "shared_references": counts[identity]}
            for clip_id, (source, identity) in selected.items()}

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
        # Denial-only records never contain paths or grant source access.
        self._relink_blocks = {}
        self._relink_exhausted = False
        self._pending = {}
        self._checked_batches = {}
        self._active_uses = 0
        self._inventory_context = None
        self._generation = 0
        self._lock = threading.RLock()

    @property
    def use_leases(self):
        """Return the shared lease service only when storage is wired."""
        if type(self._use_leases) is not VideoUseLeases:
            raise StorageError("usage_unverified")
        return self._use_leases

    def _inventory_scope(self, repository, key, game):
        # A previous page, game or primary root must never revive inventory.
        context = (key, getattr(repository, "_root_id", None), game)
        if self._inventory_context != context:
            if any(registry.inventory for registry in self._registries.values()):
                for registry in self._registries.values():
                    registry.inventory.clear()
                self._invalidate()
            self._inventory_context = context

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
        # Count the entire lease lifetime, including acquisition and release.
        with self._lock:
            self._active_uses += 1
        try:
            with self._checked_batch(payload, repository=repository, game=game,
                                     expected_revision=expected_revision, start_ms=start_ms,
                                     end_ms=end_ms, existing=existing, single=single) as checked:
                yield checked
        finally:
            with self._lock:
                self._active_uses -= 1

    @contextmanager
    def _checked_batch(self, payload, *, repository, game, expected_revision, start_ms, end_ms,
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
                self._inventory_scope(repository, key, game)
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
                    if self._relink_exhausted or (repository._root_id, ref) in self._relink_blocks:
                        raise StorageError("relink_blocked")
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
            registry, key = self._registry(repository)
            self._inventory_scope(repository, key, game_id)
            ref = _ref(game_id, clip_id)
            revision, clip = self._clip(repository, game_id, clip_id)
            block_key = (repository._root_id, ref)
            if self._relink_exhausted or block_key in self._relink_blocks:
                raise StorageError("relink_blocked")
            old = registry.sources.pop(ref, None)
            registry.attested.pop(ref, None)
            registry.results.pop(ref, None)
            if old is not None:
                # Keep only a denial until successful relink or full revocation.
                if len(self._relink_blocks) >= 4096:
                    self._relink_exhausted = True
                    raise StorageError("relink_blocked")
                self._relink_blocks[block_key] = (revision, _identity(old), old.digest)
            if old is not None and (old.path != clip["path"] or old.digest != clip["sha256"]):
                raise StorageError("registry_changed")
            if (type(path) is not str or str(Path(path)) != path
                    or type(sha256) is not str or sha256 != clip["sha256"]):
                raise StorageError("invalid_binding")
            if self._use_leases is None:
                raise StorageError("usage_unverified")
            with self._operation_lease(repository, game_id):
                selected = inspect_source(path, sha256)
                same_file = old is not None and _identity(old) == _identity(selected)
                # A moved file is verified through the explicitly selected path only.
                if same_file and replace(old, path=selected.path) != selected:
                    raise StorageError("registry_changed")
                expected_clip = dict(clip, path=path)
                if "area" in expected_clip:
                    expected_clip["area"] = None
                with ExitStack() as leases:
                    if old is not None and not same_file:
                        leases.enter_context(self._hold_source(old))
                    leases.enter_context(self._hold_source(selected))
                    current, _ = self._registry(repository)
                    if current is not registry or self._clip(repository, game_id, clip_id) != (revision, clip):
                        raise StorageError("registry_changed")
                    if inspect_source(path, sha256) != selected:
                        raise StorageError("registry_changed")
                    with registry.transaction() as tx:
                        if any(intent.reference_id == ref for intent, _ in tx.pending_intents()):
                            raise StorageError("recovery_required")
                    yield
                    current, _ = self._registry(repository)
                    updated_revision, updated = self._clip(repository, game_id, clip_id)
                    if (current is not registry or updated_revision not in (revision, revision + 1)
                            or updated != expected_clip or inspect_source(path, sha256) != selected):
                        raise StorageError("registry_changed")
            # Publish only after both logical and physical leases release successfully.
            registry.sources[ref] = selected
            self._relink_blocks.pop(block_key, None)

    @contextmanager
    def _operation_lease(self, repository, game, *, shared=False):
        """Coordinate readers and mutations for a registered root and game.

        The game directory is distinct from the namespace locked by _guard.
        These locks coordinate cooperating processes and grant no media access.
        """
        from shadowplayer_worker.workspace.studio_repository import _directory_id, _game_id

        def scope():
            repository._check_root()
            namespace = repository._namespace_id()
            if namespace is None:
                raise StorageError("registry_changed")
            directory = repository._namespace / _game_id(game)
            return repository._root_id, namespace, directory, _directory_id(directory)

        identity = scope()

        def recheck():
            if scope() != identity:
                raise StorageError("registry_changed")

        if os.name == "nt":
            from hashlib import sha256

            key = sha256(_batch_json([*identity[0], game])).hexdigest()
            name = "Global\\ShadowPlayer.VideoOperation.v1." + key
            # Events permit multiple readers. A semaphore of the same name
            # excludes events, and is itself acquired without waiting.
            lease = _reader_presence(name) if shared else _named_semaphore(name)
            with lease:
                recheck()
                yield
                recheck()
        elif __import__("sys").platform.startswith("linux"):
            import fcntl
            import errno

            fd = os.open(identity[2], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            acquired = False
            try:
                info = os.fstat(fd)
                if (info.st_dev, info.st_ino) != identity[3]:
                    raise StorageError("registry_changed")
                try:
                    mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
                    fcntl.flock(fd, mode | fcntl.LOCK_NB)
                except OSError as error:
                    code = "source_in_use" if error.errno in (errno.EACCES, errno.EAGAIN) else "usage_unverified"
                    raise StorageError(code) from None
                acquired = True
                recheck()
                yield
                recheck()
            finally:
                try:
                    if acquired:
                        fcntl.flock(fd, fcntl.LOCK_UN)
                finally:
                    os.close(fd)
        else:
            raise StorageError("usage_unverified")

    @contextmanager
    def _hold_source(self, file):
        """Hold the existing physical lease across Windows login sessions too."""
        if self._use_leases is None:
            raise StorageError("usage_unverified")
        with ExitStack() as leases:
            if os.name == "nt":
                leases.enter_context(_named_semaphore(
                    "Global\\ShadowPlayer.VideoFile.v1." + _digest(_identity(file))))
            leases.enter_context(self._use_leases.hold(file))
            yield

    # OpenAI-Codex_LeaseGameAM
    def _clip_for_use(self, repository, game, clip, deadline):
        """Retry only a busy lock while reading this reader's clip snapshot."""
        for attempt in range(31):
            if attempt and monotonic() >= deadline:
                break
            try:
                return self._clip(repository, game, clip)
            except WorkspaceBusy:
                remaining = deadline - monotonic()
                if remaining <= 0 or attempt == 30:
                    break
                sleep(min(0.025, remaining))
        raise StorageError("registry_busy") from None
    @contextmanager
    def use(self, repository, game_id, clip_id):
        """Host-only lease around the entire decoder or preview lifetime."""
        with ExitStack() as leases:
            with self._lock:
                if self._use_leases is None:
                    raise StorageError("usage_unverified")
                registry, key = self._registry(repository)
                self._inventory_scope(repository, key, game_id)
                ref = _ref(game_id, clip_id)
                deadline = monotonic() + 0.75
                revision, clip = self._clip_for_use(repository, game_id, clip_id, deadline)
                source = registry.sources.get(ref)
                if source is None or source.path != clip["path"] or source.digest != clip["sha256"]:
                    raise StorageError("source_not_bound")
                leases.enter_context(self._operation_lease(repository, game_id, shared=True))
                if self._clip_for_use(repository, game_id, clip_id, deadline) != (revision, clip):
                    raise StorageError("registry_changed")
                leases.enter_context(self._hold_source(source))
                self._active_uses += 1
            try:
                yield
            finally:
                try:
                    leases.close()
                finally:
                    with self._lock:
                        self._active_uses -= 1

    def clear_reference_checks(self) -> None:
        """Discard inventory evidence without revoking genuine sources or leases."""
        with self._lock:
            if any(registry.inventory for registry in self._registries.values()):
                self._invalidate()
                for registry in self._registries.values():
                    registry.inventory.clear()

    def check_reference(self, repository, game_id, clip_id, path, *, expected_revision):
        """Verify one explicitly selected pending registered path for inventory only.

        The database supplies the digest. This never binds a source or grants
        preview, review or removal rights.
        """
        with self._lock:
            try:
                self.expire()
                if (self._use_leases is None or self._active_uses or self._checked_batches or self._pending):
                    raise StorageError("source_in_use")
                if (type(expected_revision) is not int or expected_revision < 0
                        or type(path) is not str or not path or len(path.encode("utf-8")) > 4096
                        or not os.path.isabs(path) or str(Path(path)) != path
                        or path.startswith(("//", "\\\\")) or any(c in path for c in "*?[]")
                        or any(ord(c) < 32 or ord(c) == 127 for c in path)):
                    raise StorageError("invalid_binding")
                registry, key = self._registry(repository)
                self._inventory_scope(repository, key, game_id)
                ref = _ref(game_id, clip_id)
                generation = self._generation
                with registry.transaction() as tx:
                    if (game_id not in tx.repos or tx.repos[game_id]._root_id != repository._root_id
                            or tx.docs[game_id][0] != expected_revision or tx.pending_intents()):
                        raise StorageError("registry_changed")
                    rows = tx.reference_rows()
                    target = next((row for key, row, _ in rows if key == ref), None)
                    bound = registry.sources.get(ref)
                    if (target is None or bound is None or bound.path != target["path"]
                            or bound.digest != target["sha256"]):
                        raise StorageError("source_not_bound")
                    matches = [(key, row, source) for key, row, source in rows if row["path"] == path]
                    if not matches or not any(source is None for _, _, source in matches):
                        raise StorageError("invalid_binding")
                    digest = matches[0][1]["sha256"]
                    if (type(digest) is not str or re.fullmatch(r"[0-9a-f]{64}", digest) is None
                            or any(row["sha256"] != digest for _, row, _ in matches)):
                        raise StorageError("registry_changed")
                    # A stale receipt must not survive a failed recheck.
                    removed = False
                    for key, _, _ in matches:
                        removed = registry.inventory.pop(key, None) is not None or removed
                    if removed:
                        self._invalidate()
                        generation = self._generation
                        rows = tx.reference_rows()
                    selected = inspect_source(path, digest)
                    if any(source is not None and source != selected for _, _, source in matches):
                        raise StorageError("registry_changed")
                    with self._hold_source(selected):
                        self._registry(repository)
                        if self._generation != generation or self._active_uses or self._pending:
                            raise StorageError("registry_changed")
                        if tx.reference_rows() != rows:
                            raise StorageError("registry_changed")
                    # Publish only after the selected lease was released successfully.
                    if self._generation != generation:
                        raise StorageError("registry_changed")
                    updates = {key: (tx.docs[_split(key)[0]][0], _digest(row), selected)
                               for key, row, _ in matches if key not in registry.sources}
                    registry.inventory.update(updates)
            except StorageError:
                raise
            except (OSError, ValueError, TypeError, KeyError, UnicodeError, RecursionError):
                raise StorageError("verification_failed") from None

    def bind_source(self, repository, game_id, clip_id, path, sha256):
        """Bind only the exact path just accepted by add-clip or relink."""
        with self._lock:
            try:
                registry, key = self._registry(repository)
                self._inventory_scope(repository, key, game_id)
                ref = _ref(game_id, clip_id)
                if self._relink_exhausted or (repository._root_id, ref) in self._relink_blocks:
                    raise StorageError("relink_blocked")
                revision, clip = self._clip(repository, game_id, clip_id)
                if (type(path) is not str or clip["path"] != path or clip["sha256"] != sha256
                        or str(Path(path)) != path):
                    raise StorageError("invalid_binding")
                if ref in registry.sources:
                    raise StorageError("already_bound")
                if self._use_leases is None:
                    raise StorageError("usage_unverified")
                with self._operation_lease(repository, game_id):
                    source = inspect_source(path, sha256)
                    with self._hold_source(source):
                        current, _ = self._registry(repository)
                        if current is not registry or self._clip(repository, game_id, clip_id) != (revision, clip):
                            raise StorageError("registry_changed")
                # No capability is published if either lease failed to close.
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
            registry, key = self._registry(repository)
            self._inventory_scope(repository, key, game_id)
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
            with self._operation_lease(repository, game_id), self._hold_source(source):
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
            with self._hold_source(file):
                pass
        return intent, state

    def attest_review(self, repository, game_id, clip_id, proposal_id, sequence):
        """Call only after a successful explicit local review, never for an import.

        The host must obtain the changed proposal and sequence from that action's
        before/after snapshots. Reconfirm imported reviews individually if needed.
        """
        with self._lock:
            try:
                registry, key = self._registry(repository)
                self._inventory_scope(repository, key, game_id)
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
                registry, key = self._registry(repository)
                self._inventory_scope(repository, key, game_id)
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
            self._inventory_context = None
            self._relink_blocks.clear()
            self._relink_exhausted = False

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
                self._inventory_scope(repository, key, game_id)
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
                    shared, pending, suggestion = None, -1, ""
                    inventory = None
                    if not recoveries and not manual:
                        try:
                            # Metadata only. Inventory is never a source capability.
                            with registry.transaction() as tx:
                                if tx.pending_intents():
                                    raise StorageError("recovery_required")
                                rows = tx.reference_rows()
                                missing = {row["path"] for _, row, evidence in rows if evidence is None}
                                if len(missing) > 2147483647:
                                    raise StorageError("incomplete_registry")
                                pending = len(missing)
                                for path in sorted(missing):
                                    name = Path(path).name
                                    if (name and name not in (".", "..") and len(name) <= 255
                                            and name.isprintable() and not any(c in name for c in "/\\\\:")):
                                        suggestion = name
                                        break
                                # Inventory can establish a reference count without
                                # granting a source capability for the selected clip.
                                if pending == 0:
                                    try:
                                        inventory = _clip_inventory(tx, rows, repository, game_id, revision, clip)
                                    except (StorageError, ValueError, TypeError, KeyError, AttributeError):
                                        # An incomplete projection must not alter the existing info response.
                                        inventory = None
                                verified = next((item for row_ref, row, item in rows if row_ref == ref
                                                 and row["path"] == clip["path"]
                                                 and row["sha256"] == clip["sha256"]), None)
                                if (pending == 0 and verified is not None
                                        and verified.path == clip["path"] and verified.digest == clip["sha256"]):
                                    shared = sum(_identity(item) == _identity(verified) for _, _, item in rows)
                        except (StorageError, OSError, ValueError, TypeError, AttributeError):
                            shared, pending, suggestion = None, -1, ""
                            inventory = None
                    return _reply("ok", info={"path": clip["path"], "bytes": source.size if source else None,
                                               "shared_references": shared, "reference_pending": pending,
                                               "reference_suggestion": suggestion,
                                               "bound": source is not None,
                                               "result_ready": ref in registry.results and
                                               registry.results[ref].source_revision == revision,
                                               "persistent_cache": False, "recoveries": recoveries,
                                               "manual_recovery_required": manual,
                                               **({"clip_inventory": inventory} if inventory is not None else {})})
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
                            with self._hold_source(source):
                                next_step = service.confirm(inner, True)
                        except Exception:
                            # A final-stage failure may have crossed the durable commit.
                            # Never reuse a group receipt or another pending confirmation.
                            if stage == "delete_source":
                                registry.retire_result(ref)
                                self._invalidate()
                            self._discard(item)
                            raise
                        if next_step is not None:
                            return self._challenge(key, game_id, clip_id, service, next_step)
                        # The service returns only after the finalized journal readback.
                        # Other members require a new explicit export and verification.
                        registry.retire_result(ref)
                        self._invalidate()
                        registry.sources.pop(ref, None)
                        registry.attested.pop(ref, None)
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
                        with self._hold_source(file):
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
                        try:
                            with registry.transaction() as tx:
                                tx.unlink(game_id, clip_id, expected)
                        finally:
                            # OpenAI-Codex_UnlinkGroupAQ: A changed document invalidates
                            # the whole result group, even if publication is uncertain.
                            groups = tuple(key for key, result in registry.results.items()
                                           if key == ref or ref in result.members)
                            for key in groups:
                                registry.retire_result(key)
                            self._invalidate()
                            registry.sources.pop(ref, None)
                            registry.attested.pop(ref, None)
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
                    with self._hold_source(source):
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
