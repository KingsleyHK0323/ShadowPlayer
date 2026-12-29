"""Synthetic confirmation-boundary checks for native video storage.

OpenAI-Codex_RecoveryServiceV
"""

# OpenAI-Codex_SourceCode01
# OpenAI-Codex_SourceCode02_StorageRelink58
# OpenAI-Codex_BatchLockU
# OpenAI-Codex_SourceCode03
# OpenAI-Codex_InventoryRegistryY
# OpenAI-Codex_InventoryCountZ
# OpenAI-Codex_SharedReferenceCheck
# OpenAI-Codex_RegistryFixtureAG
# OpenAI-Codex_StorageInfoAI
# OpenAI-Codex_RelinkMoveAK

from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import replace
from hashlib import sha256
from tempfile import TemporaryDirectory
from uuid import uuid4
import os
from pathlib import Path
import sys
from types import MethodType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import native_video_storage as api
from shadowplayer_worker.workspace.video_storage_io import StorageError
from shadowplayer_worker.workspace.video_registry import BoundResult, VideoRegistry, VideoUseLeases

from shadowplayer_worker.workspace.video_storage import FileEvidence, ResultReceipt


# OpenAI-Codex_VideoBatchBindingFix
class NativeVideoStorageTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.0
        self.storage = api.NativeVideoStorage(clock=lambda: self.now, use_leases=VideoUseLeases())
        self.addCleanup(self.storage.close)
        self.game, self.clip = "a" * 32, "b" * 32
        self.ref = self.game + "/" + self.clip
        archive = replace(self.source("result.spvideo", 2), digest=sha256(b"synthetic archive").hexdigest())
        self.registry = SimpleNamespace(sources={self.ref: self.source("clip.mp4", 1)},
                                        results={self.ref: self.result(self.ref, "d" * 32, archive)},
                                        attested={}, close=Mock(), owned_intents=set(),
                                        archive_history={}, retired_archives=set())
        # Use the real in-memory retirement implementation without opening any files.
        self.registry.retire_result = MethodType(VideoRegistry.retire_result, self.registry)
        self.registry.transaction = lambda: nullcontext(SimpleNamespace(pending_intents=lambda: (), get_intent=lambda _: None))
        self.service = Mock()
        plan = SimpleNamespace(reclaim_upper_bound=42, affected_references=(self.ref,))
        self.first = SimpleNamespace(token="inner1", stage="review", target_path="/synthetic/clip.mp4",
                                     plan=plan)
        self.second = SimpleNamespace(token="inner2", stage="delete_source",
                                      target_path="/synthetic/clip.mp4", plan=plan)
        self.service.begin.return_value = self.first
        self.patches = [
            patch.object(VideoUseLeases, "hold", return_value=nullcontext()),
            patch.object(self.storage, "_operation_lease", return_value=nullcontext()),
            patch.object(self.storage, "_registry", return_value=(self.registry, ("root",))),
            patch.object(self.storage, "_clip", return_value=(1, {"path": self.source("clip.mp4", 1).path, "sha256": "a" * 64})),
            patch.object(api, "VideoStorageService", return_value=self.service),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)

    @staticmethod
    def source(name, inode):
        # Match the host path syntax without accessing a real file.
        root = Path("C:/synthetic") if os.name == "nt" else Path("/synthetic")
        return FileEvidence(str(root / name), 1, inode, 20, "a" * 64, 1, True, False,
                            "windows" if os.name == "nt" else "posix")

    def result(self, ref, result_id, archive):
        receipt = ResultReceipt(archive, archive.digest, True, True, True, "sqlite", result_id, 1,
                                ref, self.source("clip.mp4", 1).digest, "synthetic", 2)
        return BoundResult(receipt, archive, 1, "e" * 64, ())

    def call(self, action, token="", game=None):
        return self.storage.handle(action, repository=object(), game_id=game or self.game,
                                   clip_id=self.clip, token=token)

    def recovery_fixture(self, state="prepared"):
        from shadowplayer_worker.workspace.video_storage_io import RemovalIntent, _stage_path

        source = self.registry.sources[self.ref]
        intent_id = "d" * 32
        intent = RemovalIntent(intent_id, "revision", self.ref, "delete_source", "plan",
                               (), source, None, _stage_path(source, intent_id))
        record = [(intent, state)]
        self.registry.owned_intents.add(intent_id)
        self.registry.transaction = lambda: nullcontext(SimpleNamespace(
            pending_intents=lambda: tuple(record) if record[0][1] not in ("aborted", "restored") else (),
            get_intent=lambda key: record[0] if key == intent_id else None))
        return intent, record

    def test_info_requires_a_result_for_the_current_source_revision(self):
        self.assertTrue(self.call("info")["info"]["result_ready"])
        self.registry.results[self.ref] = replace(self.registry.results[self.ref], source_revision=2)
        self.assertFalse(self.call("info")["info"]["result_ready"])
        del self.registry.results[self.ref]
        self.assertFalse(self.call("info")["info"]["result_ready"])

    def test_recovery_requires_owned_exact_pending_and_does_not_disclose_errors(self):
        intent, record = self.recovery_fixture()
        info = self.call("info")["info"]
        self.assertEqual(info["recoveries"], [{"id": intent.intent_id, "state": "prepared"}])
        self.assertFalse(info["manual_recovery_required"])
        self.registry.owned_intents.clear()
        info = self.call("info")["info"]
        self.assertEqual(info["recoveries"], [])
        self.assertTrue(info["manual_recovery_required"])
        self.assertEqual(self.call("review-recovery", intent.intent_id)["status"], "error")
        self.registry.owned_intents.add(intent.intent_id)
        record[0] = (intent, "committed")
        self.assertTrue(self.call("info")["info"]["manual_recovery_required"])
        self.assertEqual(self.call("review-delete")["status"], "error")
        self.assertEqual(api._error(StorageError("manual_recovery_required", "/private/stage"))["info"], {})
        self.service.restore_pending.assert_not_called()

    def test_recovery_revalidates_state_and_consumes_ticket_once(self):
        intent, record = self.recovery_fixture()
        with patch.object(Path, "lstat", side_effect=FileNotFoundError):
            ticket = self.call("review-recovery", intent.intent_id)
            self.assertEqual((ticket["status"], ticket["stage"]), ("confirm", "restore"))
            self.assertEqual(ticket["info"]["staging_path"], intent.staging_path)
            self.assertEqual(self.call("cancel-review", ticket["token"])["status"], "cancelled")
            self.assertEqual(self.call("confirm-review", ticket["token"])["status"], "error")
            ticket = self.call("review-recovery", intent.intent_id)
            record[0] = (intent, "staged")
            self.assertEqual(self.call("confirm-review", ticket["token"])["status"], "error")
            self.service.restore_pending.assert_not_called()
            ticket = self.call("review-recovery", intent.intent_id)
            self.service.restore_pending.side_effect = lambda *_a, **_kw: record.__setitem__(0, (intent, "restored"))
            self.assertEqual(self.call("confirm-review", ticket["token"])["status"], "ok")
            self.service.restore_pending.assert_called_once_with(intent.intent_id, confirmed=True)
            self.assertEqual(self.call("confirm-review", ticket["token"])["status"], "error")
            self.assertEqual(self.call("info")["info"]["recoveries"], [])

    def test_recovery_uncertain_never_retries_or_claims_success(self):
        intent, _ = self.recovery_fixture("staged")
        self.service.restore_pending.side_effect = StorageError("io_failure", "/private/stage")
        with patch.object(Path, "lstat", side_effect=FileNotFoundError):
            ticket = self.call("review-recovery", intent.intent_id)
            reply = self.call("confirm-review", ticket["token"])
            self.assertEqual((reply["status"], reply["error"], reply["info"]),
                             ("error", "recovery_uncertain", {}))
            self.assertEqual(self.call("confirm-review", ticket["token"])["status"], "error")
        self.service.restore_pending.assert_called_once_with(intent.intent_id, confirmed=True)

    def test_review_guard_checks_binding_and_holds_lease_before_write(self):
        source = self.registry.sources[self.ref]
        with patch.object(api, "_review_proof") as proof,              patch.object(self.storage._use_leases, "hold", return_value=nullcontext()) as hold:
            with self.storage.review_guard(object(), self.game, self.clip, 1, {}, "p", 2):
                proof.assert_called_once_with({}, self.clip, source.digest, "p", 2)
                hold.assert_called_once_with(source)
            with self.assertRaisesRegex(StorageError, "source_not_bound"):
                with self.storage.review_guard(object(), self.game, self.clip, 0, {}, "p", 2):
                    self.fail("A stale revision cannot authorize review")
            self.assertEqual(proof.call_count, 1)
            self.registry.sources.clear()
            with self.assertRaisesRegex(StorageError, "source_not_bound"):
                with self.storage.review_guard(object(), self.game, self.clip, 1, {}, "p", 2):
                    self.fail("Unbound evidence cannot authorize review")
            self.assertEqual(hold.call_count, 1)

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

    def group_bindings(self):
        member = self.game + "/" + "c" * 32
        unrelated = self.game + "/" + "e" * 32
        original = self.registry.results[self.ref]
        archive = original.archive
        older = replace(archive, path=archive.path + ".old", inode=4,
                        digest=sha256(b"older synthetic archive").hexdigest())
        separate = replace(archive, path=archive.path + ".other", inode=5,
                           digest=sha256(b"unrelated synthetic archive").hexdigest())
        self.registry.sources[member] = self.source("member.mp4", 6)
        self.registry.sources[unrelated] = self.source("other.mp4", 7)
        self.registry.results[member] = self.result(member, "d" * 32, archive)
        self.registry.results[unrelated] = self.result(unrelated, "f" * 32, separate)
        self.registry.archive_history = {"d" * 32: {older, archive}, "f" * 32: {separate}}
        return member, unrelated, original, older, separate

    def test_cancel_at_either_stage_keeps_group_bound(self):
        member, unrelated, original, older, separate = self.group_bindings()
        self.service.confirm.side_effect = lambda inner, yes: self.second if yes and inner == "inner1" else None
        for stage in ("review", "delete_source"):
            with self.subTest(stage=stage):
                first = self.call("review-delete")
                ticket = first
                if stage == "delete_source":
                    ticket = self.call("confirm-review", first["token"])
                    self.assertEqual(ticket["stage"], "delete_source")
                self.assertIs(self.registry.results[self.ref], original)
                self.assertIn(member, self.registry.results)
                self.assertEqual(self.call("cancel-review", ticket["token"])["status"], "cancelled")
                self.assertEqual(self.call("confirm-review", ticket["token"])["error"], "invalid_token")
                self.assertIs(self.registry.results[self.ref], original)
                self.assertIn(member, self.registry.results)
                self.assertIn(unrelated, self.registry.results)
                self.assertEqual(self.registry.archive_history["d" * 32], {older, original.archive})
                self.assertEqual(self.registry.retired_archives, set())

    def check_group_retirement(self, fail):
        member, unrelated, original, older, separate = self.group_bindings()
        unrelated_result = self.registry.results[unrelated]

        def confirm(inner, yes):
            if not yes:
                return None
            if inner == "inner1":
                return self.second
            self.assertEqual(inner, "inner2")
            if fail:
                raise StorageError("plan_changed")
            return None

        self.service.confirm.side_effect = confirm
        first = self.call("review-delete")
        second = self.call("confirm-review", first["token"])
        self.assertEqual((second["status"], second["stage"]), ("confirm", "delete_source"))
        self.assertIs(self.registry.results[self.ref], original)
        self.assertIn(member, self.registry.results)
        self.assertEqual(self.registry.retired_archives, set())
        reply = self.call("confirm-review", second["token"])
        self.assertEqual(reply["status"], "error" if fail else "ok")
        if fail:
            self.assertEqual(reply["error"], "plan_changed")
            self.assertIn(self.ref, self.registry.sources)
        else:
            self.assertNotIn(self.ref, self.registry.sources)
        self.assertNotIn(self.ref, self.registry.results)
        self.assertNotIn(member, self.registry.results)
        self.assertIn(member, self.registry.sources)
        self.assertIs(self.registry.results[unrelated], unrelated_result)
        self.assertEqual(self.registry.retired_archives, {older, original.archive})
        self.assertEqual(self.registry.archive_history, {"f" * 32: {separate}})
        for token in (first["token"], second["token"]):
            self.assertEqual(self.call("confirm-review", token)["error"], "invalid_token")

    def test_success_retires_only_the_confirmed_result_group(self):
        self.check_group_retirement(False)

    def test_final_failure_also_retires_the_result_group(self):
        self.check_group_retirement(True)

    def test_unlink_cancellation_and_stale_confirmation_preserve_group(self):
        member, unrelated, original, older, separate = self.group_bindings()
        first = self.call("review-unlink")
        self.assertEqual(self.call("cancel-review", first["token"])["status"], "cancelled")
        self.assertEqual(self.call("confirm-review", first["token"])["error"], "invalid_token")
        first = self.call("review-unlink")
        with patch.object(self.storage, "_clip", return_value=(
                2, {"path": self.source("clip.mp4", 1).path, "sha256": "a" * 64})):
            denied = self.call("confirm-review", first["token"])
        self.assertEqual(denied["error"], "registry_changed")
        self.assertEqual(self.call("confirm-review", first["token"])["error"], "invalid_token")
        self.assertIs(self.registry.results[self.ref], original)
        self.assertIn(member, self.registry.results)
        self.assertIn(unrelated, self.registry.results)
        self.assertEqual(self.registry.retired_archives, set())

    def test_uncertain_unlink_retires_only_its_group(self):
        member, unrelated, original, older, separate = self.group_bindings()
        unrelated_result = self.registry.results[unrelated]
        tx = SimpleNamespace(pending_intents=lambda: (),
                             unlink=Mock(side_effect=StorageError("registry_changed")))
        self.registry.transaction = lambda: nullcontext(tx)
        first = self.call("review-unlink")
        denied = self.call("confirm-review", first["token"])
        self.assertEqual(denied["error"], "registry_changed")
        tx.unlink.assert_called_once_with(self.game, self.clip, 1)
        self.assertEqual(self.call("confirm-review", first["token"])["error"], "invalid_token")
        self.assertNotIn(self.ref, self.registry.sources)
        self.assertNotIn(self.ref, self.registry.results)
        self.assertNotIn(member, self.registry.results)
        self.assertIn(member, self.registry.sources)
        self.assertIs(self.registry.results[unrelated], unrelated_result)
        self.assertEqual(self.registry.retired_archives, {older, original.archive})
        self.assertEqual(self.registry.archive_history, {"f" * 32: {separate}})
    def test_unlink_retires_orphaned_group_members(self):
        member, unrelated, original, older, separate = self.group_bindings()
        self.registry.results.pop(self.ref)
        self.registry.results[member] = replace(self.registry.results[member],
                                                members=tuple(sorted((self.ref, member))))
        unrelated_result = self.registry.results[unrelated]
        tx = SimpleNamespace(pending_intents=lambda: (), unlink=Mock())
        self.registry.transaction = lambda: nullcontext(tx)
        first = self.call("review-unlink")
        self.assertEqual(self.call("confirm-review", first["token"])["status"], "ok")
        tx.unlink.assert_called_once_with(self.game, self.clip, 1)
        self.assertNotIn(member, self.registry.results)
        self.assertIn(member, self.registry.sources)
        self.assertIs(self.registry.results[unrelated], unrelated_result)
        self.assertEqual(self.registry.retired_archives, {older, original.archive})
        self.assertEqual(self.call("confirm-review", first["token"])["error"], "invalid_token")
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
        self.assertEqual(self.call("delete-source", "/arbitrary/path")["error"], "invalid_token")
        self.assertEqual(self.call("review-recovery", "not-a-token")["error"], "untrusted_journal")
        self.assertEqual(self.call("review-delete", "unexpected")["error"], "invalid_token")
        self.service.begin.assert_not_called()

    def test_relink_revokes_only_target_and_cancels_all_tickets(self):
        other = self.game + "/" + "c" * 32
        old, new = self.source("old.mp4", 1), self.source("new.mp4", 2)
        self.registry.sources[self.ref] = old
        self.registry.sources[other] = self.source("other.mp4", 3)
        self.registry.attested = {self.ref: {"proof"}, other: {"other"}}
        self.registry.results[other] = object()
        first = self.call("review-delete")
        clip = {"path": old.path, "sha256": old.digest}
        with patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", return_value=new) as inspect:
            with self.storage.relink_guard(SimpleNamespace(_root_id=(1, 1)), self.game, self.clip, new.path, new.digest):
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
        old, new = self.source("old.mp4", 1), self.source("new.mp4", 2)
        self.registry.sources[self.ref] = old
        first = self.call("review-delete")
        clip = {"path": old.path, "sha256": old.digest}
        with patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", return_value=new) as inspect, \
             patch.object(VideoUseLeases, "hold", side_effect=StorageError("source_in_use")) as hold:
            with self.assertRaisesRegex(StorageError, "source_in_use"):
                with self.storage.relink_guard(SimpleNamespace(_root_id=(1, 1)), self.game, self.clip, new.path, new.digest):
                    self.fail("An active source must not be rebound")
        inspect.assert_called_once_with(new.path, new.digest)
        hold.assert_called_once_with(old)
        self.assertNotIn(self.ref, self.registry.sources)
        self.assertEqual(self.call("confirm-review", first["token"])["status"], "error")
        self.service.confirm.assert_called_once_with("inner1", False)

    def test_pending_recovery_prevents_relink_without_removing_other_bindings(self):
        other = self.game + "/" + "c" * 32
        old, new = self.source("old.mp4", 1), self.source("new.mp4", 2)
        self.registry.sources[self.ref] = old
        self.registry.sources[other] = self.source("other.mp4", 3)
        self.registry.transaction = lambda: nullcontext(SimpleNamespace(
            pending_intents=lambda: ((SimpleNamespace(reference_id=self.ref), "staged"),)))
        clip = {"path": old.path, "sha256": old.digest}
        with patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", return_value=new) as inspect:
            with self.assertRaisesRegex(StorageError, "recovery_required"):
                with self.storage.relink_guard(SimpleNamespace(_root_id=(1, 1)), self.game, self.clip, new.path, new.digest):
                    self.fail("An unfinished recovery must be resolved first")
        self.assertEqual([call.args for call in inspect.call_args_list], [(new.path, new.digest)] * 2)
        self.assertNotIn(self.ref, self.registry.sources)
        self.assertIn(other, self.registry.sources)

    def test_unbound_relink_inspects_only_the_explicit_new_path(self):
        other = self.game + "/" + "c" * 32
        self.registry.sources.pop(self.ref)
        self.registry.sources[other] = self.source("other.mp4", 3)
        new = self.source("new.mp4", 2)
        clip = {"path": self.source("untrusted.mp4", 4).path, "sha256": new.digest}
        with patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", return_value=new) as inspect, \
             patch.object(VideoUseLeases, "hold", return_value=nullcontext()) as hold:
            with self.storage.relink_guard(SimpleNamespace(_root_id=(1, 1)), self.game, self.clip, new.path, new.digest):
                self.assertNotIn(self.ref, self.registry.sources)
                clip["path"] = new.path
        self.assertEqual([call.args for call in inspect.call_args_list], [(new.path, new.digest)] * 3)
        hold.assert_called_once_with(new)
        self.assertIs(self.registry.sources[self.ref], new)
        self.assertIn(other, self.registry.sources)

    def test_invalid_new_source_never_enters_write_and_does_not_reauthorize(self):
        old, bad = self.source("old.mp4", 1), self.source("bad.mp4", 2)
        self.registry.sources[self.ref] = old
        clip = {"path": old.path, "sha256": old.digest}
        with patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", side_effect=StorageError("invalid_binding")) as inspect:
            with self.assertRaisesRegex(StorageError, "invalid_binding"):
                with self.storage.relink_guard(SimpleNamespace(_root_id=(1, 1)), self.game, self.clip, bad.path, old.digest):
                    self.fail("An invalid source must not reach the write")
        inspect.assert_called_once_with(bad.path, old.digest)
        self.assertNotIn(self.ref, self.registry.sources)

    def test_same_identity_with_changed_metadata_is_rejected(self):
        old = self.source("old.mp4", 1)
        selected = replace(old, path=self.source("moved.mp4", 1).path, size=old.size + 1)
        self.registry.sources[self.ref] = old
        clip = {"path": old.path, "sha256": old.digest}
        with patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", return_value=selected), \
             patch.object(VideoUseLeases, "hold") as hold:
            with self.assertRaisesRegex(StorageError, "registry_changed"):
                with self.storage.relink_guard(SimpleNamespace(_root_id=(1, 1)), self.game, self.clip, selected.path, selected.digest):
                    self.fail("Changed metadata cannot be rebound")
        hold.assert_not_called()
        self.assertNotIn(self.ref, self.registry.sources)

    def test_relink_release_failure_never_publishes_or_clears_conflict(self):
        old, new = self.source("old.mp4", 1), self.source("new.mp4", 2)
        self.registry.sources[self.ref] = old
        self.registry.attested[self.ref] = {"proof"}
        self.registry.results[self.ref] = object()
        clip = {"path": old.path, "sha256": old.digest}
        exits = []

        @contextmanager
        def failing_release(file):
            try:
                yield
            finally:
                self.assertNotIn(self.ref, self.registry.sources)
                exits.append(file.path)
                if file == new:
                    raise StorageError("usage_unverified")

        with patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", return_value=new), \
             patch.object(VideoUseLeases, "hold", side_effect=failing_release):
            with self.assertRaisesRegex(StorageError, "usage_unverified"):
                with self.storage.relink_guard(SimpleNamespace(_root_id=(1, 1)),
                                               self.game, self.clip, new.path, new.digest):
                    clip["path"] = new.path
            with self.assertRaisesRegex(StorageError, "relink_blocked"):
                with self.storage.relink_guard(SimpleNamespace(_root_id=(1, 1)),
                                               self.game, self.clip, new.path, new.digest):
                    self.fail("A failed release must not be retried")
        self.assertEqual(exits, [new.path, old.path])
        self.assertNotIn(self.ref, self.registry.sources)
        self.assertNotIn(self.ref, self.registry.attested)
        self.assertNotIn(self.ref, self.registry.results)

    def test_operation_release_failure_never_publishes_relink(self):
        old, new = self.source("old.mp4", 1), self.source("new.mp4", 2)
        self.registry.sources[self.ref] = old
        clip = {"path": old.path, "sha256": old.digest}

        @contextmanager
        def failed_operation(repository, game):
            yield
            raise StorageError("usage_unverified")

        with patch.object(self.storage, "_operation_lease", side_effect=failed_operation), \
             patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", return_value=new):
            with self.assertRaisesRegex(StorageError, "usage_unverified"):
                with self.storage.relink_guard(SimpleNamespace(_root_id=(1, 1)),
                                               self.game, self.clip, new.path, new.digest):
                    clip["path"] = new.path
            with self.assertRaisesRegex(StorageError, "relink_blocked"):
                with self.storage.relink_guard(SimpleNamespace(_root_id=(1, 1)),
                                               self.game, self.clip, new.path, new.digest):
                    self.fail("An uncertain release cannot be retried")
        self.assertNotIn(self.ref, self.registry.sources)

    def test_same_source_is_leased_only_once(self):
        source = self.source("clip.mp4", 1)
        self.registry.sources[self.ref] = source
        clip = {"path": source.path, "sha256": source.digest}
        with patch.object(self.storage, "_clip", return_value=(1, clip)), \
             patch.object(api, "inspect_source", return_value=source) as inspect, \
             patch.object(VideoUseLeases, "hold", return_value=nullcontext()) as hold:
            with self.storage.relink_guard(SimpleNamespace(_root_id=(1, 1)), self.game, self.clip, source.path, source.digest):
                pass
        hold.assert_called_once_with(source)
        self.assertEqual([call.args for call in inspect.call_args_list], [(source.path, source.digest)] * 3)

    def test_service_failure_does_not_grant_another_ticket(self):
        self.service.confirm.side_effect = StorageError("plan_changed")
        first = self.call("review-delete")
        self.assertEqual(self.call("confirm-review", first["token"])["error"], "plan_changed")
        self.assertEqual(self.call("confirm-review", first["token"])["error"], "invalid_token")
        self.assertIn(self.ref, self.registry.sources)



# OpenAI-Codex_VideoBatchBinding
# OpenAI-Codex_LeaseGameAM
class ClipReadWaitTests(unittest.TestCase):
    def setUp(self):
        self.storage = api.NativeVideoStorage()
        self.addCleanup(self.storage.close)

    def test_busy_read_succeeds_within_budget(self):
        from shadowplayer_worker.workspace.learning_workspace_store import WorkspaceBusy

        result = (7, {"id": "synthetic"})
        with patch.object(self.storage, "_clip", side_effect=[WorkspaceBusy(), result]) as read:
            with patch.object(api, "monotonic", side_effect=[0.1, 0.2]), patch.object(api, "sleep") as wait:
                self.assertEqual(self.storage._clip_for_use(None, "game", "clip", 1.0), result)
        self.assertEqual(read.call_count, 2)
        wait.assert_called_once_with(0.025)

    def test_busy_read_times_out_without_retrying(self):
        from shadowplayer_worker.workspace.learning_workspace_store import WorkspaceBusy

        with patch.object(self.storage, "_clip", side_effect=WorkspaceBusy()) as read:
            with patch.object(api, "monotonic", return_value=1.0), patch.object(api, "sleep") as wait:
                with self.assertRaisesRegex(StorageError, "registry_busy"):
                    self.storage._clip_for_use(None, "game", "clip", 1.0)
        read.assert_called_once()
        wait.assert_not_called()

    def test_nonbusy_conflict_is_never_retried(self):
        from shadowplayer_worker.workspace.learning_workspace import WorkspaceConflict

        with patch.object(self.storage, "_clip", side_effect=WorkspaceConflict()) as read:
            with patch.object(api, "sleep") as wait:
                with self.assertRaises(WorkspaceConflict):
                    self.storage._clip_for_use(None, "game", "clip", 1.0)
        read.assert_called_once()
        wait.assert_not_called()

    def test_frozen_clock_still_bounds_attempts(self):
        from shadowplayer_worker.workspace.learning_workspace_store import WorkspaceBusy

        with patch.object(self.storage, "_clip", side_effect=WorkspaceBusy()) as read:
            with patch.object(api, "monotonic", return_value=0.0), patch.object(api, "sleep") as wait:
                with self.assertRaisesRegex(StorageError, "registry_busy"):
                    self.storage._clip_for_use(None, "game", "clip", 1.0)
        self.assertEqual(read.call_count, 31)
        self.assertEqual(wait.call_count, 30)

class VideoBatchBindingTests(unittest.TestCase):
    def setUp(self):
        from contextlib import contextmanager
        from copy import deepcopy
        from shadowplayer_worker.app import native_video_batch
        from shadowplayer_worker.workspace.video_storage import FileEvidence

        self.deepcopy = deepcopy
        self.game = "a" * 32
        self.storage = api.NativeVideoStorage(use_leases=VideoUseLeases())
        self.addCleanup(self.storage.close)
        self.registry = SimpleNamespace(sources={}, attested={}, results={}, close=Mock())
        self.registry.transaction = lambda: nullcontext(SimpleNamespace(pending_intents=lambda: (), get_intent=lambda _: None))
        self.repo = SimpleNamespace(_root_id=(1, 1), revision=0, value=None, writes=0, fail_read=False)

        def read(game, domain):
            self.assertEqual((game, domain), (self.game, "video"))
            if self.repo.fail_read:
                raise OSError("synthetic_read_failure")
            return self.repo.revision, deepcopy(self.repo.value)

        self.repo.read = read
        self.lease_active = False

        @contextmanager
        def verify(payload, *, start_ms, end_ms, existing, use_leases, single=False):
            self.assertIs(use_leases, self.storage.use_leases)
            self.assertFalse(self.lease_active)
            files = tuple(FileEvidence(c["path"], 1, i + 1, 20, c["clip_sha256"],
                                       1, True, False, "posix")
                          for i, c in enumerate(payload["clips"]))
            self.lease_active = True
            try:
                yield files
            finally:
                self.lease_active = False

        for item in (
            patch.object(self.storage, "_registry", return_value=(self.registry, ("root",))),
            patch.object(native_video_batch, "checked_batch", side_effect=verify),
        ):
            item.start()
            self.addCleanup(item.stop)

    def rows(self, count):
        return [{"id": f"{i + 1:032x}", "path": f"/synthetic/{i + 1}.mp4",
                 "sha256": f"{i + 1:064x}", "start": 0, "end": 1000, "masks": [], "area": None}
                for i in range(count)]

    def checked(self, rows, **overrides):
        args = dict(repository=self.repo, game=self.game, expected_revision=0, start_ms=0,
                    end_ms=1000, existing=[], single=len(rows) == 1)
        args.update(overrides)
        payload = {"clips": [{"path": r["path"], "clip_sha256": r["sha256"]} for r in rows]}
        return self.storage.checked_batch(payload, **args)

    def write(self, rows):
        from shadowplayer_worker.app.native_video import _empty

        self.assertTrue(self.lease_active)
        self.repo.writes += 1
        value = self.deepcopy(self.repo.value) if self.repo.value is not None else _empty()
        value["clips"].extend(self.deepcopy(rows))
        self.repo.value, self.repo.revision = value, self.repo.revision + 1

    def test_single_and_batch_publish_only_after_readback(self):
        for count in (1, 3):
            with self.subTest(count=count):
                self.repo.revision, self.repo.value, self.repo.writes = 0, None, 0
                self.registry.sources.clear()
                rows = self.rows(count)
                with self.checked(rows) as files:
                    with self.storage.bind_checked_batch(self.repo, self.game, 0, rows, files):
                        self.assertEqual(self.registry.sources, {})
                        self.write(rows)
                    self.assertTrue(self.lease_active)
                    self.assertEqual(set(self.registry.sources), {self.game + "/" + r["id"] for r in rows})
                self.assertFalse(self.lease_active)
                self.assertEqual(self.repo.writes, 1)
                self.assertEqual(self.repo.revision, 1)

    def test_forged_replayed_and_cross_game_proofs_are_rejected(self):
        rows = self.rows(2)
        with self.checked(rows) as files:
            forged = tuple(list(files))
            for game, proof in ((self.game, forged), ("b" * 32, files)):
                with self.assertRaisesRegex(StorageError, "invalid_binding"):
                    with self.storage.bind_checked_batch(self.repo, game, 0, rows, proof):
                        self.fail("Unissued proof")
            with self.storage.bind_checked_batch(self.repo, self.game, 0, rows, files):
                self.write(rows)
            with self.assertRaisesRegex(StorageError, "invalid_binding"):
                with self.storage.bind_checked_batch(self.repo, self.game, 0, rows, files):
                    self.fail("Replayed proof")
        with self.assertRaisesRegex(StorageError, "invalid_binding"):
            with self.storage.bind_checked_batch(self.repo, self.game, 0, rows, files):
                self.fail("Expired proof")

    def test_preflight_rejects_changed_rows_revision_and_pending_recovery(self):
        rows = self.rows(2)
        self.repo.revision = True
        with self.assertRaises(StorageError):
            with self.checked(rows):
                self.fail("Invalid revision")
        self.repo.revision = 0
        with self.checked(rows) as files:
            with self.assertRaisesRegex(StorageError, "invalid_binding"):
                with self.storage.bind_checked_batch(self.repo, self.game, 0,
                                                     [dict(rows[0], area={}), rows[1]], files):
                    self.fail("Invalid row")
        self.registry.transaction = lambda: nullcontext(SimpleNamespace(
            pending_intents=lambda: ((SimpleNamespace(reference_id=self.game + "/" + rows[0]["id"]), "staged"),)))
        with self.checked(rows) as files:
            with self.assertRaisesRegex(StorageError, "recovery_required"):
                with self.storage.bind_checked_batch(self.repo, self.game, 0, rows, files):
                    self.fail("Pending recovery")
        self.assertEqual((self.repo.writes, self.registry.sources), (0, {}))

    def test_commit_failure_and_failed_readback_publish_nothing(self):
        rows = self.rows(2)
        from shadowplayer_worker.workspace.video_storage import FileEvidence
        old = FileEvidence("/synthetic/other.mp4", 1, 9, 20, "f" * 64, 1, True, False, "posix")
        self.registry.sources["other"] = old
        with self.checked(rows) as files:
            with self.assertRaisesRegex(StorageError, "commit_unknown"):
                with self.storage.bind_checked_batch(self.repo, self.game, 0, rows, files):
                    raise OSError("synthetic_write_failure")
        self.assertEqual(self.registry.sources, {"other": old})
        with self.checked(rows) as files:
            with self.assertRaisesRegex(StorageError, "commit_unknown"):
                with self.storage.bind_checked_batch(self.repo, self.game, 0, rows, files):
                    self.write(rows)
                    self.repo.fail_read = True
        self.assertEqual(self.registry.sources, {"other": old})
        self.assertEqual(self.repo.writes, 1)
        self.assertFalse(self.lease_active)

    def test_readback_must_match_all_rows_and_revision(self):
        rows = self.rows(2)
        with self.checked(rows) as files:
            with self.assertRaisesRegex(StorageError, "commit_unknown"):
                with self.storage.bind_checked_batch(self.repo, self.game, 0, rows, files):
                    self.write(rows)
                    self.repo.value["clips"].pop()
        self.assertEqual(self.registry.sources, {})
        self.assertEqual(self.repo.writes, 1)

    def test_lease_conflict_and_revision_change_never_write(self):
        from shadowplayer_worker.app import native_video_batch

        rows = self.rows(2)
        with patch.object(native_video_batch, "checked_batch", side_effect=ValueError("invalid_batch")):
            with self.assertRaisesRegex(StorageError, "invalid_binding"):
                with self.checked(rows):
                    self.fail("A conflicting lease cannot issue a proof")
        with self.checked(rows) as files:
            self.repo.revision = 1
            from shadowplayer_worker.app.native_video import _empty
            self.repo.value = _empty()
            with self.assertRaises(StorageError):
                with self.storage.bind_checked_batch(self.repo, self.game, 0, rows, files):
                    self.fail("A changed revision cannot enter the write")
        self.assertEqual((self.repo.writes, self.registry.sources), (0, {}))



    def test_lease_release_failure_revokes_new_bindings_without_retry(self):
        from contextlib import contextmanager
        from shadowplayer_worker.app import native_video_batch
        from shadowplayer_worker.workspace.video_storage import FileEvidence

        rows = self.rows(1)

        @contextmanager
        def failing_release(*args, **kwargs):
            row = rows[0]
            self.assertFalse(self.lease_active)
            self.lease_active = True
            try:
                yield (FileEvidence(row["path"], 1, 1, 20, row["sha256"], 1, True, False, "posix"),)
            finally:
                self.lease_active = False
            raise OSError("synthetic_release_failure")

        with patch.object(native_video_batch, "checked_batch", side_effect=failing_release):
            with self.assertRaisesRegex(StorageError, "commit_unknown"):
                with self.checked(rows) as files:
                    with self.storage.bind_checked_batch(self.repo, self.game, 0, rows, files):
                        self.write(rows)
        self.assertEqual((self.repo.writes, self.registry.sources), (1, {}))
        self.assertFalse(self.lease_active)

    def test_validation_failure_does_not_write_or_publish(self):
        from shadowplayer_worker.app import native_video_batch

        rows = self.rows(2)
        for code in ("source_in_use", "usage_unverified"):
            with self.subTest(code=code):
                with patch.object(native_video_batch, "checked_batch", side_effect=StorageError(code)):
                    with self.assertRaisesRegex(StorageError, "^" + code + "$"):
                        with self.checked(rows):
                            self.fail("Unverified leases cannot authorize a write")
                self.assertEqual((self.repo.writes, self.registry.sources), (0, {}))

    def test_revoke_during_validation_cannot_issue_a_proof(self):
        rows = self.rows(1)
        with self.checked(rows) as files:
            self.storage.revoke()
            with self.assertRaisesRegex(StorageError, "invalid_binding"):
                with self.storage.bind_checked_batch(self.repo, self.game, 0, rows, files):
                    self.fail("Revoked proof")
        self.assertEqual((self.repo.writes, self.registry.sources), (0, {}))



# OpenAI-Codex_ParallelReadAL
def _parallel_start_child(connection, start, release, root, game, clip, path, digest):
    """Hold one synthetic source until the parent releases both readers."""
    from shadowplayer_worker.workspace.learning_workspace import WorkspaceConflict
    from shadowplayer_worker.workspace.learning_workspace_store import WorkspaceBusy
    from shadowplayer_worker.workspace.studio_repository import StudioRepository

    class SyntheticExit(Exception):
        pass

    storage = None
    stage = "initialize"
    try:
        storage = api.NativeVideoStorage(use_leases=VideoUseLeases())
        root = Path(root)
        repo = StudioRepository(root, registered_roots=(root,))
        stage = "bind"
        reply = storage.bind_source(repo, game, clip, path, digest)
        if reply["status"] != "ok":
            raise StorageError(reply["error"])
        connection.send("ready")
        stage = "start"
        if not start.wait(20):
            raise TimeoutError()
        try:
            with ExitStack() as active:
                stage = "setup"
                active.enter_context(storage.use(repo, game, clip))

                stage = "holding"
                connection.send("holding")
                if not release.wait(20):
                    raise TimeoutError()
                stage = "release"
                raise SyntheticExit()
        except SyntheticExit:
            pass
        stage = "close"
        storage.close()
        storage = None
        connection.send("released")
    except Exception as exc:
        # Never send exception text, source paths or arbitrary error codes.
        allowed = {"registry_busy", "registry_changed", "source_in_use",
                   "source_not_bound", "usage_unverified", "invalid_binding",
                   "incomplete_registry", "verification_failed", "unknown_reference"}
        if isinstance(exc, StorageError) and exc.code in allowed:
            code = exc.code
        elif isinstance(exc, WorkspaceBusy):
            code = "workspace_busy"
        elif isinstance(exc, WorkspaceConflict):
            code = "workspace_conflict"
        elif isinstance(exc, TimeoutError):
            code = "timeout"
        else:
            code = "unexpected"
        try:
            connection.send(("failed", stage, code))
        except (OSError, EOFError):
            pass
        if storage is not None:
            try:
                storage.close()
            except Exception:
                pass
        raise SystemExit(1) from None
    finally:
        connection.close()

def _parallel_read_child(connection, root, game, clips, paths, digests, copy):
    """Exercise only the explicitly supplied hosted synthetic repository."""
    from shadowplayer_worker.workspace.studio_repository import StudioRepository

    storage = api.NativeVideoStorage(use_leases=VideoUseLeases())
    try:
        root = Path(root)
        repo = StudioRepository(root, registered_roots=(root,))
        for clip, path, digest in zip(clips, paths, digests):
            reply = storage.bind_source(repo, game, clip, path, digest)
            if reply["status"] != "ok":
                raise AssertionError("Synthetic binding failed")
        connection.send("ready")
        if not connection.poll(20) or connection.recv() != "go":
            raise AssertionError("Missing synthetic start")
        with storage.use(repo, game, clips[1]):
            pass
        try:
            with storage.use(repo, game, clips[0]):
                raise AssertionError("The same source must remain exclusive")
        except StorageError as error:
            same = error.code
        try:
            with storage.relink_guard(repo, game, clips[0], copy, digests[0]):
                raise AssertionError("Relink must not overlap a reader")
        except StorageError as error:
            blocked = error.code
        connection.send(("parallel", same, blocked))
        if not connection.poll(20) or connection.recv() != "after":
            raise AssertionError("Missing synthetic release")
        storage.revoke()
        if storage.bind_source(repo, game, clips[0], paths[0], digests[0])["status"] != "ok":
            raise AssertionError("Explicit synthetic binding failed")
        revision, state = repo.read(game, "video")
        with storage.relink_guard(repo, game, clips[0], copy, digests[0]):
            state["clips"][0]["path"] = copy
            state["clips"][0]["area"] = None
            repo.write(game, "video", revision, state, "Synthetic relink")
        with storage.use(repo, game, clips[0]):
            pass
        connection.send("relinked")
    finally:
        storage.close()
        connection.close()


_HOSTED_INVENTORY = (os.environ.get("GITHUB_ACTIONS") == "true"
                     and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
                     and os.environ.get("RUNNER_OS") in ("Windows", "Linux"))


@unittest.skipUnless(_HOSTED_INVENTORY, "synthetic file checks require hosted CI")
class ReferenceInventoryTests(unittest.TestCase):
    def setUp(self):
        from shadowplayer_worker.app import native_video
        from shadowplayer_worker.workspace.studio_repository import StudioRepository

        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve(strict=True)
        self.repo = StudioRepository(self.root, registered_roots=(self.root,))
        self.storage = api.NativeVideoStorage(use_leases=VideoUseLeases())
        self.addCleanup(self.storage.close)
        self.games, self.clips, self.paths, self.digests = [], [], [], []
        for index in range(3):
            game = self.repo.create_game("Synthetic " + str(index))
            clip = uuid4().hex
            path = self.root / ("clip" + str(index) + ".mp4")
            data = b"\x00\x00\x00\x18ftypisom" + (b"same" if index != 1 else b"other")
            path.write_bytes(data)
            digest = sha256(data).hexdigest()
            state = native_video._empty()
            state["clips"] = [{"id": clip, "sha256": digest, "path": str(path),
                               "start": 0, "end": 1000, "masks": [], "area": None}]
            self.repo.write(game, "video", 0, state, "Synthetic")
            self.assertEqual(self.storage.bind_source(self.repo, game, clip, str(path), digest)["status"], "ok")
            self.games.append(game)
            self.clips.append(clip)
            self.paths.append(path)
            self.digests.append(digest)
        self.storage.revoke()
        self.assertEqual(self.storage.bind_source(self.repo, self.games[1], self.clips[1],
                         str(self.paths[1]), self.digests[1])["status"], "ok")

    def info(self):
        return self.storage.handle("info", repository=self.repo, game_id=self.games[1],
                                   clip_id=self.clips[1])["info"]

    def check(self, index, *, path=None, revision=1):
        return self.storage.check_reference(self.repo, self.games[1], self.clips[1],
                    str(self.paths[index]) if path is None else path, expected_revision=revision)

    def test_only_selected_file_is_opened_and_never_becomes_a_capability(self):
        from shadowplayer_worker.workspace import video_registry as registry_api

        self.assertEqual((self.info()["reference_pending"], self.info()["shared_references"]), (2, None))
        before = [self.repo.read(game, "video") for game in self.games]
        with patch.object(registry_api, "_open_verified", wraps=registry_api._open_verified) as opened:
            self.check(0)
            self.assertTrue(opened.call_args_list)
            self.assertTrue(all(call.args[0].path == str(self.paths[0]) for call in opened.call_args_list))
        self.assertEqual((self.info()["reference_pending"], self.info()["shared_references"]), (1, None))
        self.check(2)
        self.assertEqual((self.info()["reference_pending"], self.info()["shared_references"]), (0, 1))
        registry, _ = self.storage._registry(self.repo)
        self.assertEqual(set(registry.sources), {self.games[1] + "/" + self.clips[1]})
        with patch.object(registry_api, "_open_verified", side_effect=AssertionError("unselected file")):
            with registry.transaction() as tx:
                self.assertEqual(len(tx.snapshot().entries), 3)
        self.assertEqual([self.repo.read(game, "video") for game in self.games], before)
        with self.assertRaisesRegex(StorageError, "source_not_bound"):
            with self.storage.use(self.repo, self.games[0], self.clips[0]):
                self.fail("Inventory must not grant decoding")
        self.assertEqual(registry.inventory, {})
        self.assertEqual(self.info()["reference_pending"], 2)
        self.check(0)
        self.storage.revoke()
        self.assertEqual(registry.inventory, {})

    def test_invalid_busy_replaced_and_hardlinked_files_fail_closed(self):
        with patch.object(api, "inspect_source", side_effect=AssertionError("unselected file")):
            for args in ({"path": str(self.root / "unregistered.mp4")}, {"path": str(self.paths[1])},
                         {"revision": True}, {"revision": 2}, {"path": str(self.root / "*.mp4")}):
                with self.subTest(args=args), self.assertRaises(StorageError):
                    self.check(0, **args)
            with self.storage.use(self.repo, self.games[1], self.clips[1]):
                with self.assertRaisesRegex(StorageError, "source_in_use"):
                    self.check(0)
        alias = self.root / "alias.mp4"
        os.link(self.paths[0], alias)
        with self.assertRaises(StorageError):
            self.check(0)
        self.assertEqual(self.info()["reference_pending"], 2)
        self.assertIsNone(self.info()["shared_references"])

    def test_duplicate_check_never_opens_an_already_verified_path(self):
        self.check(0)
        self.assertEqual(self.info()["reference_pending"], 1)
        with patch.object(api, "inspect_source", side_effect=AssertionError("no pending file")):
            with self.assertRaisesRegex(StorageError, "invalid_binding"):
                self.check(0)
            with self.assertRaisesRegex(StorageError, "invalid_binding"):
                self.check(1)
        self.assertEqual(self.info()["reference_pending"], 1)
        with self.assertRaises(TypeError):
            self.storage.check_reference(self.repo, self.games[1], self.clips[1],
                                         str(self.paths[0]), self.digests[0], expected_revision=1)

    def test_failed_recheck_discards_stale_inventory_without_writing(self):
        self.check(0)
        self.assertEqual(self.info()["reference_pending"], 1)
        revision, state = self.repo.read(self.games[0], "video")
        state["clips"][0]["end"] = 999
        self.repo.write(self.games[0], "video", revision, state, "Synthetic change")
        before = self.repo.read(self.games[0], "video")
        self.paths[0].write_bytes(b"\x00\x00\x00\x18ftypisom" + b"replacement")
        with self.assertRaises(StorageError):
            self.check(0)
        self.assertEqual(self.info()["reference_pending"], 2)
        self.assertEqual(self.repo.read(self.games[0], "video"), before)

    def test_clear_inventory_preserves_genuine_sources_and_active_lease(self):
        self.check(0)
        registry, _ = self.storage._registry(self.repo)
        sources = dict(registry.sources)
        with self.storage.use(self.repo, self.games[1], self.clips[1]):
            self.assertEqual(self.storage._active_uses, 1)
            self.storage.clear_reference_checks()
            self.assertEqual(registry.inventory, {})
            self.assertEqual(registry.sources, sources)
            self.assertEqual(self.storage._active_uses, 1)
            with self.assertRaisesRegex(StorageError, "source_in_use"):
                self.check(2)
        self.assertEqual(self.storage._active_uses, 0)
        self.assertEqual(self.info()["reference_pending"], 2)
        self.storage.clear_reference_checks()
        self.assertEqual(registry.sources, sources)

    def test_conflicting_registered_digest_never_opens_a_file(self):
        from shadowplayer_worker.app import native_video

        game, clip = self.repo.create_game("Conflict"), uuid4().hex
        state = native_video._empty()
        state["clips"] = [{"id": clip, "sha256": "0" * 64, "path": str(self.paths[0]),
                           "start": 0, "end": 1000, "masks": [], "area": None}]
        self.repo.write(game, "video", 0, state, "Synthetic")
        with patch.object(api, "inspect_source", side_effect=AssertionError("conflicting metadata")):
            with self.assertRaises(StorageError):
                self.check(0)
        self.assertEqual(self.info()["reference_pending"], -1)

    def test_selected_inventory_reference_reports_shared_without_granting_access(self):
        from shadowplayer_worker.app import native_video

        revision, state = self.repo.read(self.games[1], "video")
        clip = uuid4().hex
        state["clips"].append({"id": clip, "sha256": self.digests[0], "path": str(self.paths[0]),
                               "start": 0, "end": 1000, "masks": [], "area": None})
        native_video._state(state)
        revision = self.repo.write(self.games[1], "video", revision, state, "Synthetic shared reference")

        # An unverified other path keeps the count unknown.
        self.check(0, revision=revision)
        selected = self.storage.handle("info", repository=self.repo, game_id=self.games[1], clip_id=clip)["info"]
        self.assertEqual(selected["reference_pending"], 1)
        self.assertIsNone(selected["shared_references"])
        self.check(2, revision=revision)
        selected = self.storage.handle("info", repository=self.repo, game_id=self.games[1], clip_id=clip)["info"]
        self.assertEqual((selected["reference_pending"], selected["shared_references"]), (0, 2))
        self.assertFalse(selected["bound"])
        self.assertFalse(selected["result_ready"])
        self.assertIsNone(selected["bytes"])
        with self.assertRaisesRegex(StorageError, "source_not_bound"):
            with self.storage.use(self.repo, self.games[1], clip):
                self.fail("Inventory must not authorize decoding")
        denied = self.storage.handle("review-delete", repository=self.repo, game_id=self.games[1], clip_id=clip)
        self.assertNotEqual(denied["status"], "confirm")
        self.assertEqual(self.repo.read(self.games[1], "video"), (revision, state))

    def test_shared_path_remains_shared_and_is_not_bound_by_inventory(self):
        from shadowplayer_worker.app import native_video

        game, clip = self.repo.create_game("Shared"), uuid4().hex
        state = native_video._empty()
        state["clips"] = [{"id": clip, "sha256": self.digests[1], "path": str(self.paths[1]),
                           "start": 0, "end": 1000, "masks": [], "area": None}]
        self.repo.write(game, "video", 0, state, "Synthetic")
        self.check(0)
        self.check(2)
        self.assertIsNone(self.info()["shared_references"])
        # The new peer also requires an explicit check of its registered path.
        self.check(1)
        self.assertEqual(self.info()["shared_references"], 2)
        registry, _ = self.storage._registry(self.repo)
        self.assertNotIn(game + "/" + clip, registry.sources)


    def test_complete_inventory_is_game_scoped_and_counts_physical_references(self):
        from shadowplayer_worker.app import native_video
        from shadowplayer_worker.workspace import video_registry as registry_api

        revision, state = self.repo.read(self.games[1], "video")
        shared, distinct = uuid4().hex, uuid4().hex
        for clip, index in ((shared, 1), (distinct, 0)):
            state["clips"].append({"id": clip, "sha256": self.digests[index],
                                   "path": str(self.paths[index]), "start": 0, "end": 1000,
                                   "masks": [], "area": None})
        native_video._state(state)
        revision = self.repo.write(self.games[1], "video", revision, state, "Synthetic inventory")
        self.assertNotIn("clip_inventory", self.info())
        self.check(0, revision=revision)
        self.check(2, revision=revision)
        self.check(1, revision=revision)
        before = [self.repo.read(game, "video") for game in self.games]
        with patch.object(api, "inspect_source", side_effect=AssertionError("media opened")), \
                patch.object(registry_api, "_open_verified", side_effect=AssertionError("media opened")):
            info = self.info()
        inventory = info["clip_inventory"]
        self.assertEqual(set(inventory), {self.clips[1], shared, distinct})
        for clip, index, references in ((self.clips[1], 1, 2), (shared, 1, 2), (distinct, 0, 2)):
            self.assertEqual(inventory[clip], {"path": str(self.paths[index]), "sha256": self.digests[index],
                                               "bytes": self.paths[index].stat().st_size,
                                               "shared_references": references})
        self.assertNotIn(self.clips[0], inventory)
        self.assertNotIn(self.clips[2], inventory)
        self.assertEqual([self.repo.read(game, "video") for game in self.games], before)
        registry, _ = self.storage._registry(self.repo)
        self.assertEqual(set(registry.sources), {self.games[1] + "/" + self.clips[1]})

    def test_inventory_omitted_for_stale_conflicting_and_recovery_state(self):
        from shadowplayer_worker.app import native_video
        from shadowplayer_worker.workspace import video_registry as registry_api

        self.check(0)
        self.check(2)
        self.assertIn("clip_inventory", self.info())
        # A failure after projection must discard the entire optional inventory.
        with patch.object(api, "_clip_inventory", return_value={"synthetic": {}}), \
                patch.object(api, "_identity", side_effect=ValueError("unverified")):
            failed = self.info()
        self.assertEqual(failed["reference_pending"], -1)
        self.assertNotIn("clip_inventory", failed)
        revision, state = self.repo.read(self.games[0], "video")
        state["clips"][0]["end"] = 999
        self.repo.write(self.games[0], "video", revision, state, "Synthetic change")
        self.assertNotIn("clip_inventory", self.info())
        revision, state = self.repo.read(self.games[0], "video")
        state["clips"][0]["path"] = str(self.paths[1])
        state["clips"][0]["sha256"] = "0" * 64
        native_video._state(state)
        self.repo.write(self.games[0], "video", revision, state, "Synthetic conflict")
        info = self.info()
        self.assertEqual(info["reference_pending"], -1)
        self.assertNotIn("clip_inventory", info)
        with patch.object(registry_api._Transaction, "pending_intents",
                          return_value=((SimpleNamespace(reference_id="other"), "prepared"),)):
            info = self.info()
        self.assertEqual(info["reference_pending"], -1)
        self.assertNotIn("clip_inventory", info)

    def test_inventory_counts_other_roots_without_disclosing_their_rows(self):
        from shadowplayer_worker.app import native_video
        from shadowplayer_worker.workspace.studio_repository import StudioRepository

        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        other = Path(temp.name).resolve(strict=True)
        roots = (self.root, other)
        repo = StudioRepository(self.root, registered_roots=roots)
        other_repo = StudioRepository(other, registered_roots=roots)
        game = other_repo.create_game("Other synthetic game")
        shared, private = uuid4().hex, uuid4().hex
        path = other / "private.mp4"
        data = b"\x00\x00\x00\x18ftypisom" + b"private"
        path.write_bytes(data)
        digest = sha256(data).hexdigest()
        state = native_video._empty()
        state["clips"] = [
            {"id": shared, "sha256": self.digests[1], "path": str(self.paths[1]),
             "start": 0, "end": 1000, "masks": [], "area": None},
            {"id": private, "sha256": digest, "path": str(path),
             "start": 0, "end": 1000, "masks": [], "area": None},
        ]
        other_repo.write(game, "video", 0, state, "Synthetic other root")
        for target_repo, target_game, clip, file, expected in (
            (repo, self.games[1], self.clips[1], self.paths[1], self.digests[1]),
            (other_repo, game, shared, self.paths[1], self.digests[1]),
            (other_repo, game, private, path, digest),
        ):
            self.assertEqual(self.storage.bind_source(target_repo, target_game, clip, str(file), expected)["status"], "ok")
        for index in (0, 2):
            self.storage.check_reference(repo, self.games[1], self.clips[1], str(self.paths[index]), expected_revision=1)
        info = self.storage.handle("info", repository=repo, game_id=self.games[1], clip_id=self.clips[1])["info"]
        self.assertEqual(set(info["clip_inventory"]), {self.clips[1]})
        self.assertEqual(info["clip_inventory"][self.clips[1]]["shared_references"], 2)
        self.assertNotIn(str(path), repr(info["clip_inventory"]))
        self.assertNotIn(private, repr(info["clip_inventory"]))

    def _write_relink(self, path):
        game, clip = self.games[1], self.clips[1]
        revision, state = self.repo.read(game, "video")
        with self.storage.relink_guard(self.repo, game, clip, str(path), self.digests[1]):
            state["clips"][0]["path"] = str(path)
            self.repo.write(game, "video", revision, state, "Synthetic relink")

    def test_renamed_source_relinks_once_without_reopening_old_path(self):
        original = self.paths[1]
        moved = self.root / "moved.mp4"
        content = original.read_bytes()
        original.rename(moved)
        with patch.object(self.storage._use_leases, "hold", wraps=self.storage._use_leases.hold) as hold:
            self._write_relink(moved)
        self.assertEqual([call.args[0].path for call in hold.call_args_list], [str(moved)])
        self.assertFalse(original.exists())
        self.assertEqual(moved.read_bytes(), content)
        registry, _ = self.storage._registry(self.repo)
        ref = self.games[1] + "/" + self.clips[1]
        self.assertEqual(registry.sources[ref].path, str(moved))
        self.assertNotIn(ref, registry.attested)
        self.assertNotIn(ref, registry.results)
        with self.storage.use(self.repo, self.games[1], self.clips[1]):
            pass

    def test_moved_source_in_use_or_wrong_digest_cannot_rebind(self):
        original = self.paths[1]
        moved = self.root / "moved.mp4"
        content = original.read_bytes()
        original.rename(moved)
        selected = api.inspect_source(str(moved), self.digests[1])
        registry, _ = self.storage._registry(self.repo)
        ref = self.games[1] + "/" + self.clips[1]
        before = self.repo.read(self.games[1], "video")
        with self.storage._use_leases.hold(selected):
            with self.assertRaisesRegex(StorageError, "source_in_use"):
                self._write_relink(moved)
        self.assertNotIn(ref, registry.sources)
        self.assertEqual(self.repo.read(self.games[1], "video"), before)
        with self.assertRaisesRegex(StorageError, "relink_blocked"):
            self._write_relink(moved)
        self.storage.revoke()
        moved.write_bytes(content + b"changed")
        with self.assertRaisesRegex(StorageError, "file_identity"):
            self._write_relink(moved)
        self.assertNotIn(ref, registry.sources)
        self.assertEqual(self.repo.read(self.games[1], "video"), before)
        self.assertEqual(moved.read_bytes(), content + b"changed")

    def test_equal_content_distinct_files_require_both_leases(self):
        original = self.paths[1]
        copy = self.root / "copy.mp4"
        copy.write_bytes(original.read_bytes())
        with patch.object(self.storage._use_leases, "hold", wraps=self.storage._use_leases.hold) as hold:
            self._write_relink(copy)
        self.assertEqual([call.args[0].path for call in hold.call_args_list], [str(original), str(copy)])
        self.assertEqual(original.read_bytes(), copy.read_bytes())

    def test_distinct_copy_cannot_bypass_a_failed_old_lease(self):
        game, clip = self.games[1], self.clips[1]
        original = self.paths[1]
        copy = self.root / "copy.mp4"
        copy.write_bytes(original.read_bytes())
        old = api.inspect_source(str(original), self.digests[1])
        new = api.inspect_source(str(copy), self.digests[1])
        self.assertNotEqual(api._identity(old), api._identity(new))
        self.assertEqual(self.storage.bind_source(
            self.repo, self.games[0], self.clips[0], str(self.paths[0]), self.digests[0])["status"], "ok")
        registry, _ = self.storage._registry(self.repo)
        ref, other = game + "/" + clip, self.games[0] + "/" + self.clips[0]
        before = self.repo.read(game, "video")
        with self.storage._use_leases.hold(old):
            with self.assertRaisesRegex(StorageError, "source_in_use"):
                self._write_relink(copy)
        self.assertNotIn(ref, registry.sources)
        self.assertNotIn(ref, registry.attested)
        self.assertNotIn(ref, registry.results)
        self.assertIn(other, registry.sources)
        with patch.object(api, "inspect_source", side_effect=AssertionError("blocked path opened")):
            with self.assertRaisesRegex(StorageError, "relink_blocked"):
                self._write_relink(copy)
            denied = self.storage.bind_source(self.repo, game, clip, str(original), self.digests[1])
            self.assertEqual((denied["status"], denied["error"]), ("error", "relink_blocked"))
        self.assertEqual(self.repo.read(game, "video"), before)
        self.assertEqual(original.read_bytes(), copy.read_bytes())
        self.storage.revoke()
        self._write_relink(copy)
        self.assertEqual(registry.sources[ref].path, str(copy))
        self.assertNotIn(ref, registry.attested)
        self.assertNotIn(ref, registry.results)
        with self.storage.use(self.repo, game, clip):
            pass

    def test_distinct_moved_source_requires_full_revocation(self):
        original = self.paths[1]
        moved = self.root / "moved-original.mp4"
        copy = self.root / "copy.mp4"
        copy.write_bytes(original.read_bytes())
        old = api.inspect_source(str(original), self.digests[1])
        new = api.inspect_source(str(copy), self.digests[1])
        self.assertNotEqual(api._identity(old), api._identity(new))
        original.rename(moved)
        game, clip = self.games[1], self.clips[1]
        before = self.repo.read(game, "video")
        registry, _ = self.storage._registry(self.repo)
        ref = game + "/" + clip
        with self.assertRaises((OSError, StorageError)):
            self._write_relink(copy)
        with self.assertRaisesRegex(StorageError, "relink_blocked"):
            self._write_relink(copy)
        self.assertNotIn(ref, registry.sources)
        self.assertEqual(self.repo.read(game, "video"), before)
        self.assertEqual(moved.read_bytes(), copy.read_bytes())
        self.storage.revoke()
        self._write_relink(copy)
        self.assertEqual(registry.sources[ref].path, str(copy))
        self.assertNotIn(ref, registry.attested)
        self.assertNotIn(ref, registry.results)

# OpenAI-Codex_LeaseGameAM
    def test_cross_root_reader_blocks_both_delete_confirmations(self):
        """A separately authorized process retains the physical source lease."""
        import multiprocessing
        from shadowplayer_worker.app import native_video
        from shadowplayer_worker.learning.video_learning import FeatureEvidence, Frame
        from shadowplayer_worker.workspace.studio_repository import StudioRepository
        from shadowplayer_worker.workspace.video_evidence import (
            AuthorizedScope, Evidence, EvidenceBook, InputLink, Proposal,
        )

        game, clip = self.games[1], self.clips[1]
        source, digest = self.paths[1], self.digests[1]
        revision, _ = self.repo.read(game, "video")
        state = native_video._empty()
        scope = AuthorizedScope("scope", clip, "authorization", 0, 1000, (0, 0, 20, 20))
        book = EvidenceBook()
        book.add_scope(scope)
        for index, at in enumerate((100, 200)):
            evidence_id = "e" + str(index)
            book.add_evidence(Evidence(evidence_id, scope.id, at, at + 1))
            proposal = Proposal("p" + str(index), evidence_id, "manual", InputLink("jump", None, at))
            book.add_proposal(proposal)
            book.review(proposal.id, "local_user", "confirm", at)
            feature = FeatureEvidence(evidence_id, clip, digest, scope.id, (),
                                      Frame(at, (10,) * 64, 0, None, None))
            state["features"].append(native_video._feature_data(feature))
        state["book"] = native_video._json(book.to_json().encode("ascii"))
        state["clips"] = [{"id": clip, "sha256": digest, "path": str(source),
                           "start": 0, "end": 1000, "masks": [], "area": None}]
        self.repo.write(game, "video", revision, native_video._state(state), "Synthetic reviewed source")
        self.storage.revoke()
        self.assertEqual(self.storage.bind_source(self.repo, game, clip, str(source), digest)["status"], "ok")
        for proposal, sequence in (("p0", 1), ("p1", 2)):
            self.assertEqual(self.storage.attest_review(self.repo, game, clip, proposal, sequence)["status"], "ok")
        current_revision, state = self.repo.read(game, "video")
        # Inventory receipts cover the other registered files without granting
        # source access. The selected source is the sole physical reference.
        for index in (0, 2):
            self.check(index, revision=current_revision)
        info = self.info()
        self.assertEqual(info["reference_pending"], 0)
        self.assertEqual(info["shared_references"], 1)
        portable = native_video._portable(state)
        _, _, model = native_video._model(portable)
        body = {"format": "shadowplayer-video-v1", "game_id": game, "state": portable,
                "model_sha256": sha256(model.to_bytes()).hexdigest()}
        archive = self.root / "lease-game.spvideo"
        self.repo.write_export(str(archive), native_video._canonical(
            {"body": body, "sha256": native_video._digest(body)}))
        self.assertEqual(self.storage.bind_result(self.repo, game, str(archive))["status"], "ok")

        # The second root is independently registered, with a different game ID.
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        other_root = Path(temp.name).resolve(strict=True)
        other_repo = StudioRepository(other_root, registered_roots=(other_root,))
        other_game, other_clip = other_repo.create_game("Independent synthetic game"), uuid4().hex
        self.assertNotEqual(game, other_game)
        other_state = native_video._empty()
        other_state["clips"] = [{"id": other_clip, "sha256": digest, "path": str(source),
                                 "start": 0, "end": 1000, "masks": [], "area": None}]
        other_repo.write(other_game, "video", 0, other_state, "Synthetic shared source")

        def files(root):
            return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}

        def request(action, token=""):
            return self.storage.handle(action, repository=self.repo, game_id=game, clip_id=clip, token=token)

        def receive(pipe):
            self.assertTrue(pipe.poll(20), "Synthetic reader timed out")
            return pipe.recv()

        before = (files(self.root), files(other_root))
        context = multiprocessing.get_context("spawn")
        start, release = context.Event(), context.Event()
        parent, child = context.Pipe()
        process = context.Process(target=_parallel_start_child, args=(
            child, start, release, str(other_root), other_game, other_clip, str(source), digest))
        process.start()
        child.close()
        try:
            self.assertEqual(receive(parent), "ready")
            first = request("review-delete")
            self.assertEqual((first["status"], first["stage"]), ("confirm", "review"))
            final = request("confirm-review", first["token"])
            self.assertEqual((final["status"], final["stage"]), ("confirm", "delete_source"))
            start.set()
            self.assertEqual(receive(parent), "holding")
            denied = request("review-delete")
            self.assertEqual((denied["status"], denied["error"]), ("error", "source_in_use"))
            denied = request("confirm-review", final["token"])
            self.assertEqual((denied["status"], denied["error"]), ("error", "source_in_use"))
            self.assertEqual(request("confirm-review", final["token"])["error"], "invalid_token")
            self.assertEqual((files(self.root), files(other_root)), before)
            release.set()
            # The child exits its use context through a synthetic exception.
            self.assertEqual(receive(parent), "released")
            process.join(20)
            self.assertFalse(process.is_alive(), "Synthetic reader did not exit")
            self.assertEqual(process.exitcode, 0)
            with self.storage.use(self.repo, game, clip):
                pass
            self.assertEqual((files(self.root), files(other_root)), before)
        finally:
            start.set()
            release.set()
            parent.close()
            if process.is_alive():
                process.terminate()
                process.join(5)
            if process.is_alive():
                process.kill()
                process.join(5)
            if not process.is_alive():
                process.close()

    def test_simultaneous_readers_and_exception_release(self):
        import multiprocessing

        game, first = self.games[1], self.clips[1]
        revision, state = self.repo.read(game, "video")
        second = uuid4().hex
        state["clips"].append(dict(state["clips"][0], id=second,
                                   path=str(self.paths[0]), sha256=self.digests[0]))
        self.repo.write(game, "video", revision, state, "Synthetic second clip")
        copy = self.root / "synchronized-copy.mp4"
        copy.write_bytes(self.paths[1].read_bytes())
        context = multiprocessing.get_context("spawn")
        start, release = context.Event(), context.Event()
        children = []

        def receive(pipe):
            self.assertTrue(pipe.poll(20), "Synthetic reader timed out")
            try:
                return pipe.recv()
            except EOFError:
                self.fail("Synthetic reader exited without a stage report")

        try:
            # Bind sequentially, then start both readers together.
            for clip, path, digest in ((first, self.paths[1], self.digests[1]),
                                       (second, self.paths[0], self.digests[0])):
                parent, child = context.Pipe()
                process = context.Process(target=_parallel_start_child, args=(
                    child, start, release, str(self.root), game, clip, str(path), digest))
                process.start()
                child.close()
                children.append((process, parent))
                self.assertEqual(receive(parent), "ready")
            start.set()
            for _, pipe in children:
                self.assertEqual(receive(pipe), "holding")
            before = self.repo.read(game, "video")
            with self.assertRaisesRegex(StorageError, "source_in_use"):
                with self.storage.use(self.repo, game, first):
                    self.fail("The same physical source must remain exclusive")
            with self.assertRaisesRegex(StorageError, "source_in_use"):
                with self.storage.relink_guard(self.repo, game, first, str(copy), self.digests[1]):
                    self.fail("A writer cannot enter with active readers")
            self.assertEqual(self.repo.read(game, "video"), before)
            release.set()
            for process, pipe in children:
                self.assertEqual(receive(pipe), "released")
                process.join(20)
                self.assertFalse(process.is_alive(), "Synthetic reader did not exit")
                self.assertEqual(process.exitcode, 0)
            # A new explicit binding succeeds only after every reader has exited.
            self.storage.revoke()
            self.assertEqual(self.storage.bind_source(self.repo, game, first, str(self.paths[1]),
                                                      self.digests[1])["status"], "ok")
            self._write_relink(copy)
            with self.storage.use(self.repo, game, first):
                pass
        finally:
            start.set()
            release.set()
            for process, pipe in children:
                pipe.close()
                if process.is_alive():
                    process.terminate()
                    process.join(5)
                if process.is_alive():
                    process.kill()
                    process.join(5)
                if not process.is_alive():
                    process.close()

    def test_windows_named_reader_writer_exclusion(self):
        if os.name != "nt":
            return
        name = "Global\\ShadowPlayer.TestOperation." + uuid4().hex
        with api._reader_presence(name):
            with api._reader_presence(name):
                with self.assertRaisesRegex(StorageError, "source_in_use"):
                    with api._named_semaphore(name):
                        self.fail("Readers exclude writers")
        with self.assertRaisesRegex(ValueError, "synthetic"):
            with api._named_semaphore(name):
                with self.assertRaisesRegex(StorageError, "source_in_use"):
                    with api._reader_presence(name):
                        self.fail("Writers exclude readers")
                raise ValueError("synthetic")
        with api._reader_presence(name):
            pass
        with api._named_semaphore(name):
            pass

    def test_parallel_sources_and_exclusive_relink(self):
        game, first = self.games[1], self.clips[1]
        revision, state = self.repo.read(game, "video")
        second = uuid4().hex
        state["clips"].append(dict(state["clips"][0], id=second,
                                   path=str(self.paths[0]), sha256=self.digests[0]))
        self.repo.write(game, "video", revision, state, "Synthetic second clip")
        self.assertEqual(self.storage.bind_source(self.repo, game, second, str(self.paths[0]),
                                                 self.digests[0])["status"], "ok")
        other = api.NativeVideoStorage(use_leases=VideoUseLeases())
        self.addCleanup(other.close)
        for clip, path, digest in ((first, self.paths[1], self.digests[1]),
                                   (second, self.paths[0], self.digests[0])):
            self.assertEqual(other.bind_source(self.repo, game, clip, str(path), digest)["status"], "ok")
        copy = self.root / "parallel-copy.mp4"
        copy.write_bytes(self.paths[1].read_bytes())
        with self.storage.use(self.repo, game, first):
            with other.use(self.repo, game, second):
                pass
            with self.assertRaisesRegex(StorageError, "source_in_use"):
                with other.use(self.repo, game, first):
                    self.fail("The same physical source is exclusive")
            with self.assertRaisesRegex(StorageError, "source_in_use"):
                with other.relink_guard(self.repo, game, first, str(copy), self.digests[1]):
                    self.fail("Relink cannot enter while any reader is active")
        # Exceptions release both the physical lease and the reader registration.
        with self.assertRaisesRegex(ValueError, "synthetic"):
            with self.storage.use(self.repo, game, second):
                raise ValueError("synthetic")
        other.revoke()
        self.assertEqual(other.bind_source(self.repo, game, first, str(self.paths[1]),
                                           self.digests[1])["status"], "ok")
        self.assertEqual(other.bind_source(self.repo, game, second, str(self.paths[0]),
                                           self.digests[0])["status"], "ok")
        revision, state = self.repo.read(game, "video")
        with other.relink_guard(self.repo, game, first, str(copy), self.digests[1]):
            with self.assertRaisesRegex(StorageError, "source_in_use"):
                with self.storage.use(self.repo, game, second):
                    self.fail("A relink excludes all readers in the game")
            with self.assertRaisesRegex(StorageError, "source_in_use"):
                with self.storage._operation_lease(self.repo, game):
                    self.fail("Two relinks cannot overlap")
            state["clips"][0]["path"] = str(copy)
            state["clips"][0]["area"] = None
            self.repo.write(game, "video", revision, state, "Synthetic relink")
        with other.use(self.repo, game, first):
            pass

    def test_parallel_sources_across_processes(self):
        import multiprocessing

        game, first = self.games[1], self.clips[1]
        revision, state = self.repo.read(game, "video")
        second = uuid4().hex
        state["clips"].append(dict(state["clips"][0], id=second,
                                   path=str(self.paths[0]), sha256=self.digests[0]))
        self.repo.write(game, "video", revision, state, "Synthetic second clip")
        copy = self.root / "parallel-process-copy.mp4"
        copy.write_bytes(self.paths[1].read_bytes())
        context = multiprocessing.get_context("spawn")
        parent, child = context.Pipe()
        process = context.Process(target=_parallel_read_child, args=(
            child, str(self.root), game, (first, second),
            (str(self.paths[1]), str(self.paths[0])),
            (self.digests[1], self.digests[0]), str(copy)))
        process.start()
        child.close()

        def receive():
            self.assertTrue(parent.poll(20), "Synthetic child timed out")
            return parent.recv()

        try:
            self.assertEqual(receive(), "ready")
            with self.storage.use(self.repo, game, first):
                parent.send("go")
                self.assertEqual(receive(), ("parallel", "source_in_use", "source_in_use"))
            parent.send("after")
            self.assertEqual(receive(), "relinked")
            process.join(20)
            self.assertFalse(process.is_alive(), "Synthetic child did not exit")
            self.assertEqual(process.exitcode, 0)
            _, updated = self.repo.read(game, "video")
            self.assertEqual(updated["clips"][0]["path"], str(copy))
            self.assertEqual(copy.read_bytes(), self.paths[1].read_bytes())
        finally:
            parent.close()
            if process.is_alive():
                process.terminate()
                process.join(5)
            if process.is_alive():
                process.kill()
                process.join(5)
            if not process.is_alive():
                process.close()

    def test_relink_waits_for_other_session_use_after_revoke(self):
        game, clip = self.games[1], self.clips[1]
        original = self.paths[1]
        copy = self.root / "other-identity.mp4"
        copy.write_bytes(original.read_bytes())
        old = api.inspect_source(str(original), self.digests[1])
        new = api.inspect_source(str(copy), self.digests[1])
        self.assertNotEqual(api._identity(old), api._identity(new))
        second = api.NativeVideoStorage(use_leases=VideoUseLeases())
        self.addCleanup(second.close)
        before = self.repo.read(game, "video")

        def relink():
            revision, state = self.repo.read(game, "video")
            with second.relink_guard(self.repo, game, clip, str(copy), self.digests[1]):
                state["clips"][0]["path"] = str(copy)
                state["clips"][0]["area"] = None
                self.repo.write(game, "video", revision, state, "Synthetic relink")

        with self.storage.use(self.repo, game, clip):
            self.storage.revoke()
            # Revocation removes permissions, but cannot release a live decoder's lock.
            with patch.object(api, "inspect_source", side_effect=AssertionError("media opened while busy")):
                with self.assertRaisesRegex(StorageError, "source_in_use"):
                    relink()
                denied = second.bind_source(self.repo, game, clip, str(original), self.digests[1])
                self.assertEqual((denied["status"], denied["error"]), ("error", "source_in_use"))
            self.assertEqual(self.repo.read(game, "video"), before)
            # A different game remains available to a separate session.
            self.assertEqual(second.bind_source(self.repo, self.games[0], self.clips[0],
                             str(self.paths[0]), self.digests[0])["status"], "ok")
            registry, _ = second._registry(self.repo)
            self.assertNotIn(game + "/" + clip, registry.sources)
            self.assertNotIn(game + "/" + clip, registry.attested)
            self.assertNotIn(game + "/" + clip, registry.results)

        # A fresh, explicit selection after release may bind only the new source.
        second.revoke()
        relink()
        registry, _ = second._registry(self.repo)
        self.assertEqual(registry.sources[game + "/" + clip].path, str(copy))
        self.assertNotIn(game + "/" + clip, registry.attested)
        self.assertNotIn(game + "/" + clip, registry.results)
        with self.assertRaisesRegex(StorageError, "source_not_bound"):
            with self.storage.use(self.repo, game, clip):
                self.fail("A revoked session cannot reuse the binding")
        with second.use(self.repo, game, clip):
            pass
        self.assertEqual(original.read_bytes(), copy.read_bytes())


# OpenAI-Codex_CacheServiceAO: Exercise the real confirmation boundary with synthetic files.
class SessionCacheTests(unittest.TestCase):
    def setUp(self):
        import json
        from shadowplayer_worker.app.native_video import NativeVideo, _empty
        from shadowplayer_worker.workspace.game_bindings import Binding, BindingLibrary, Control, GameBindings, Stroke
        from shadowplayer_worker.workspace.game_knowledge import GameKnowledge
        from shadowplayer_worker.workspace.studio_repository import StudioRepository

        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve(strict=True)
        self.repo = StudioRepository(self.root, registered_roots=(self.root,))
        self.game = self.repo.create_game("Synthetic cache")
        manual, catalogue = GameKnowledge(self.game), GameKnowledge(self.game)
        self.link = {"binding_id": "3" * 32, "object_id": "4" * 32, "card_id": "5" * 32}
        manual.create_record(self.link["object_id"], {"name": "Object"}, confirmed=True)
        catalogue.create_record(self.link["card_id"], {"name": "Card"}, confirmed=True)
        bindings, profile = GameBindings(self.game).create_profile("Main")
        binding = Binding(self.link["binding_id"], "Move", (Stroke((Control("keyboard", "A"),), 100),))
        bindings = bindings.edit_profile(profile, bindings=(binding,))
        knowledge = {"schema": "shadowplayer-knowledge-domain/1", "game_id": self.game,
                     "manual": manual.to_dict(), "catalogue": catalogue.to_dict(),
                     "bindings": json.loads(BindingLibrary((bindings,)).to_json()),
                     "steps": [{"number": 1, "action": "save", "section": 0,
                                "subject": self.link["object_id"]}]}
        self.repo.write(self.game, "knowledge", 0, knowledge, "Synthetic")
        self.paths, self.clips, rows = [], [], []
        for i in range(2):
            path = self.root / ("clip" + str(i) + ".mp4")
            data = b"\x00\x00\x00\x18ftypisom" + bytes((i,))
            path.write_bytes(data)
            clip = uuid4().hex
            self.paths.append(path)
            self.clips.append(clip)
            rows.append({"id": clip, "sha256": sha256(data).hexdigest(), "path": str(path),
                         "start": 0, "end": 1000, "masks": [], "area": None})
        state = _empty()
        state["clips"] = rows
        self.repo.write(self.game, "video", 0, state, "Synthetic")
        self.now = 10.0
        self.storage = api.NativeVideoStorage(clock=lambda: self.now, use_leases=VideoUseLeases())
        self.addCleanup(self.storage.close)
        self.video = NativeVideo(clock=lambda: self.now, storage=self.storage)
        self.addCleanup(self.video.close)
        self.call("refresh")
        for row in rows:
            reply = self.storage.bind_source(self.repo, self.game, row["id"], row["path"], row["sha256"])
            self.assertEqual(reply["status"], "ok")
        self.area = {"region_left": "0", "region_top": "0", "region_right": "100", "region_bottom": "100"}
        self.prepare(1)
        self.prepare(0)
        saved = self.call("save-annotation", edits={"annotation_time": "100",
                          "annotation_value": json.dumps(self.link)})
        self.assertEqual(saved["status_code"], "saved")
        view = self.analyze()
        self.assertTrue(view["observations"])
        selected = self.call("select-observation", "0", payload={"proposal_id": view["observations"][0]["title"]})
        self.assertIsNotNone(selected["selected_evidence"])
        self.call("seek", "0.5")
        self.draft = self.root / "draft.txt"
        self.draft.write_text("Uncommitted user draft", encoding="utf-8")

    def call(self, action, value="", edits=None, payload=None):
        return self.video.handle("workspace_video", {"action": action, "value": value, "edits": edits or {},
                                 "language": "en-US", "game_id": self.game, "payload": payload or {}},
                                 repository=self.repo)

    def prepare(self, index):
        self.call("select-clip", str(index))
        first = self.call("review-area", edits=self.area)
        self.assertIn("confirmation", first)
        self.call("review-area", edits=self.area, payload={"confirm": first["confirmation"]["token"]})
        return self.analyze()

    def analyze(self):
        job = self.call("analyze", edits=self.area)["job"]
        frames = [{"at_ms": t, "luma": [30] * 64, "change_milli": 10, "dx": None, "dy": None}
                  for t in (100, 700)]
        return self.call("ingest", payload={**job, "complete": True, "processed_frames": 2, "frames": frames})

    def challenge(self, index):
        self.call("select-storage", str(index))
        view = self.call("review-clear-cache", str(index))
        self.assertIn("confirmation", view)
        return view["confirmation"]["token"]

    def snapshot(self):
        return (self.repo.read(self.game, "video"), self.repo.read(self.game, "knowledge"),
                tuple(path.read_bytes() for path in self.paths), self.draft.read_bytes())

    def test_clear_only_target_and_revoke_current_without_persistent_changes(self):
        before = self.snapshot()
        permit, proof, selection, position = (self.video._permit, self.video._recheck,
                                             self.video._evidence_selection, self.video._position)
        receipts = dict(self.video._local_features)
        self.assertTrue(any(key[:2] == (self.game, self.clips[1]) for key in receipts))
        self.assertTrue(any(key[:2] == (self.game, self.clips[0]) for key in receipts))
        self.assertIsNotNone(permit)
        self.assertIsNotNone(proof)
        self.assertIsNotNone(selection)
        token = self.challenge(1)
        self.assertEqual(self.call("confirm-review", token)["status_code"], "saved")
        self.assertEqual(self.video._local_features, {k: v for k, v in receipts.items()
                                                     if k[:2] != (self.game, self.clips[1])})
        self.assertEqual((self.video._permit, self.video._recheck, self.video._evidence_selection,
                          self.video._position), (permit, proof, selection, position))
        token = self.challenge(0)
        self.assertEqual(self.call("confirm-review", token)["status_code"], "saved")
        self.assertFalse(self.video._local_features)
        self.assertIsNone(self.video._permit)
        self.assertIsNone(self.video._recheck)
        self.assertIsNone(self.video._evidence_selection)
        self.assertEqual(self.video._position, 0.0)
        self.assertNotEqual(self.call("confirm-review", token)["status_code"], "saved")
        self.assertNotIn("job", self.call("analyze", edits=self.area))
        self.assertEqual(self.snapshot(), before)

    def test_cancel_expiry_and_bad_storage_reply_do_not_clear(self):
        # OpenAI-Codex_CacheProofAT: Uncertain replies revoke session authority only.
        before, receipts, permit = self.snapshot(), dict(self.video._local_features), self.video._permit
        history = tuple(self.repo.history(self.game, domain) for domain in ("video", "knowledge"))
        self.assertIsNotNone(permit)
        self.assertTrue(all(any(key[:2] == (self.game, clip) for key in receipts) for clip in self.clips))
        token = self.challenge(0)
        self.call("cancel-review", token)
        self.assertEqual(self.video._local_features, receipts)
        self.assertEqual(self.video._permit, permit)
        self.assertEqual(self.snapshot(), before)
        token = self.challenge(0)
        self.now += 121
        self.assertNotEqual(self.call("confirm-review", token)["status_code"], "saved")
        self.assertEqual(self.video._local_features, receipts)
        self.assertEqual(self.video._permit, permit)
        self.assertEqual(self.snapshot(), before)
        token = self.challenge(0)
        handle = self.storage.handle

        def malformed(action, **kwargs):
            reply = handle(action, **kwargs)
            if action == "confirm-review" and reply.get("status") == "ok":
                return {**reply, "info": {"operation": "clear_cache", "persistent_cache": 0}}
            return reply

        with patch.object(self.storage, "handle", side_effect=malformed) as storage_handle:
            self.assertEqual(self.call("confirm-review", token)["status_code"], "save_uncertain")
            self.assertIsNone(self.video._permit)
            self.assertIsNone(self.video._recheck)
            self.assertIsNone(self.video._evidence_selection)
            self.assertIsNone(self.video._storage_pending)
            self.assertFalse(self.video._local_features)
            self.assertEqual(self.video._storage_fault_for(self.repo, self.game), "save_uncertain")
            self.assertEqual(self.snapshot(), before)
            self.assertNotEqual(self.call("confirm-review", token)["status_code"], "saved")
            confirms = [call for call in storage_handle.call_args_list
                        if call.args and call.args[0] == "confirm-review"]
            self.assertEqual(len(confirms), 1)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(tuple(self.repo.history(self.game, domain) for domain in ("video", "knowledge")), history)

    def test_busy_and_changed_selection_do_not_clear(self):
        before, receipts = self.snapshot(), dict(self.video._local_features)
        token = self.challenge(0)
        self.call("select-storage", "1")
        self.assertNotEqual(self.call("confirm-review", token)["status_code"], "saved")
        job = self.call("analyze", edits=self.area)["job"]
        self.assertEqual(self.call("review-clear-cache", "1")["status_code"], "busy")
        self.call("cancel-job")
        self.assertTrue(self.call("cancel-job", job["job_id"])["released"])
        self.assertEqual(self.video._local_features, receipts)
        self.assertEqual(self.snapshot(), before)


    def test_recheck_projection_follows_final_storage_status(self):
        # OpenAI-Codex_RecheckStatusAP: Saved responses omit the capability
        # while retaining the proof for an explicit subsequent refresh.
        proof = self.video._recheck
        self.assertIsNotNone(proof)
        selected = self.video._evidence_selection
        self.assertIsNotNone(selected)
        self.assertNotIn("can_recheck", self.call("refresh"))
        token = self.challenge(1)
        confirmed = self.call("confirm-review", token)
        self.assertEqual(confirmed["status_code"], "saved")
        self.assertNotIn("can_recheck", confirmed)
        self.assertIs(self.video._recheck, proof)
        self.assertIs(self.video._evidence_selection, selected)
        self.assertNotIn("can_recheck", self.call("refresh"))
        ready = self.call("clear-observation")
        self.assertEqual(ready["status_code"], "ready")
        self.assertIs(ready.get("can_recheck"), True)

        self.call("select-storage", "1")
        challenge = self.call("review-clear-cache", "1")
        self.assertIn("confirmation", challenge)
        self.assertNotIn("can_recheck", challenge)
        cancelled = self.call("cancel-review", challenge["confirmation"]["token"])
        self.assertEqual(cancelled["status_code"], "ready")
        self.assertIs(cancelled.get("can_recheck"), True)
        token = self.challenge(1)
        confirmed = self.call("confirm-review", token)
        self.assertEqual(confirmed["status_code"], "saved")
        self.assertNotIn("can_recheck", confirmed)
        self.assertIs(self.call("refresh").get("can_recheck"), True)
        token = self.challenge(0)
        cleared = self.call("confirm-review", token)
        self.assertNotIn("can_recheck", cleared)
        self.assertNotIn("can_recheck", self.call("refresh"))
        self.assertIsNone(self.video._recheck)

    def test_portable_export_saved_omits_recheck_without_losing_proof(self):
        proof = self.video._recheck
        self.assertIsNotNone(proof)
        self.call("clear-observation")
        self.assertIs(self.call("refresh").get("can_recheck"), True)
        target = self.root / "portable.spvideo"
        with patch.object(self.storage, "bind_result",
                          return_value={"status": "error", "error": "source_not_bound"}):
            exported = self.call("export", edits={"transfer_path": str(target)})
        self.assertTrue(target.is_file())
        self.assertEqual(exported["status_code"], "saved")
        self.assertNotIn("can_recheck", exported)
        self.assertIs(self.video._recheck, proof)
        self.assertIs(self.call("refresh").get("can_recheck"), True)

# OpenAI-Codex_UnlinkGroupAQ
class UnlinkGroupTests(unittest.TestCase):
    def test_unlink_retires_group_and_requires_a_fresh_export(self):
        from shadowplayer_worker.app import native_video as video
        from shadowplayer_worker.learning.video_learning import FeatureEvidence, Frame
        from shadowplayer_worker.workspace.studio_repository import StudioRepository
        from shadowplayer_worker.workspace.video_evidence import (
            AuthorizedScope, Evidence, EvidenceBook, InputLink, Proposal,
        )

        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve(strict=True)
        repo = StudioRepository(root, registered_roots=(root,))
        storage = api.NativeVideoStorage(use_leases=VideoUseLeases())
        self.addCleanup(storage.close)
        games = [repo.create_game("Synthetic group " + str(i)) for i in range(2)]
        clips, media, digests, reviews = [], [], [], []
        for index in range(3):
            clip = uuid4().hex
            path = root / ("clip-" + str(index) + ".mp4")
            data = b"\x00\x00\x00\x18ftypisom" + bytes((index,))
            path.write_bytes(data)
            clips.append(clip)
            media.append(path)
            digests.append(sha256(data).hexdigest())

        for game, indices in zip(games, ((0, 1), (2,))):
            state, book = video._empty(), EvidenceBook()
            group_reviews = []
            for index in indices:
                clip = clips[index]
                scope = AuthorizedScope("scope" + str(index), clip, "auth" + str(index),
                                        0, 1000, (0, 0, 20, 20))
                book.add_scope(scope)
                state["clips"].append({"id": clip, "sha256": digests[index],
                                       "path": str(media[index]), "start": 0, "end": 1000,
                                       "masks": [], "area": None})
                for at in (100, 200):
                    evidence_id = "e" + str(index) + "-" + str(at)
                    proposal_id = "p" + str(index) + "-" + str(at)
                    book.add_evidence(Evidence(evidence_id, scope.id, at, at + 1))
                    book.add_proposal(Proposal(proposal_id, evidence_id, "manual",
                                               InputLink("jump", None, at)))
                    review = book.review(proposal_id, "local_user", "confirm", at)
                    group_reviews.append((clip, proposal_id, review.sequence))
                    feature = FeatureEvidence(evidence_id, clip, digests[index], scope.id, (),
                                              Frame(at, (10,) * 64, 0, None, None))
                    state["features"].append(video._feature_data(feature))
            state["book"] = video._json(book.to_json().encode("ascii"))
            repo.write(game, "video", 0, video._state(state), "Synthetic reviewed clips")
            for index in indices:
                reply = storage.bind_source(repo, game, clips[index], str(media[index]), digests[index])
                self.assertEqual(reply["status"], "ok")
            for clip, proposal, sequence in group_reviews:
                self.assertEqual(storage.attest_review(repo, game, clip, proposal, sequence)["status"], "ok")

        def export(game, name):
            _, state = repo.read(game, "video")
            portable = video._portable(state)
            _, _, model = video._model(portable)
            body = {"format": "shadowplayer-video-v1", "game_id": game, "state": portable,
                    "model_sha256": sha256(model.to_bytes()).hexdigest()}
            path = root / name
            repo.write_export(str(path), video._canonical({"body": body, "sha256": video._digest(body)}))
            return path

        archive = export(games[0], "group.spvideo")
        alias = export(games[0], "group-copy.spvideo")
        other = export(games[1], "other.spvideo")
        for game, path in ((games[0], archive), (games[0], alias), (games[1], other)):
            self.assertEqual(storage.bind_result(repo, game, str(path))["status"], "ok")
        registry, _ = storage._registry(repo)
        refs = [games[0] + "/" + clips[0], games[0] + "/" + clips[1], games[1] + "/" + clips[2]]
        other_result = registry.results[refs[2]]
        original_bytes = {path: path.read_bytes() for path in (archive, alias, other, *media)}
        before_other = repo.read(games[1], "video")

        def request(action, index, token=""):
            game = games[0] if index < 2 else games[1]
            return storage.handle(action, repository=repo, game_id=game, clip_id=clips[index], token=token)

        first = request("review-delete", 1)
        self.assertEqual(first["status"], "confirm")
        second = request("confirm-review", 1, first["token"])
        self.assertEqual(second["stage"], "delete_source")
        unlink = request("review-unlink", 0)
        self.assertEqual(unlink["stage"], "confirm")
        self.assertEqual(request("confirm-review", 0, unlink["token"])["status"], "ok")
        self.assertEqual(request("confirm-review", 1, second["token"])["error"], "invalid_token")
        self.assertNotIn(refs[0], registry.sources)
        self.assertNotIn(refs[0], registry.results)
        self.assertNotIn(refs[1], registry.results)
        self.assertIn(refs[1], registry.sources)
        self.assertIs(registry.results[refs[2]], other_result)
        self.assertEqual(repo.read(games[1], "video"), before_other)
        self.assertEqual(repo.read(games[0], "video")[1]["clips"][0]["path"], "")
        for old in (archive, alias):
            self.assertEqual(storage.bind_result(repo, games[0], str(old))["error"],
                             "independent_result_stale")
        self.assertEqual(request("review-delete", 1)["status"], "error")
        fresh = export(games[0], "fresh.spvideo")
        self.assertEqual(fresh.read_bytes(), archive.read_bytes())
        self.assertEqual(storage.bind_result(repo, games[0], str(fresh))["status"], "ok")
        self.assertIs(registry.results[refs[2]], other_result)
        first = request("review-delete", 1)
        self.assertEqual(first["status"], "confirm")
        second = request("confirm-review", 1, first["token"])
        self.assertEqual(second["stage"], "delete_source")
        self.assertEqual(request("cancel-review", 1, second["token"])["status"], "cancelled")
        self.assertEqual(request("confirm-review", 1, second["token"])["error"], "invalid_token")
        self.assertEqual({path: path.read_bytes() for path in original_bytes}, original_bytes)

if __name__ == "__main__":
    unittest.main()
