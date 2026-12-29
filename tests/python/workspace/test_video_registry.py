"""Hosted synthetic checks for the video registry and durable removal journal."""

# OpenAI-Codex_SourceCode01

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
from shadowplayer_worker.app.native_video_storage import NativeVideoStorage
from shadowplayer_worker.learning.video_learning import FeatureEvidence, Frame
from shadowplayer_worker.workspace.studio_repository import StudioRepository
from shadowplayer_worker.workspace.video_evidence import (
    AuthorizedScope, Evidence, EvidenceBook, InputLink, Proposal,
)
from shadowplayer_worker.workspace.video_registry import VideoUseLeases, _prediction
from shadowplayer_worker.workspace.video_storage_io import StorageError

_HOSTED = (os.environ.get("GITHUB_ACTIONS") == "true"
           and os.environ.get("RUNNER_OS") in ("Windows", "Linux"))


def _state(clip_id, digest, path):
    state = native_video._empty()
    scope = AuthorizedScope("scope", clip_id, "authorization", 0, 1000, (0, 0, 20, 20))
    book = EvidenceBook()
    book.add_scope(scope)
    for index, at in enumerate((100, 200)):
        evidence_id = "e" + str(index)
        book.add_evidence(Evidence(evidence_id, scope.id, at, at + 1))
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


def _archive(repo, game, path):
    _, state = repo.read(game, "video")
    portable = native_video._portable(state)
    _, _, model = native_video._model(portable)
    body = {"format": "shadowplayer-video-v1", "game_id": game, "state": portable,
            "model_sha256": sha256(model.to_bytes()).hexdigest()}
    repo.write_export(str(path), native_video._canonical({"body": body, "sha256": native_video._digest(body)}))


@unittest.skipUnless(_HOSTED, "file operations require a hosted synthetic environment")
class VideoRegistryTests(unittest.TestCase):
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

    def test_unbound_import_changed_source_and_stale_archive_fail_closed(self):
        self.assertEqual(self.call("review-delete")["status"], "error")
        self.bind()
        self.source.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"changed video bytes")
        self.assertEqual(self.call("review-delete")["status"], "error")
        self.assertTrue(self.source.exists())
        self.assertTrue(self.archive.exists())

    def test_shared_source_in_another_registered_root_is_not_deleted(self):
        second_root = self.root / "other"
        second_root.mkdir()
        roots = (self.root, second_root)
        first_repo = StudioRepository(self.root, registered_roots=roots)
        other_repo = StudioRepository(second_root, registered_roots=roots)
        other_game = other_repo.create_game("Other game")
        other_clip = uuid4().hex
        state = native_video._empty()
        state["clips"] = [{"id": other_clip, "sha256": self.digest, "path": str(self.source),
                           "start": 0, "end": 1000, "masks": [], "area": None}]
        other_repo.write(other_game, "video", 0, state, "Synthetic shared reference")
        self.assertEqual(self.storage.bind_source(first_repo, self.game, self.clip,
                                                  str(self.source), self.digest)["status"], "ok")
        self.assertEqual(self.storage.bind_source(other_repo, other_game, other_clip,
                                                  str(self.source), self.digest)["status"], "ok")
        self.attest(first_repo)
        self.assertEqual(self.storage.bind_result(first_repo, self.game, str(self.archive))["status"], "ok")
        response = self.storage.handle("review-delete", repository=first_repo,
                                       game_id=self.game, clip_id=self.clip)
        self.assertEqual(response["status"], "error")
        self.assertTrue(self.source.exists())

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


if __name__ == "__main__":
    unittest.main()
