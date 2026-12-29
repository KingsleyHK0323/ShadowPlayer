"""Synthetic confirmation-boundary checks for native video storage."""

# OpenAI-Codex_SourceCode01
# OpenAI-Codex_SourceCode02_StorageRelink58

from contextlib import nullcontext
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import native_video_storage as api
from shadowplayer_worker.workspace.video_storage_io import StorageError
from shadowplayer_worker.workspace.video_registry import VideoUseLeases


class NativeVideoStorageTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.0
        self.storage = api.NativeVideoStorage(clock=lambda: self.now, use_leases=VideoUseLeases())
        self.addCleanup(self.storage.close)
        self.game, self.clip = "a" * 32, "b" * 32
        self.ref = self.game + "/" + self.clip
        self.registry = SimpleNamespace(sources={self.ref: SimpleNamespace(path="/synthetic/clip.mp4")},
                                        results={self.ref: object()}, attested={}, close=Mock(), owned_intents=set())
        self.registry.transaction = lambda: nullcontext(SimpleNamespace(pending_intents=lambda: ()))
        self.service = Mock()
        plan = SimpleNamespace(reclaim_upper_bound=42, affected_references=(self.ref,))
        self.first = SimpleNamespace(token="inner1", stage="review", target_path="/synthetic/clip.mp4",
                                     plan=plan)
        self.second = SimpleNamespace(token="inner2", stage="delete_source",
                                      target_path="/synthetic/clip.mp4", plan=plan)
        self.service.begin.return_value = self.first
        self.patches = [
            patch.object(VideoUseLeases, "hold", return_value=nullcontext()),
            patch.object(self.storage, "_registry", return_value=(self.registry, ("root",))),
            patch.object(self.storage, "_clip", return_value=(1, {"path": "/synthetic/clip.mp4"})),
            patch.object(api, "VideoStorageService", return_value=self.service),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)

    def call(self, action, token="", game=None):
        return self.storage.handle(action, repository=object(), game_id=game or self.game,
                                   clip_id=self.clip, token=token)

    def test_two_distinct_confirmations_and_replay_rejection(self):
        self.service.confirm.side_effect = (self.second, None)
        first = self.call("review-delete")
        self.assertEqual((first["status"], first["stage"]), ("confirm", "review"))
        self.service.confirm.assert_not_called()
        second = self.call("confirm-review", first["token"])
        self.assertEqual((second["status"], second["stage"]), ("confirm", "delete_source"))
        self.assertNotEqual(first["token"], second["token"])
        self.assertIn(self.ref, self.registry.sources)
        self.assertEqual(self.call("confirm-review", second["token"])["status"], "ok")
        self.assertNotIn(self.ref, self.registry.sources)
        self.assertEqual(self.call("confirm-review", second["token"])["status"], "error")
        self.assertEqual(self.service.confirm.call_args_list[0].args, ("inner1", True))
        self.assertEqual(self.service.confirm.call_args_list[1].args, ("inner2", True))

    def test_cancel_expiry_and_wrong_owner_do_not_authorize(self):
        first = self.call("review-delete")
        self.assertEqual(self.call("cancel-review", first["token"])["status"], "cancelled")
        self.service.confirm.assert_called_once_with("inner1", False)
        self.service.confirm.reset_mock()
        first = self.call("review-delete")
        self.now += 121
        self.assertEqual(self.call("confirm-review", first["token"])["status"], "error")
        self.service.confirm.assert_called_once_with("inner1", False)
        self.service.confirm.reset_mock()
        first = self.call("review-delete")
        self.assertEqual(self.call("confirm-review", first["token"], "c" * 32)["status"], "error")
        self.service.confirm.assert_called_once_with("inner1", False)
        self.assertIn(self.ref, self.registry.sources)

    def test_unlink_and_memory_cache_require_confirmation(self):
        for action in ("review-unlink", "review-cache"):
            ticket = self.call(action)
            self.assertEqual((ticket["status"], ticket["stage"]), ("confirm", "confirm"))
            self.assertEqual(self.call("cancel-review", ticket["token"])["status"], "cancelled")
        self.service.begin.assert_not_called()
        self.service.confirm.assert_not_called()

    def test_revoke_invalidates_pending_and_close_is_idempotent(self):
        ticket = self.call("review-delete")
        self.storage.revoke()
        self.service.confirm.assert_called_once_with("inner1", False)
        self.assertEqual(self.call("confirm-review", ticket["token"])["status"], "error")
        self.storage.close()
        self.storage.close()

    def test_unwired_usage_cannot_authorize_deletion(self):
        self.storage._use_leases = None
        self.assertEqual(self.call("review-delete")["error"], "usage_unverified")
        self.service.begin.assert_not_called()

    def test_unknown_and_untrusted_recovery_are_rejected(self):
        self.assertEqual(self.call("delete-source", "/arbitrary/path")["status"], "error")
        self.assertEqual(self.call("review-recovery", "not-a-token")["status"], "error")
        self.assertEqual(self.call("review-delete", "unexpected")["status"], "error")
        self.service.begin.assert_not_called()

    def test_relink_revokes_only_target_and_cancels_all_tickets(self):
        other = self.game + "/" + "c" * 32
        old = SimpleNamespace(path="/synthetic/old.mp4", digest="a" * 64)
        new = SimpleNamespace(path="/synthetic/new.mp4", digest="a" * 64)
        self.registry.sources[self.ref] = old
        self.registry.sources[other] = object()
        self.registry.attested = {self.ref: {"proof"}, other: {"other"}}
        self.registry.results[other] = object()
        first = self.call("review-delete")
        clip = {"path": old.path, "sha256": old.digest}
        with patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", return_value=new) as inspect, \
             patch.object(api, "_identity", side_effect=lambda source: source.path):
            with self.storage.relink_guard(object(), self.game, self.clip, new.path, new.digest):
                self.assertNotIn(self.ref, self.registry.sources)
                self.assertNotIn(self.ref, self.registry.attested)
                self.assertNotIn(self.ref, self.registry.results)
                self.assertIn(other, self.registry.sources)
                self.assertIn(other, self.registry.attested)
                self.assertIn(other, self.registry.results)
                clip["path"] = new.path
        self.assertIs(self.registry.sources[self.ref], new)
        self.assertEqual([call.args for call in inspect.call_args_list], [(new.path, new.digest)] * 3)
        self.service.confirm.assert_called_once_with("inner1", False)
        self.assertEqual(self.call("confirm-review", first["token"])["status"], "error")

    def test_relink_refuses_active_source_and_still_cancels_tickets(self):
        old = SimpleNamespace(path="/synthetic/old.mp4", digest="a" * 64)
        new = SimpleNamespace(path="/synthetic/new.mp4", digest=old.digest)
        self.registry.sources[self.ref] = old
        first = self.call("review-delete")
        clip = {"path": old.path, "sha256": old.digest}
        with patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", return_value=new), \
             patch.object(api, "_identity", side_effect=lambda source: source.path), \
             patch.object(VideoUseLeases, "hold", side_effect=StorageError("source_in_use")):
            with self.assertRaisesRegex(StorageError, "source_in_use"):
                with self.storage.relink_guard(object(), self.game, self.clip, new.path, new.digest):
                    self.fail("An active source must not be rebound")
        self.assertNotIn(self.ref, self.registry.sources)
        self.assertEqual(self.call("confirm-review", first["token"])["status"], "error")
        self.service.confirm.assert_called_once_with("inner1", False)

    def test_pending_recovery_prevents_relink_without_removing_other_bindings(self):
        other = self.game + "/" + "c" * 32
        new = SimpleNamespace(path="/synthetic/new.mp4", digest="a" * 64)
        self.registry.sources[other] = object()
        self.registry.transaction = lambda: nullcontext(SimpleNamespace(
            pending_intents=lambda: ((SimpleNamespace(reference_id=self.ref), "staged"),)))
        clip = {"path": "/untrusted/old.mp4", "sha256": new.digest}
        with patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", return_value=new):
            with self.assertRaisesRegex(StorageError, "recovery_required"):
                with self.storage.relink_guard(object(), self.game, self.clip, new.path, new.digest):
                    self.fail("An unfinished recovery must be resolved first")
        self.assertNotIn(self.ref, self.registry.sources)
        self.assertIn(other, self.registry.sources)

    def test_unbound_relink_inspects_only_the_explicit_new_path(self):
        other = self.game + "/" + "c" * 32
        self.registry.sources.pop(self.ref)
        self.registry.sources[other] = object()
        new = SimpleNamespace(path="/synthetic/new.mp4", digest="a" * 64)
        clip = {"path": "/untrusted/old.mp4", "sha256": new.digest}
        with patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", return_value=new) as inspect, \
             patch.object(VideoUseLeases, "hold", return_value=nullcontext()) as hold:
            with self.storage.relink_guard(object(), self.game, self.clip, new.path, new.digest):
                self.assertNotIn(self.ref, self.registry.sources)
                clip["path"] = new.path
        self.assertEqual([call.args for call in inspect.call_args_list], [(new.path, new.digest)] * 3)
        hold.assert_called_once_with(new)
        self.assertIs(self.registry.sources[self.ref], new)
        self.assertIn(other, self.registry.sources)

    def test_invalid_new_source_never_enters_write_and_does_not_reauthorize(self):
        old = SimpleNamespace(path="/synthetic/old.mp4", digest="a" * 64)
        self.registry.sources[self.ref] = old
        clip = {"path": old.path, "sha256": old.digest}
        with patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", side_effect=StorageError("invalid_binding")) as inspect:
            with self.assertRaisesRegex(StorageError, "invalid_binding"):
                with self.storage.relink_guard(object(), self.game, self.clip, "/synthetic/bad.mp4", old.digest):
                    self.fail("An invalid source must not reach the write")
        inspect.assert_called_once_with("/synthetic/bad.mp4", old.digest)
        self.assertNotIn(self.ref, self.registry.sources)

    def test_same_source_is_leased_only_once(self):
        source = SimpleNamespace(path="/synthetic/clip.mp4", digest="a" * 64)
        self.registry.sources[self.ref] = source
        clip = {"path": source.path, "sha256": source.digest}
        with patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", return_value=source), \
             patch.object(api, "_identity", return_value="same"), \
             patch.object(VideoUseLeases, "hold", return_value=nullcontext()) as hold:
            with self.storage.relink_guard(object(), self.game, self.clip, source.path, source.digest):
                pass
        hold.assert_called_once_with(source)

    def test_service_failure_does_not_grant_another_ticket(self):
        self.service.confirm.side_effect = StorageError("plan_changed")
        first = self.call("review-delete")
        self.assertEqual(self.call("confirm-review", first["token"])["error"], "plan_changed")
        self.assertEqual(self.call("confirm-review", first["token"])["error"], "invalid_token")
        self.assertIn(self.ref, self.registry.sources)


if __name__ == "__main__":
    unittest.main()
