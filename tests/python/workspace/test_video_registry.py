"""Hosted synthetic checks for the video registry and durable removal journal."""

# OpenAI-Codex_ReceiptGuardAI
# OpenAI-Codex_SourceCode01
# OpenAI-Codex_VideoResultBounded58
# OpenAI-Codex_SourceCode03
# OpenAI-Codex_WindowProofX
# OpenAI-Codex_InventoryRegistryY
# OpenAI-Codex_PeerVideoAA
# OpenAI-Codex_VideoGroupAF
# OpenAI-Codex_PeerProofAJ

from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import native_video
from shadowplayer_worker.app.native_video_moments import annotation_window
from shadowplayer_worker.app.native_video_storage import NativeVideoStorage
from shadowplayer_worker.learning.video_learning import FeatureEvidence, Frame
from shadowplayer_worker.workspace.learning_workspace import WorkspaceConflict
from shadowplayer_worker.workspace.studio_repository import StudioRepository
from shadowplayer_worker.workspace.video_evidence import (
    AuthorizedScope, Evidence, EvidenceBook, InputLink, Proposal,
)
from shadowplayer_worker.workspace.video_registry import VideoUseLeases, _prediction
from shadowplayer_worker.workspace.video_storage_io import StorageError

_HOSTED = (os.environ.get("GITHUB_ACTIONS") == "true"
           and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
           and os.environ.get("RUNNER_OS") in ("Windows", "Linux"))


def _state(clip_id, digest, path, *, windowed=False):
    state = native_video._empty()
    scope = AuthorizedScope("scope", clip_id, "authorization", 0, 1000, (0, 0, 20, 20))
    book = EvidenceBook()
    book.add_scope(scope)
    for index, at in enumerate((100, 200)):
        evidence_id = "e" + str(index)
        start, end = annotation_window(at, 0, 1000) if windowed else (at, at + 1)
        book.add_evidence(Evidence(evidence_id, scope.id, start, end))
        proposal = Proposal("p" + str(index), evidence_id, "manual", InputLink("jump", None, at))
        book.add_proposal(proposal)
        book.review(proposal.id, "local_user", "confirm", at)
        feature = FeatureEvidence(evidence_id, clip_id, digest, scope.id, (),
                                  Frame(at, (10,) * 64, 0, None, None))
        state["features"].append(native_video._feature_data(feature))
    state["book"] = native_video._json(book.to_json().encode("ascii"))
    state["clips"] = [{"id": clip_id, "sha256": digest, "path": str(path),
                       "start": 0, "end": 1000, "masks": [], "area": None}]
    return native_video._state(state)


def _multi_state(clips):
    state = native_video._empty()
    book = EvidenceBook()
    for index, (clip, digest, path) in enumerate(clips):
        scope = AuthorizedScope("scope" + str(index), clip, "authorization", 0, 1000, (0, 0, 20, 20))
        book.add_scope(scope)
        for offset, at in enumerate((100, 200)):
            suffix = str(index) + str(offset)
            evidence_id = "e" + suffix
            book.add_evidence(Evidence(evidence_id, scope.id, at, at + 1))
            proposal = Proposal("p" + suffix, evidence_id, "manual", InputLink("jump", None, at))
            book.add_proposal(proposal)
            book.review(proposal.id, "local_user", "confirm", at)
            feature = FeatureEvidence(evidence_id, clip, digest, scope.id, (),
                                      Frame(at, (10,) * 64, 0, None, None))
            state["features"].append(native_video._feature_data(feature))
        state["clips"].append({"id": clip, "sha256": digest, "path": str(path),
                               "start": 0, "end": 1000, "masks": [], "area": None})
    state["book"] = native_video._json(book.to_json().encode("ascii"))
    return native_video._state(state)


def _archive(repo, game, path):
    _, state = repo.read(game, "video")
    portable = native_video._portable(state)
    _, _, model = native_video._model(portable)
    body = {"format": "shadowplayer-video-v1", "game_id": game, "state": portable,
            "model_sha256": sha256(model.to_bytes()).hexdigest()}
    repo.write_export(str(path), native_video._canonical({"body": body, "sha256": native_video._digest(body)}))


# OpenAI-Codex_JournalReadAK: The reminder must not open media or mutate the journal.
class MappingJournalReadTests(unittest.TestCase):
    def test_guarded_read_only_journal_states_and_failures(self):
        from contextlib import contextmanager
        from copy import deepcopy
        from shadowplayer_worker.workspace import video_registry as registry
        from shadowplayer_worker.workspace.video_storage import Approval, FileEvidence, ResultReceipt
        from shadowplayer_worker.workspace.video_storage_io import RemovalIntent, _stage_path

        game, clip = "a" * 32, "b" * 32
        path = str(Path("C:/synthetic/clip.mp4")) if os.name == "nt" else "/synthetic/clip.mp4"
        platform = "windows" if os.name == "nt" else "posix"
        target = FileEvidence(path, 1, 2, 10, "c" * 64, 1, True, False, platform)
        output = FileEvidence(path + ".spvideo", 1, 3, 20, "d" * 64, 1, True, False, platform)
        plan = "e" * 64
        receipt = ResultReceipt(output, output.digest, True, True, True, "sqlite", "f" * 32,
                                1, game + "/" + clip, target.digest, "synthetic", 2)
        intent_id = "1" * 32
        intent = RemovalIntent(intent_id, "2" * 64, game + "/" + clip, "delete_source", plan,
                               (Approval(plan, "review", True), Approval(plan, "delete_source", True)),
                               target, receipt, _stage_path(target, intent_id))
        state = native_video._empty()
        state["clips"].append({"id": clip, "sha256": target.digest, "path": path,
                               "start": 0, "end": 1000, "masks": [], "area": None})

        class MemoryStore:
            def __init__(self, repo):
                self.repo = repo

            def read_document(self, domain):
                if domain != "video" or not self.repo.guarded:
                    raise ValueError()
                return self.repo.revision, self.repo.state

            def list_items(self, *, kind):
                if kind != "session" or not self.repo.guarded:
                    raise ValueError()
                return [] if self.repo.journal is None else [{"payload": self.repo.journal}]

            def close(self):
                self.repo.closes += 1

        class MemoryRepository:
            def __init__(self):
                self.state, self.revision, self.journal = state, 1, None
                self.guarded, self.closes, self.fail = False, 0, False
                self.loads = []

            @contextmanager
            def _guard(self):
                if self.fail:
                    raise OSError()
                self.guarded = True
                try:
                    yield True
                finally:
                    self.guarded = False

            def _load(self, selected):
                if not self.guarded or selected != game:
                    raise ValueError()
                self.loads.append(selected)
                return MemoryStore(self), None, None

        repo = MemoryRepository()

        def journal(sequence):
            return {"role": "video-storage-registry/1",
                    "records": [{"intent": registry._intent_data(intent), "state": sequence[-1]}],
                    "events": [{"id": intent_id, "state": status} for status in sequence]}

        with patch.object(registry, "_open_verified", side_effect=AssertionError("media opened")) as opened, \
                patch.object(registry, "inspect_source", side_effect=AssertionError("media inspected")) as inspected, \
                patch.object(Path, "open", side_effect=AssertionError("file opened")) as path_open:
            repo.state, repo.revision = None, 0
            self.assertFalse(registry._mapping_needs_manual_recovery(repo, game, 0))
            repo.journal = {"role": "video-storage-registry/1", "records": [], "events": []}
            self.assertTrue(registry._mapping_needs_manual_recovery(repo, game, 0))
            repo.state, repo.revision, repo.journal = state, 1, None
            self.assertFalse(registry._mapping_needs_manual_recovery(repo, game, 1))
            for sequence, expected in (
                (("prepared",), True), (("prepared", "staged"), True),
                (("prepared", "staged", "committed"), True),
                (("prepared", "aborted"), False), (("prepared", "restored"), False),
                (("prepared", "staged", "restored"), False),
                (("prepared", "staged", "committed", "finalized"), False),
            ):
                with self.subTest(sequence=sequence):
                    repo.journal = journal(sequence)
                    original = deepcopy(repo.journal)
                    self.assertIs(registry._mapping_needs_manual_recovery(repo, game, 1), expected)
                    self.assertEqual(repo.journal, original)
                    self.assertFalse(repo.guarded)
            valid = deepcopy(repo.journal)
            # Legacy invalid times alone do not imply an unfinished removal.
            legacy = deepcopy(state)
            legacy["clips"].append(dict(legacy["clips"][0], id="4" * 32))
            legacy["sync"] = [{"id": "3" * 32, "source": clip, "target": "4" * 32,
                               "source_ms": "invalid", "target_ms": None}]
            original = deepcopy(legacy)
            with self.assertRaises(ValueError):
                native_video._state(legacy)
            native_video._state(legacy, read_legacy_sync=True)
            repo.state, repo.journal = legacy, None
            self.assertFalse(registry._mapping_needs_manual_recovery(repo, game, 1))
            repo.journal = journal(("prepared", "staged"))
            self.assertTrue(registry._mapping_needs_manual_recovery(repo, game, 1))
            repo.journal = None
            legacy["clips"][1]["sha256"] = "invalid"
            self.assertTrue(registry._mapping_needs_manual_recovery(repo, game, 1))
            legacy["clips"][1]["sha256"] = target.digest
            self.assertEqual(legacy, original)
            legacy["sync"][0]["target"] = "9" * 32
            self.assertTrue(registry._mapping_needs_manual_recovery(repo, game, 1))
            repo.state, repo.journal = state, deepcopy(valid)
            for defect in ("event", "missing-event", "other-game", "digest", "approval", "shape"):
                with self.subTest(defect=defect):
                    repo.journal = deepcopy(valid)
                    record = repo.journal["records"][0]["intent"]
                    if defect == "event":
                        repo.journal["events"][-1]["state"] = "aborted"
                    elif defect == "missing-event":
                        repo.journal["events"].pop()
                    elif defect == "other-game":
                        record["reference_id"] = "9" * 32 + "/" + clip
                    elif defect == "digest":
                        record["target"]["digest"] = "9" * 64
                    elif defect == "approval":
                        record["approvals"][0]["confirmed"] = False
                    else:
                        repo.journal["records"] = {}
                    self.assertTrue(registry._mapping_needs_manual_recovery(repo, game, 1))
            repo.journal = valid
            repo.revision = 2
            self.assertTrue(registry._mapping_needs_manual_recovery(repo, game, 1))
            self.assertFalse(registry._mapping_needs_manual_recovery(repo, game, 2))
            self.assertTrue(registry._mapping_needs_manual_recovery(repo, "9" * 32, 2))
            self.assertTrue(registry._mapping_needs_manual_recovery(repo, game, True))
            self.assertTrue(registry._mapping_needs_manual_recovery(object(), game, 2))
            repo.fail = True
            self.assertTrue(registry._mapping_needs_manual_recovery(repo, game, 2))
            opened.assert_not_called()
            inspected.assert_not_called()
            path_open.assert_not_called()
        self.assertTrue(all(selected == game for selected in repo.loads))
        self.assertGreater(repo.closes, 0)


    def test_public_reminder_rejects_untrusted_repository_without_access(self):
        from shadowplayer_worker.workspace import video_registry as registry

        class Trap:
            def __getattribute__(self, name):
                raise AssertionError("untrusted repository accessed")

        self.assertTrue(registry.mapping_needs_manual_recovery(Trap(), "a" * 32, 0))

@unittest.skipUnless(_HOSTED, "file operations require a hosted synthetic environment")
class VideoRegistryTests(unittest.TestCase):
    def test_legacy_sync_reminder_uses_real_repository(self):
        from copy import deepcopy
        from shadowplayer_worker.workspace.video_registry import mapping_needs_manual_recovery

        revision, state = self.repo.read(self.game, "video")
        legacy = deepcopy(state)
        peer = uuid4().hex
        legacy["clips"].append(dict(legacy["clips"][0], id=peer))
        legacy["sync"] = [{"id": uuid4().hex, "source": self.clip, "target": peer,
                           "source_ms": "invalid", "target_ms": None}]
        current = self.repo.write(self.game, "video", revision, legacy, "Synthetic legacy")
        self.assertFalse(mapping_needs_manual_recovery(self.repo, self.game, current))
        self.assertEqual(self.repo.read(self.game, "video"), (current, legacy))
        legacy["clips"][1]["sha256"] = "invalid"
        current = self.repo.write(self.game, "video", current, legacy, "Synthetic corruption")
        self.assertTrue(mapping_needs_manual_recovery(self.repo, self.game, current))

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve(strict=True)
        self.repo = StudioRepository(self.root, registered_roots=(self.root,))
        self.game = self.repo.create_game("Synthetic game")
        self.clip = uuid4().hex
        self.source = self.root / "clip.mp4"
        data = b"\x00\x00\x00\x18ftypisom" + b"synthetic video bytes"
        self.source.write_bytes(data)
        self.digest = sha256(data).hexdigest()
        self.repo.write(self.game, "video", 0, _state(self.clip, self.digest, self.source), "Synthetic")
        self.archive = self.root / "result.spvideo"
        _archive(self.repo, self.game, self.archive)
        self.storage = NativeVideoStorage(use_leases=VideoUseLeases())
        self.addCleanup(self.storage.close)

    def attest(self, repository=None):
        repository = repository or self.repo
        for proposal, sequence in (("p0", 1), ("p1", 2)):
            result = self.storage.attest_review(repository, self.game, self.clip, proposal, sequence)
            self.assertEqual(result["status"], "ok")
        registry, _ = self.storage._registry(repository)
        self.proofs = tuple(registry.attested[self.game + "/" + self.clip])

    def bind(self):
        result = self.storage.bind_source(self.repo, self.game, self.clip, str(self.source), self.digest)
        self.assertEqual(result["status"], "ok")
        self.attest()
        self.assertEqual(self.storage.bind_result(self.repo, self.game, str(self.archive))["status"], "ok")

    def call(self, action, token=""):
        return self.storage.handle(action, repository=self.repo, game_id=self.game,
                                   clip_id=self.clip, token=token)

    def test_review_proof_binds_the_exact_authorized_window(self):
        from shadowplayer_worker.workspace.video_registry import _review_proof

        # Construct the same bounded evidence that ingest produces. Legacy
        # evidence remains valid, but its receipt cannot authorize a wider window.
        legacy = _state(self.clip, self.digest, self.source)
        state = _state(self.clip, self.digest, self.source, windowed=True)
        old = tuple(_review_proof(legacy, self.clip, self.digest, "p" + str(i), i + 1)[0]
                    for i in range(2))
        current = tuple(_review_proof(state, self.clip, self.digest, "p" + str(i), i + 1)[0]
                        for i in range(2))
        self.assertNotEqual(old[0], current[0])
        self.assertGreaterEqual(_prediction(legacy, self.clip, self.digest, old)[1], 2)
        self.assertGreaterEqual(_prediction(state, self.clip, self.digest, current)[1], 2)
        with self.assertRaisesRegex(StorageError, "independent_result_unverified"):
            _prediction(state, self.clip, self.digest, (old[0], current[1]))

        # This interval contains the frame and input but is not an approved window.
        malformed = native_video._json(native_video._canonical(state))
        malformed["book"]["evidence"][0]["end_ms"] = 999
        native_video._state(malformed)
        with self.assertRaisesRegex(StorageError, "unverified_review"):
            _review_proof(malformed, self.clip, self.digest, "p0", 1)

        # A scope mismatch is rejected by the model before a receipt can be made.
        malformed = native_video._json(native_video._canonical(legacy))
        malformed["book"]["scopes"].append({
            **malformed["book"]["scopes"][0], "id": "other_scope"})
        malformed["book"]["evidence"][0]["scope_id"] = "other_scope"
        with self.assertRaisesRegex(ValueError, "evidence_mismatch"):
            native_video._state(malformed)
        with self.assertRaisesRegex(ValueError, "evidence_mismatch"):
            _review_proof(malformed, self.clip, self.digest, "p0", 1)

        # A coherent model with a different authorized interval also cannot
        # produce a receipt for the clip's actual interval.
        malformed = native_video._json(native_video._canonical(legacy))
        malformed["book"]["scopes"][0]["end_ms"] = 999
        with self.assertRaisesRegex(StorageError, "unverified_review"):
            _review_proof(malformed, self.clip, self.digest, "p0", 1)

    def test_intent_sqlite_round_trip_preserves_approvals(self):
        from shadowplayer_worker.workspace.learning_store_v2 import LearningStore
        from shadowplayer_worker.workspace.video_registry import (
            _intent, _intent_data, _journal, inspect_source,
        )
        from shadowplayer_worker.workspace.video_storage import Approval
        from shadowplayer_worker.workspace.video_storage_io import RemovalIntent, _stage_path

        target = inspect_source(str(self.source), self.digest)
        intent_id = "1" * 32
        plan_id = "2" * 64
        approvals = (Approval(plan_id, "review", True), Approval(plan_id, "delete_source", True))
        intent = RemovalIntent(intent_id, "revision", self.game + "/" + self.clip,
                               "delete_source", plan_id, approvals, target, None,
                               _stage_path(target, intent_id))
        payload = {"role": "video-storage-registry/1",
                   "records": [{"intent": _intent_data(intent), "state": "prepared"}],
                   "events": [{"id": intent_id, "state": "prepared"}]}
        store = LearningStore.create(self.game)
        try:
            store.add("session", payload)
            encoded = store.to_bytes()
        finally:
            store.close()
        reopened = LearningStore.from_bytes(encoded, self.game)
        try:
            restored = _journal(reopened)["payload"]["records"][0]["intent"]
            self.assertIs(type(restored["approvals"]), list)
            self.assertEqual(_intent(restored), intent)
            restored["approvals"][0]["confirmed"] = 1
            with self.assertRaisesRegex(StorageError, "invalid_journal"):
                _intent(restored)
        finally:
            reopened.close()

    def test_snapshot_uses_held_target_without_reopening(self):
        from shadowplayer_worker.workspace import video_registry as registry_module
        from shadowplayer_worker.workspace import video_storage_io as io

        self.bind()
        registry, _ = self.storage._registry(self.repo)
        target = registry.sources[self.game + "/" + self.clip]
        original_open = registry_module._open_verified

        def guarded_open(file, **kwargs):
            if file == target:
                self.fail("The held source must not be reopened")
            return original_open(file, **kwargs)

        with registry.transaction() as tx:
            with io._open_verified(target, deleting=True) as (fd, parent):
                def check():
                    io._check_open_path(fd, parent, target)

                with tx.hold_target(target, check):
                    with patch.object(registry_module, "_open_verified", side_effect=guarded_open):
                        self.assertEqual(len(tx.snapshot().entries), 1)
                self.assertIsNone(tx._held_target)

    def test_snapshot_requires_a_held_and_revalidated_staged_target(self):
        from shadowplayer_worker.workspace import video_storage_io as io

        self.bind()
        registry, _ = self.storage._registry(self.repo)
        ref = self.game + "/" + self.clip
        target = registry.sources[ref]
        intent_id = "3" * 32
        staged = Path(io._stage_path(target, intent_id))
        intent = io.RemovalIntent(intent_id, "revision", ref, "delete_source", "2" * 64,
                                  (), target, None, str(staged))
        self.source.rename(staged)
        registry.owned_intents.add(intent_id)
        physical = replace(target, path=str(staged))
        with registry.transaction() as tx:
            with patch.object(tx, "_records", return_value={intent_id: (intent, "staged")}):
                with self.assertRaisesRegex(StorageError, "recovery_required"):
                    tx.snapshot()
                with io._open_verified(physical, deleting=True) as (fd, parent):
                    def check():
                        io._check_open_path(fd, parent, physical)

                    with tx.hold_target(target, check):
                        self.assertEqual(len(tx.snapshot().entries), 1)
                staged.write_bytes(bytes(staged.stat().st_size))
                with self.assertRaises(StorageError):
                    with io._open_verified(physical, deleting=True):
                        self.fail("A changed staged file cannot be verified")

    def test_inventory_never_replaces_a_mismatched_genuine_binding(self):
        self.bind()
        registry, _ = self.storage._registry(self.repo)
        ref = self.game + "/" + self.clip
        source = registry.sources[ref]
        revision, state = self.repo.read(self.game, "video")
        registry.inventory[ref] = (revision, native_video._digest(state["clips"][0]), source)
        registry.sources[ref] = replace(source, digest="0" * 64)
        with registry.transaction() as tx:
            with self.assertRaisesRegex(StorageError, "registry_changed"):
                tx.reference_rows()
            with self.assertRaisesRegex(StorageError, "registry_changed"):
                tx.snapshot()


    def _bind_reference_peer(self, *, nested=False):
        self.bind()
        game, clip = self.repo.create_game("Synthetic peer"), uuid4().hex
        folder = self.root / "peer-dir" if nested else self.root
        if nested:
            folder.mkdir()
        path = folder / "peer.mp4"
        data = b"\x00\x00\x00\x18ftypisom" + b"synthetic peer"
        path.write_bytes(data)
        digest = sha256(data).hexdigest()
        state = native_video._empty()
        state["clips"] = [{"id": clip, "sha256": digest, "path": str(path),
                            "start": 0, "end": 1000, "masks": [], "area": None}]
        self.repo.write(game, "video", 0, state, "Synthetic peer")
        self.assertEqual(self.storage.bind_source(self.repo, game, clip, str(path), digest)["status"], "ok")
        return path, self.root / "peer-original.mp4"

    def test_delete_rechecks_peer_at_each_confirmation_and_after_staging(self):
        from shadowplayer_worker.workspace import video_storage_io as io

        peer, saved = self._bind_reference_peer()
        original_archive = self.archive.read_bytes()

        def replace_peer():
            peer.rename(saved)
            peer.write_bytes(b"synthetic replacement")

        def restore_peer():
            peer.unlink()
            saved.rename(peer)

        # A changed peer prevents even the first challenge.
        replace_peer()
        denied = self.call("review-delete")
        self.assertEqual((denied["status"], denied["error"]), ("error", "reference_identity"))
        restore_peer()

        first = self.call("review-delete")
        self.assertEqual(first["status"], "confirm")
        replace_peer()
        denied = self.call("confirm-review", first["token"])
        self.assertEqual((denied["status"], denied["error"]), ("error", "reference_identity"))
        self.assertEqual(self.call("confirm-review", first["token"])["error"], "invalid_token")
        restore_peer()

        first = self.call("review-delete")
        second = self.call("confirm-review", first["token"])
        self.assertEqual(second["stage"], "delete_source")
        replace_peer()
        denied = self.call("confirm-review", second["token"])
        self.assertEqual((denied["status"], denied["error"]), ("error", "reference_identity"))
        restore_peer()

        # A final-stage failure retires the entire result, including its path.
        # The old export is preserved but cannot be rebound in this session.
        denied = self.storage.bind_result(self.repo, self.game, str(self.archive))
        self.assertEqual((denied["status"], denied["error"]), ("error", "independent_result_stale"))
        self.assertEqual(self.archive.read_bytes(), original_archive)
        fresh_archive = self.root / "fresh-result.spvideo"
        _archive(self.repo, self.game, fresh_archive)
        fresh_bytes = fresh_archive.read_bytes()
        self.assertEqual(fresh_bytes, original_archive)
        rebound = self.storage.bind_result(self.repo, self.game, str(fresh_archive))
        self.assertEqual((rebound["status"], rebound["info"]["bound"]), ("ok", 1))

        first = self.call("review-delete")
        second = self.call("confirm-review", first["token"])
        move = io._StagedFile.move

        def move_then_change(staged):
            move(staged)
            replace_peer()

        with patch.object(io._StagedFile, "move", move_then_change):
            denied = self.call("confirm-review", second["token"])
        self.assertEqual((denied["status"], denied["error"]), ("error", "original_restored"))
        self.assertEqual(self.source.read_bytes(), b"\x00\x00\x00\x18ftypisom" + b"synthetic video bytes")
        self.assertEqual(self.archive.read_bytes(), original_archive)
        self.assertEqual(fresh_archive.read_bytes(), fresh_bytes)
        self.assertEqual(peer.read_bytes(), b"synthetic replacement")
        restore_peer()
        self.assertEqual(self.call("confirm-review", second["token"])["error"], "invalid_token")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux no-follow identity checks")
    def test_delete_rejects_linked_peer_and_linked_parent(self):
        peer, saved = self._bind_reference_peer(nested=True)
        peer.rename(saved)
        peer.symlink_to(saved)
        denied = self.call("review-delete")
        self.assertEqual((denied["status"], denied["error"]), ("error", "reference_identity"))
        peer.unlink()
        saved.rename(peer)

        os.link(peer, saved)
        denied = self.call("review-delete")
        self.assertEqual((denied["status"], denied["error"]), ("error", "reference_identity"))
        saved.unlink()

        folder = peer.parent
        moved = self.root / "peer-dir-original"
        folder.rename(moved)
        folder.symlink_to(moved, target_is_directory=True)
        denied = self.call("review-delete")
        self.assertEqual((denied["status"], denied["error"]), ("error", "reference_identity"))
        folder.unlink()
        moved.rename(folder)
        first = self.call("review-delete")
        self.assertEqual(first["status"], "confirm")
        self.assertEqual(self.call("cancel-review", first["token"])["status"], "cancelled")
        self.assertTrue(self.source.exists())
        self.assertTrue(self.archive.exists())

    def test_peer_change_after_commit_retains_the_staged_original(self):
        from shadowplayer_worker.workspace import video_registry as registry_api

        peer, saved = self._bind_reference_peer()
        first = self.call("review-delete")
        second = self.call("confirm-review", first["token"])
        commit = registry_api._Transaction.commit

        def commit_then_change(tx, *args, **kwargs):
            commit(tx, *args, **kwargs)
            peer.rename(saved)
            peer.write_bytes(b"synthetic replacement")

        with patch.object(registry_api._Transaction, "commit", commit_then_change):
            result = self.call("confirm-review", second["token"])
        self.assertEqual((result["status"], result["error"]), ("error", "committed_stage_retained"))
        registry, _ = self.storage._registry(self.repo)
        with registry.transaction() as tx:
            pending = tx.pending_intents()
        self.assertEqual(len(pending), 1)
        intent, state = pending[0]
        self.assertEqual(state, "committed")
        self.assertTrue(Path(intent.staging_path).exists())
        self.assertFalse(self.source.exists())
        self.assertTrue(self.archive.exists())
        self.assertEqual(peer.read_bytes(), b"synthetic replacement")
        self.assertEqual(self.call("confirm-review", second["token"])["error"], "invalid_token")

    def test_two_confirmations_preserve_result_and_allow_explicit_relink(self):
        self.bind()
        first = self.call("review-delete")
        self.assertEqual((first["status"], first["stage"]), ("confirm", "review"))
        second = self.call("confirm-review", first["token"])
        self.assertEqual((second["status"], second["stage"]), ("confirm", "delete_source"))
        self.assertTrue(self.source.exists())
        self.assertEqual(self.call("cancel-review", second["token"])["status"], "cancelled")
        self.assertEqual(self.call("confirm-review", second["token"])["status"], "error")
        self.assertTrue(self.source.exists())

        first = self.call("review-delete")
        second = self.call("confirm-review", first["token"])
        self.assertTrue(self.source.exists())
        self.assertEqual(self.call("confirm-review", second["token"])["status"], "ok")
        self.assertFalse(self.source.exists())
        self.assertTrue(self.archive.exists())
        _, state = self.repo.read(self.game, "video")
        self.assertEqual(state["clips"][0]["path"], "")
        label, support = _prediction(state, self.clip, self.digest, self.proofs)
        self.assertEqual(len(label), 64)
        self.assertGreaterEqual(support, 2)
        # The independent SQLite snapshot remains present and can be reopened.
        folder = self.root / ".shadowplayer-studio" / self.game
        snapshots = list(folder.glob("video-result-*.spdb"))
        self.assertEqual(len(snapshots), 1)
        from shadowplayer_worker.workspace.learning_store_v2 import LearningStore
        store = LearningStore.from_bytes(snapshots[0].read_bytes(), self.game)
        try:
            _, saved = store.read_document("video")
            self.assertEqual(_prediction(saved, self.clip, self.digest, self.proofs), (label, support))
        finally:
            store.close()
        restored = self.root / "relinked.mp4"
        restored.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"synthetic video bytes")
        revision, state = self.repo.read(self.game, "video")
        state["clips"][0]["path"] = str(restored)
        self.repo.write(self.game, "video", revision, state, "Explicit relink")
        self.assertEqual(self.storage.bind_source(self.repo, self.game, self.clip, str(restored),
                                                  self.digest)["status"], "ok")
        self.assertTrue(restored.exists())

    def test_bounded_multi_clip_result_and_explicit_rebind(self):
        second_clip = uuid4().hex
        second_source = self.root / "second.mp4"
        second_data = b"\x00\x00\x00\x18ftypisom" + b"second synthetic video"
        second_source.write_bytes(second_data)
        second_digest = sha256(second_data).hexdigest()
        revision, _ = self.repo.read(self.game, "video")
        state = _multi_state(((self.clip, self.digest, self.source),
                              (second_clip, second_digest, second_source)))
        self.repo.write(self.game, "video", revision, state, "Two synthetic clips")
        archive = self.root / "multi.spvideo"
        _archive(self.repo, self.game, archive)
        for clip, source, digest in ((self.clip, self.source, self.digest),
                                     (second_clip, second_source, second_digest)):
            self.assertEqual(self.storage.bind_source(self.repo, self.game, clip, str(source),
                                                      digest)["status"], "ok")
        for clip, proposal, sequence in ((self.clip, "p00", 1), (self.clip, "p01", 2),
                                         (second_clip, "p10", 3), (second_clip, "p11", 4)):
            self.assertEqual(self.storage.attest_review(self.repo, self.game, clip, proposal,
                                                        sequence)["status"], "ok")
        self.assertEqual(self.storage.bind_result(self.repo, self.game, str(archive))["status"], "ok")
        folder = self.root / ".shadowplayer-studio" / self.game
        snapshots = list(folder.glob("video-result-*.spdb"))
        self.assertEqual(len(snapshots), 1)
        saved = snapshots[0].read_bytes()
        self.assertEqual(self.storage.bind_result(self.repo, self.game, str(archive))["status"], "ok")
        copied_archive = self.root / "multi-copy.spvideo"
        _archive(self.repo, self.game, copied_archive)
        self.assertEqual(copied_archive.read_bytes(), archive.read_bytes())
        self.assertEqual(self.storage.bind_result(self.repo, self.game, str(copied_archive))["status"], "ok")
        self.assertEqual(list(folder.glob("video-result-*.spdb")), snapshots)
        registry, _ = self.storage._registry(self.repo)
        refs = (self.game + "/" + self.clip, self.game + "/" + second_clip)
        with registry.transaction() as tx:
            receipts = [tx.verify_result(ref) for ref in refs]
        self.assertEqual(receipts[0].file, receipts[1].file)
        self.assertEqual(receipts[0].result_id, receipts[1].result_id)
        self.assertTrue(all(r.prediction_support >= 2 for r in receipts))
        for clip in (self.clip, second_clip):
            first = self.storage.handle("review-delete", repository=self.repo, game_id=self.game, clip_id=clip)
            self.assertEqual(first["status"], "confirm")
            second = self.storage.handle("confirm-review", repository=self.repo, game_id=self.game,
                                         clip_id=clip, token=first["token"])
            self.assertEqual(second["stage"], "delete_source")
            cancelled = self.storage.handle("cancel-review", repository=self.repo, game_id=self.game,
                                            clip_id=clip, token=second["token"])
            self.assertEqual(cancelled["status"], "cancelled")
        self.assertEqual(snapshots[0].read_bytes(), saved)
        self.assertTrue(self.source.exists() and second_source.exists())

        # A forged group or a changed marker must never authorize a deletion.
        bound = registry.results[refs[0]]
        with patch.dict(registry.results, {refs[0]: replace(bound, members=(refs[0],))}):
            with registry.transaction() as tx:
                with self.assertRaisesRegex(StorageError, "independent_result_unverified"):
                    tx.verify_result(refs[0])
        with patch("shadowplayer_worker.workspace.video_registry._bundle_marker",
                   return_value={"role": "video-result/2"}):
            with registry.transaction() as tx:
                with self.assertRaisesRegex(StorageError, "independent_result_unverified"):
                    tx.verify_result(refs[0])
        os.link(self.source, self.root / "linked.mp4")
        rejected = self.storage.handle("review-delete", repository=self.repo,
                                       game_id=self.game, clip_id=self.clip)
        self.assertEqual(rejected["status"], "error")
        self.assertTrue(self.source.exists() and second_source.exists() and archive.exists())
        self.assertEqual(snapshots[0].read_bytes(), saved)

    def test_unbound_import_changed_source_and_stale_archive_fail_closed(self):
        self.assertEqual(self.call("review-delete")["status"], "error")
        self.bind()
        self.source.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"changed video bytes")
        self.assertEqual(self.call("review-delete")["status"], "error")
        self.assertTrue(self.source.exists())
        self.assertTrue(self.archive.exists())

    def test_shared_source_in_another_registered_root_is_not_deleted(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        second_root = Path(temp.name).resolve(strict=True)
        roots = (self.root, second_root)
        first_repo = StudioRepository(self.root, registered_roots=roots)
        other_repo = StudioRepository(second_root, registered_roots=roots)
        other_game = other_repo.create_game("Other game")
        other_clip = uuid4().hex
        state = native_video._empty()
        state["clips"] = [{"id": other_clip, "sha256": self.digest, "path": str(self.source),
                           "start": 0, "end": 1000, "masks": [], "area": None}]

        # Bind the verified result before a second reference exists.
        self.assertEqual(self.storage.bind_source(first_repo, self.game, self.clip,
                                                  str(self.source), self.digest)["status"], "ok")
        self.attest(first_repo)
        self.assertEqual(self.storage.bind_result(first_repo, self.game, str(self.archive))["status"], "ok")
        other_repo.write(other_game, "video", 0, state, "Synthetic shared reference")
        self.assertEqual(self.storage.bind_source(other_repo, other_game, other_clip,
                                                  str(self.source), self.digest)["status"], "ok")
        before = (first_repo.read(self.game, "video"), other_repo.read(other_game, "video"))
        files = {p.relative_to(self.root) for p in self.root.rglob("*") if p.is_file()}
        peer_files = {p.relative_to(second_root): p.read_bytes() for p in second_root.rglob("*") if p.is_file()}
        source_bytes, archive_bytes = self.source.read_bytes(), self.archive.read_bytes()
        snapshots = {p: p.read_bytes() for p in
                     (self.root / ".shadowplayer-studio" / self.game).glob("video-result-*.spdb")}
        self.assertEqual(len(snapshots), 1)
        response = self.storage.handle("review-delete", repository=first_repo,
                                       game_id=self.game, clip_id=self.clip)
        self.assertEqual((response["status"], response["error"]), ("error", "plan_blocked"))
        self.assertEqual(self.storage.handle("review-delete", repository=other_repo,
                         game_id=other_game, clip_id=other_clip)["status"], "error")
        self.assertEqual((first_repo.read(self.game, "video"), other_repo.read(other_game, "video")), before)
        self.assertEqual(self.source.read_bytes(), source_bytes)
        self.assertEqual(self.archive.read_bytes(), archive_bytes)
        self.assertEqual({p: p.read_bytes() for p in snapshots}, snapshots)
        self.assertEqual({p.relative_to(self.root) for p in self.root.rglob("*") if p.is_file()}, files)
        self.assertEqual({p.relative_to(second_root): p.read_bytes() for p in second_root.rglob("*")
                          if p.is_file()}, peer_files)

    def test_existing_shared_source_cannot_bind_result_or_be_deleted(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        second_root = Path(temp.name).resolve(strict=True)
        roots = (self.root, second_root)
        first_repo = StudioRepository(self.root, registered_roots=roots)
        other_repo = StudioRepository(second_root, registered_roots=roots)
        other_game = other_repo.create_game("Other game")
        other_clip = uuid4().hex
        state = native_video._empty()
        state["clips"] = [{"id": other_clip, "sha256": self.digest, "path": str(self.source),
                           "start": 0, "end": 1000, "masks": [], "area": None}]
        other_repo.write(other_game, "video", 0, state, "Synthetic shared reference")
        for repo, game, clip in ((first_repo, self.game, self.clip), (other_repo, other_game, other_clip)):
            self.assertEqual(self.storage.bind_source(repo, game, clip, str(self.source),
                                                      self.digest)["status"], "ok")
        self.attest(first_repo)
        before = (first_repo.read(self.game, "video"), other_repo.read(other_game, "video"))
        files = {p.relative_to(self.root) for p in self.root.rglob("*") if p.is_file()}
        peer_files = {p.relative_to(second_root): p.read_bytes() for p in second_root.rglob("*") if p.is_file()}
        source_bytes, archive_bytes = self.source.read_bytes(), self.archive.read_bytes()
        result = self.storage.bind_result(first_repo, self.game, str(self.archive))
        self.assertEqual((result["status"], result["error"]), ("error", "shared_file"))
        for repo, game, clip in ((first_repo, self.game, self.clip), (other_repo, other_game, other_clip)):
            self.assertEqual(self.storage.handle("review-delete", repository=repo,
                             game_id=game, clip_id=clip)["status"], "error")
        self.assertEqual((first_repo.read(self.game, "video"), other_repo.read(other_game, "video")), before)
        self.assertEqual(self.source.read_bytes(), source_bytes)
        self.assertEqual(self.archive.read_bytes(), archive_bytes)
        self.assertEqual({p.relative_to(self.root) for p in self.root.rglob("*") if p.is_file()}, files)
        self.assertEqual({p.relative_to(second_root): p.read_bytes() for p in second_root.rglob("*")
                          if p.is_file()}, peer_files)

    def test_nested_registered_root_is_rejected_without_changes(self):
        nested = self.root / "nested"
        nested.mkdir()
        before = self.repo.read(self.game, "video")
        files = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        with self.assertRaises(WorkspaceConflict):
            StudioRepository(self.root, registered_roots=(self.root, nested)).create_game("Rejected")
        self.assertFalse((nested / ".shadowplayer-studio").exists())
        self.assertEqual(self.repo.read(self.game, "video"), before)
        self.assertEqual({p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*")
                          if p.is_file()}, files)
        self.assertTrue(self.source.exists() and self.archive.exists())

    def test_imported_reviews_and_revoked_generation_do_not_authorize(self):
        self.assertEqual(self.storage.bind_source(self.repo, self.game, self.clip, str(self.source),
                                                  self.digest)["status"], "ok")
        self.assertEqual(self.storage.bind_result(self.repo, self.game, str(self.archive))["status"], "error")
        self.attest()
        self.assertEqual(self.storage.bind_result(self.repo, self.game, str(self.archive))["status"], "ok")
        ticket = self.call("review-delete")
        self.storage.revoke()
        self.assertEqual(self.call("confirm-review", ticket["token"])["status"], "error")
        self.assertEqual(self.call("review-delete")["status"], "error")
        self.assertTrue(self.source.exists())

    def test_active_decoder_blocks_both_review_and_final_confirmation(self):
        self.bind()
        with self.storage.use(self.repo, self.game, self.clip):
            self.assertEqual(self.call("review-delete")["error"], "source_in_use")
        first = self.call("review-delete")
        second = self.call("confirm-review", first["token"])
        with self.storage.use(self.repo, self.game, self.clip):
            self.assertEqual(self.call("confirm-review", second["token"])["error"], "source_in_use")
        self.assertTrue(self.source.exists())
        self.assertEqual(self.call("confirm-review", second["token"])["error"], "invalid_token")

    def test_unlink_and_cache_do_not_require_a_present_source(self):
        self.bind()
        self.source.unlink()  # Only the synthetic file created in setUp.
        ticket = self.call("review-cache")
        self.assertEqual(self.call("confirm-review", ticket["token"])["status"], "ok")
        ticket = self.call("review-unlink")
        self.assertEqual(self.call("confirm-review", ticket["token"])["status"], "ok")
        _, state = self.repo.read(self.game, "video")
        self.assertEqual(state["clips"][0]["path"], "")
        self.assertTrue(self.archive.exists())

    def test_failed_intent_publication_keeps_original_and_archive(self):
        self.bind()
        first = self.call("review-delete")
        second = self.call("confirm-review", first["token"])
        with patch("shadowplayer_worker.workspace.video_registry._Transaction.persist_intent",
                   side_effect=StorageError("publication_failed")):
            self.assertEqual(self.call("confirm-review", second["token"])["status"], "error")
        self.assertTrue(self.source.exists())
        self.assertTrue(self.archive.exists())
        self.assertEqual(self.call("confirm-review", second["token"])["status"], "error")


    def test_group_finalization_requires_a_new_export_and_fresh_confirmations(self):
        second = uuid4().hex
        media = self.root / "second-group.mp4"
        data = b"\x00\x00\x00\x18ftypisom" + b"second synthetic group video"
        media.write_bytes(data)
        digest = sha256(data).hexdigest()
        revision, _ = self.repo.read(self.game, "video")
        self.repo.write(self.game, "video", revision, _multi_state((
            (self.clip, self.digest, self.source), (second, digest, media))), "Synthetic group")
        archive = self.root / "group.spvideo"
        _archive(self.repo, self.game, archive)
        original_archive = archive.read_bytes()
        for clip, path, checksum in ((self.clip, self.source, self.digest), (second, media, digest)):
            self.assertEqual(self.storage.bind_source(self.repo, self.game, clip, str(path), checksum)["status"], "ok")
        for clip, proposal, seq in ((self.clip, "p00", 1), (self.clip, "p01", 2),
                                    (second, "p10", 3), (second, "p11", 4)):
            self.assertEqual(self.storage.attest_review(self.repo, self.game, clip, proposal, seq)["status"], "ok")
        self.assertEqual(self.storage.bind_result(self.repo, self.game, str(archive))["status"], "ok")
        alias = self.root / "group-copy.spvideo"
        _archive(self.repo, self.game, alias)
        self.assertEqual(self.storage.bind_result(self.repo, self.game, str(alias))["status"], "ok")
        folder = self.root / ".shadowplayer-studio" / self.game
        old_files = list(folder.glob("video-result-*.spdb"))
        self.assertEqual(len(old_files), 1)
        old_bytes = old_files[0].read_bytes()

        def request(action, clip, token=""):
            return self.storage.handle(action, repository=self.repo, game_id=self.game, clip_id=clip, token=token)

        first = request("review-delete", self.clip)
        self.assertEqual(first["status"], "confirm")
        final = request("confirm-review", self.clip, first["token"])
        self.assertEqual(final["stage"], "delete_source")
        self.assertEqual(request("cancel-review", self.clip, final["token"])["status"], "cancelled")
        self.assertTrue(self.source.exists() and media.exists())
        self.assertEqual(request("confirm-review", self.clip, final["token"])["error"], "invalid_token")

        other = request("review-delete", second)
        self.assertEqual(other["status"], "confirm")
        other_final = request("confirm-review", second, other["token"])
        self.assertEqual(other_final["stage"], "delete_source")

        first = request("review-delete", self.clip)
        self.assertEqual(first["status"], "confirm")
        final = request("confirm-review", self.clip, first["token"])
        self.assertEqual(final["stage"], "delete_source")
        self.assertEqual(request("confirm-review", self.clip, final["token"])["status"], "ok")
        self.assertFalse(self.source.exists())
        self.assertTrue(media.exists())
        self.assertEqual(request("confirm-review", self.clip, final["token"])["error"], "invalid_token")
        self.assertEqual(request("confirm-review", second, other_final["token"])["error"], "invalid_token")
        self.assertEqual(request("review-delete", second)["status"], "error")
        for old in (archive, alias):
            rejected = self.storage.bind_result(self.repo, self.game, str(old))
            self.assertEqual(rejected["error"], "independent_result_stale")
            self.assertEqual(old.read_bytes(), original_archive)
        self.assertEqual(old_files[0].read_bytes(), old_bytes)

        # The host writes a new export explicitly; equal portable bytes do not
        # identify the same file. A new result and two new approvals are required.
        fresh = self.root / "group-next.spvideo"
        _archive(self.repo, self.game, fresh)
        self.assertEqual(self.storage.bind_result(self.repo, self.game, str(fresh))["status"], "ok")
        self.assertEqual(len(list(folder.glob("video-result-*.spdb"))), 2)
        registry, _ = self.storage._registry(self.repo)
        self.assertNotIn(self.game + "/" + self.clip, registry.results)
        self.assertIn(self.game + "/" + second, registry.results)
        first = request("review-delete", second)
        self.assertEqual(first["status"], "confirm")
        final = request("confirm-review", second, first["token"])
        self.assertEqual(final["stage"], "delete_source")
        self.assertEqual(request("cancel-review", second, final["token"])["status"], "cancelled")
        self.assertTrue(media.exists())
        first = request("review-delete", second)
        self.assertEqual(first["status"], "confirm")
        final = request("confirm-review", second, first["token"])
        self.assertEqual(final["stage"], "delete_source")
        fresh.write_bytes(b"changed synthetic group export")
        self.assertEqual(request("confirm-review", second, final["token"])["status"], "error")
        self.assertTrue(media.exists())
        self.assertEqual(request("confirm-review", second, final["token"])["error"], "invalid_token")
        self.assertEqual(self.storage.bind_result(self.repo, self.game, str(fresh))["status"], "error")
        fresh = self.root / "group-final.spvideo"
        _archive(self.repo, self.game, fresh)
        self.assertEqual(self.storage.bind_result(self.repo, self.game, str(fresh))["status"], "ok")
        self.assertEqual(len(list(folder.glob("video-result-*.spdb"))), 3)
        first = request("review-delete", second)
        self.assertEqual(first["status"], "confirm")
        final = request("confirm-review", second, first["token"])
        self.assertEqual(final["stage"], "delete_source")
        self.assertEqual(request("confirm-review", second, final["token"])["status"], "ok")
        self.assertFalse(media.exists())
        self.assertEqual(old_files[0].read_bytes(), old_bytes)
        self.assertEqual(archive.read_bytes(), original_archive)
        self.assertTrue(fresh.exists())
        from shadowplayer_worker.workspace.learning_store_v2 import LearningStore
        store = LearningStore.from_bytes(old_bytes, self.game)
        try:
            self.assertEqual(store.get(1)["payload"]["role"], "video-result/2")
            self.assertIsNotNone(store.read_document("video")[1])
        finally:
            store.close()

    def test_changed_group_archive_cannot_authorize_removal(self):
        self.bind()
        first = self.call("review-delete")
        self.assertEqual(first["status"], "confirm")
        final = self.call("confirm-review", first["token"])
        self.assertEqual(final["stage"], "delete_source")
        self.archive.write_bytes(b"changed synthetic archive")
        self.assertEqual(self.call("confirm-review", final["token"])["status"], "error")
        self.assertTrue(self.source.exists())
        self.assertEqual(self.call("confirm-review", final["token"])["error"], "invalid_token")

if __name__ == "__main__":
    unittest.main()
