"""Synthetic storage checks and hosted-only temporary-file removal tests."""

# OpenAI-Codex_ReceiptGuardAI
# OpenAI-Codex_SourceCode01
# OpenAI-Codex_WinStorageU
# OpenAI-Codex_VideoResultBounded58

from contextlib import closing, contextmanager, nullcontext
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from shadowplayer_worker.workspace import video_storage_io as storage
from shadowplayer_worker.workspace.video_storage import FileEvidence, ResultReceipt, VideoReference


def evidence(path, inode, platform="posix", data=b"data!"):
    return FileEvidence(path, 1, inode, len(data), sha256(data).hexdigest(), 1, True, False, platform)


def registration():
    return storage.Registration(VideoReference("video", evidence("/video/a.mp4", 1),
                                               evidence("/cache/a", 2)), True,
                                evidence("/results/a.sqlite3", 3))


def receipt(item):
    return ResultReceipt(item.result, item.result.digest, True, True, True, "sqlite", "a" * 32,
                         1, item.reference.reference_id, item.reference.source.digest, "label", 2)


class Registry:
    def __init__(self, entries):
        self.entries = tuple(entries)
        self.revision = 1
        self.verifications = 0
        self.commits = []
        self.intents = {}
        self.valid = True
        self.fail_commit = None
        self.fail_transition = None

    @contextmanager
    def transaction(self):
        yield self

    @contextmanager
    def hold_target(self, target, check):
        check()
        yield

    def snapshot(self):
        return storage.RegistrySnapshot(str(self.revision), self.entries)

    def verify_result(self, reference_id):
        self.verifications += 1
        item = next(item for item in self.entries if item.reference.reference_id == reference_id)
        return receipt(item) if self.valid and item.result is not None else None

    def persist_intent(self, intent):
        if intent.intent_id in self.intents:
            raise RuntimeError("duplicate")
        self.intents[intent.intent_id] = (intent, "prepared")

    def get_intent(self, ident):
        return self.intents.get(ident)

    def pending_intents(self):
        return tuple(item for item in self.intents.values()
                     if item[1] not in ("restored", "aborted", "finalized"))

    def set_intent_state(self, ident, expected, state):
        intent, old = self.intents[ident]
        if old != expected or state == self.fail_transition:
            raise RuntimeError("transition")
        self.intents[ident] = (intent, state)

    def commit(self, revision, reference_id, action, *, intent_id=None):
        if revision != str(self.revision) or self.fail_commit == "before":
            raise RuntimeError("revision")
        if intent_id is not None:
            intent, state = self.intents[intent_id]
            if state != "staged":
                raise RuntimeError("state")
            self.intents[intent_id] = (intent, "committed")
        self.commits.append((reference_id, action))
        self.entries = tuple(item for item in self.entries if item.reference.reference_id != reference_id)
        self.revision += 1
        if self.fail_commit == "after":
            raise RuntimeError("committed")


class FakeStage:
    def check_current(self):
        pass

    def __init__(self):
        self.moved = False
        self.events = []
        self.fail_restore = False
        self.fail_finish = False

    def move(self):
        self.events.append("move")
        self.moved = True

    def restore(self):
        self.events.append("restore")
        if self.fail_restore:
            raise storage.StorageError("file_identity")
        self.moved = False

    def finish(self):
        self.events.append("finish")
        if self.fail_finish:
            raise storage.StorageError("file_identity")
        self.moved = False


class ReferenceMetadataTests(unittest.TestCase):
    def test_only_matching_regular_single_link_metadata_is_accepted(self):
        platform = "windows" if os.name == "nt" else "posix"
        path = r"C:\synthetic\clip.mp4" if os.name == "nt" else "/synthetic/clip.mp4"
        file = evidence(path, 1, platform)
        info = SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_dev=1, st_ino=1,
                               st_size=5, st_nlink=1)
        lookup_name = "_windows_reference_stat" if os.name == "nt" else "_linux_reference_stat"
        with patch.object(storage, lookup_name, return_value=info) as lookup:
            storage._verify_reference_metadata(file)
            lookup.assert_called_once_with(file)
        for change in ({"st_mode": stat.S_IFLNK | 0o600}, {"st_nlink": 2},
                       {"st_dev": 2}, {"st_ino": 2}, {"st_size": 6},
                       {"st_file_attributes": 0x400}):
            with self.subTest(change=change), patch.object(
                    storage, lookup_name, return_value=SimpleNamespace(**(vars(info) | change))):
                with self.assertRaisesRegex(storage.StorageError, "reference_identity"):
                    storage._verify_reference_metadata(file)
        with patch.object(storage, lookup_name, side_effect=OSError):
            with self.assertRaisesRegex(storage.StorageError, "reference_identity"):
                storage._verify_reference_metadata(file)
        with patch.object(storage, lookup_name) as lookup:
            with self.assertRaisesRegex(storage.StorageError, "reference_identity"):
                storage._verify_reference_metadata(replace(file, links=2))
            lookup.assert_not_called()

    def test_posix_finish_requires_the_held_inode_to_lose_its_last_link(self):
        file = evidence("/synthetic/clip.mp4", 1)
        stage = replace(file, path="/synthetic/.stage")
        before = SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_dev=1, st_ino=1,
                                 st_size=5, st_nlink=1)
        for links, inode in ((0, 1), (1, 1), (0, 2)):
            with self.subTest(links=links, inode=inode):
                held = object.__new__(storage._StagedFile)
                held.fd, held.parent = 8, 7
                held.file, held.staged, held.staging, held.moved = file, stage, "/synthetic", True
                after = SimpleNamespace(**(vars(before) | {"st_nlink": links, "st_ino": inode}))
                with patch.object(storage._StagedFile, "verify"), patch.object(storage, "_private_parent"), \
                        patch.object(storage.os, "fstat", side_effect=(before, after)), \
                        patch.object(storage.os, "stat", return_value=before), \
                        patch.object(storage.os, "unlink") as unlink:
                    if links == 0 and inode == 1:
                        held.finish()
                    else:
                        with self.assertRaisesRegex(storage.StorageError, "recovery_uncertain"):
                            held.finish()
                unlink.assert_called_once_with(".stage", dir_fd=7)
                self.assertEqual(held.moved, links != 0 or inode != 1)

    def test_posix_finish_refuses_a_changed_name_before_unlink(self):
        file = evidence("/synthetic/clip.mp4", 1)
        held = object.__new__(storage._StagedFile)
        held.fd, held.parent = 8, 7
        held.file, held.staged, held.staging, held.moved = (
            file, replace(file, path="/synthetic/.stage"), "/synthetic", True)
        info = SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_dev=1, st_ino=1,
                               st_size=5, st_nlink=1)
        with patch.object(storage._StagedFile, "verify"), patch.object(storage, "_private_parent"), \
                patch.object(storage.os, "fstat", return_value=info), \
                patch.object(storage.os, "stat", return_value=SimpleNamespace(**(vars(info) | {"st_ino": 2}))), \
                patch.object(storage.os, "unlink") as unlink:
            with self.assertRaisesRegex(storage.StorageError, "file_identity"):
                held.finish()
        unlink.assert_not_called()
        self.assertTrue(held.moved)

class StoragePlanTests(unittest.TestCase):
    def setUp(self):
        self.registry = Registry((registration(),))
        self.now = 0.0
        self.service = storage.VideoStorageService(self.registry, clock=lambda: self.now)
        self.stage = FakeStage()
        self.open_patch = patch.object(storage, "_open_verified",
                                       side_effect=lambda *a, **k: nullcontext((0, 0)))
        self.hold_patch = patch.object(storage, "_hold_result",
                                       side_effect=lambda *a: nullcontext(lambda: None))
        self.stage_patch = patch.object(storage, "_staged_file",
                                        side_effect=lambda *a: nullcontext(self.stage))
        self.open_file = self.open_patch.start()
        self.hold_patch.start()
        self.stage_patch.start()
        for item in (self.open_patch, self.hold_patch, self.stage_patch):
            self.addCleanup(item.stop)

    def delete(self):
        first = self.service.begin("video", "delete_source")
        return self.service.confirm(first.token, True)

    def test_windows_renamed_name_is_bound_to_the_same_directory(self):
        # Open-handle names are volume-relative, including the leading separator.
        old = r"C:\Media\Clip.mp4"
        new = r"C:\Media\.shadowplayer-stage-0123"
        matches = storage._windows_relative_name_matches
        self.assertTrue(matches(new, old, r"\Media\.SHADOWPLAYER-stage-0123"))
        self.assertTrue(matches(old, new, r"\media\clip.MP4"))
        for path, previous, name in (
                (new, old, r"\Other\.shadowplayer-stage-0123"),
                (new, old, r"\Media\..\Media\.shadowplayer-stage-0123"),
                (new, old, r"\\Media\.shadowplayer-stage-0123"),
                (new, r"D:\Media\Clip.mp4", r"\Media\.shadowplayer-stage-0123"),
                (new, r"C:\Other\Clip.mp4", r"\Media\.shadowplayer-stage-0123"),
                (new, old, r"\Media\Clip.mp4")):
            with self.subTest(name=name):
                self.assertFalse(matches(path, previous, name))

    def test_two_separate_one_use_confirmations_and_revalidation(self):
        first = self.service.begin("video", "delete_source")
        self.assertEqual(first.stage, "review")
        self.assertEqual(self.stage.events, [])
        second = self.service.confirm(first.token, True)
        self.assertEqual(second.stage, "delete_source")
        with self.assertRaisesRegex(storage.StorageError, "invalid_token"):
            self.service.confirm(first.token, True)
        self.assertIsNone(self.service.confirm(second.token, True))
        self.assertEqual(self.registry.verifications, 5)
        self.assertEqual(self.stage.events, ["move", "finish"])
        self.assertEqual(self.registry.commits, [("video", "delete_source")])
        intent, state = next(iter(self.registry.intents.values()))
        self.assertEqual(state, "finalized")
        self.assertEqual(tuple(a.stage for a in intent.approvals), ("review", "delete_source"))
        self.assertEqual(intent.staging_path, storage._stage_path(intent.target, intent.intent_id))
        with self.assertRaisesRegex(storage.StorageError, "invalid_token"):
            self.service.confirm(second.token, True)

    def test_uncertain_unlink_keeps_committed_journal_and_never_retries(self):
        second = self.delete()
        with patch.object(self.stage, "finish", side_effect=storage.StorageError(
                "recovery_uncertain", phase="final_remove")):
            with self.assertRaisesRegex(storage.StorageError, "recovery_uncertain"):
                self.service.confirm(second.token, True)
        _, state = next(iter(self.registry.intents.values()))
        self.assertEqual(state, "committed")
        self.assertEqual(self.registry.commits, [("video", "delete_source")])
        with self.assertRaisesRegex(storage.StorageError, "invalid_token"):
            self.service.confirm(second.token, True)

    def test_cancel_expiry_and_changed_snapshot_do_not_remove(self):
        first = self.service.begin("video", "delete_source")
        self.assertIsNone(self.service.confirm(first.token, False))
        with self.assertRaisesRegex(storage.StorageError, "invalid_token"):
            self.service.confirm(first.token, True)
        first = self.service.begin("video", "delete_source")
        self.now = first.expires_in
        with self.assertRaisesRegex(storage.StorageError, "expired"):
            self.service.confirm(first.token, True)
        second = self.delete()
        self.registry.revision += 1
        with self.assertRaisesRegex(storage.StorageError, "plan_changed"):
            self.service.confirm(second.token, True)
        self.assertEqual(self.stage.events, [])
        self.assertEqual(self.registry.commits, [])
        self.assertEqual(self.registry.intents, {})

    def test_preflight_and_result_recheck_do_not_persist_intent(self):
        second = self.delete()
        with patch.object(storage, "_staged_file", side_effect=storage.StorageError("staging_unavailable")):
            with self.assertRaisesRegex(storage.StorageError, "staging_unavailable"):
                self.service.confirm(second.token, True)
        self.assertEqual(self.registry.intents, {})
        self.assertEqual(self.registry.commits, [])
        self.assertEqual(self.stage.events, [])

        second = self.delete()
        with patch.object(self.registry, "verify_result",
                          side_effect=(receipt(self.registry.entries[0]), None)):
            with self.assertRaisesRegex(storage.StorageError, "independent_result_unverified"):
                self.service.confirm(second.token, True)
        self.assertEqual(self.registry.intents, {})
        self.assertEqual(self.registry.commits, [])
        self.assertEqual(self.stage.events, [])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux directory identity check")
    def test_public_linux_parent_is_not_a_staging_directory(self):
        file = self.registry.entries[0].reference.source
        info = SimpleNamespace(st_uid=os.geteuid(), st_mode=stat.S_IFDIR | 0o755)
        with patch.object(storage.os, "fstat", return_value=info):
            with self.assertRaisesRegex(storage.StorageError, "staging_unavailable"):
                storage._private_parent(10, file, str(Path(file.path).parent))

    def test_explicit_read_only_files_are_rejected_on_both_platforms(self):
        for platform, mode, attributes in (("windows", 0o600, 1), ("posix", 0o400, 0)):
            file = evidence("C:/clip.mp4" if platform == "windows" else "/clip.mp4", 1, platform)
            info = SimpleNamespace(st_mode=stat.S_IFREG | mode, st_file_attributes=attributes)
            with self.subTest(platform=platform), patch.object(storage, "_check_open_path"), \
                    patch.object(storage.os, "fstat", return_value=info):
                with self.assertRaisesRegex(storage.StorageError, "file_read_only"):
                    storage._check_removable(10, None, file, None)

    def test_result_failure_shared_source_and_cache_ownership(self):
        self.registry.valid = False
        with self.assertRaisesRegex(storage.StorageError, "independent_result_unverified"):
            self.service.begin("video", "delete_source")
        self.registry.valid = True
        item = registration()
        self.registry.entries = (item, replace(item, reference=replace(item.reference, reference_id="other"),
                                               result=evidence("/results/b.sqlite3", 4)))
        with self.assertRaisesRegex(storage.StorageError, "plan_blocked"):
            self.service.begin("video", "delete_source")
        self.registry.entries = (replace(item, cache_owned=False),)
        with self.assertRaisesRegex(storage.StorageError, "cache_not_owned"):
            self.service.begin("video", "clear_cache")
        with self.assertRaisesRegex(storage.StorageError, "invalid_action"):
            self.service.begin("/video/a.mp4", "delete")
        self.assertEqual(self.stage.events, [])

    def test_unrelated_media_is_not_opened(self):
        item = registration()
        other = storage.Registration(VideoReference("other", evidence("/video/other.mp4", 5)),
                                     False, evidence("/results/other.sqlite3", 6))
        self.registry.entries = (item, other)
        self.service.begin("video", "delete_source")
        opened = [call.args[0].path for call in self.open_file.call_args_list]
        self.assertEqual(opened, [item.reference.source.path])

    def test_reference_only_and_memory_cache_need_no_files(self):
        item = registration()
        self.registry.entries = (replace(item, cache_owned=False, result=None),)
        first = self.service.begin("video", "unlink_reference")
        self.service.confirm(first.token, True)
        self.open_file.assert_not_called()
        self.assertEqual(self.registry.commits, [("video", "unlink_reference")])
        self.registry = Registry((replace(item, reference=replace(item.reference, cache=None),
                                          cache_owned=False, result=None),))
        self.service = storage.VideoStorageService(self.registry)
        first = self.service.begin("video", "clear_cache")
        self.service.confirm(first.token, True)
        self.open_file.assert_not_called()
        self.assertEqual(self.registry.commits, [("video", "clear_cache")])

    def test_shared_result_requires_matching_verified_bundle(self):
        first = replace(registration(), result_group="a" * 32)
        second = replace(first, reference=VideoReference("other", evidence("/video/b.mp4", 4)))
        self.registry.entries = (first, second)
        ticket = self.service.begin("video", "delete_source")
        self.assertIsNone(self.service.confirm(ticket.token, False))
        self.assertEqual(self.registry.intents, {})
        for bad in (replace(second, result_group=None),
                    replace(second, result_group="b" * 32),
                    replace(second, result=replace(second.result, path="/results/alias.sqlite3"))):
            self.registry.entries = (first, bad)
            with self.assertRaisesRegex(storage.StorageError, "independent_result_unverified"):
                self.service.begin("video", "delete_source")
        self.registry.entries = (first, second)
        original = self.registry.verify_result
        with patch.object(self.registry, "verify_result",
                          side_effect=lambda ref: original(ref) if ref == "video" else None):
            with self.assertRaisesRegex(storage.StorageError, "independent_result_unverified"):
                self.service.begin("video", "delete_source")
        self.assertEqual(self.registry.intents, {})

    def test_result_path_and_identity_aliases_are_rejected(self):
        item = registration()
        for result in (replace(item.result, path=item.reference.source.path),
                       replace(item.result, inode=item.reference.cache.inode),
                       replace(item.result, path=item.reference.cache.path)):
            self.registry.entries = (replace(item, result=result),)
            with self.subTest(result=result), self.assertRaisesRegex(storage.StorageError, "result_is_media"):
                self.service.begin("video", "delete_source")
        self.assertEqual(self.stage.events, [])

    def test_failed_commit_restores_and_does_not_retry(self):
        self.registry.fail_commit = "before"
        second = self.delete()
        with self.assertRaisesRegex(storage.StorageError, "original_restored"):
            self.service.confirm(second.token, True)
        self.assertEqual(self.stage.events, ["move", "restore"])
        self.assertEqual(self.registry.commits, [])
        self.assertEqual(next(iter(self.registry.intents.values()))[1], "restored")
        with self.assertRaisesRegex(storage.StorageError, "invalid_token"):
            self.service.confirm(second.token, True)

    def test_ambiguous_commit_and_failed_restore_retain_stage(self):
        self.registry.fail_commit = "after"
        second = self.delete()
        with self.assertRaisesRegex(storage.StorageError, "committed_stage_retained"):
            self.service.confirm(second.token, True)
        self.assertEqual(self.stage.events, ["move"])
        intent, state = self.service.recovery_items()[0]
        self.assertEqual(state, "committed")
        with self.assertRaisesRegex(storage.StorageError, "manual_recovery_required"):
            self.service.restore_pending(intent.intent_id, confirmed=True)
        self.registry = Registry((registration(),))
        self.service = storage.VideoStorageService(self.registry)
        self.registry.fail_commit = "before"
        self.stage = FakeStage()
        self.stage.fail_restore = True
        second = self.delete()
        with self.assertRaisesRegex(storage.StorageError, "recovery_required"):
            self.service.confirm(second.token, True)
        self.assertEqual(self.stage.events, ["move", "restore"])
        self.assertEqual(self.service.recovery_items()[0][1], "staged")
        with self.assertRaisesRegex(storage.StorageError, "recovery_required"):
            self.service.begin("video", "delete_source")

    def test_intent_and_finalization_failures_do_not_delete(self):
        self.registry.fail_transition = "staged"
        second = self.delete()
        with self.assertRaisesRegex(storage.StorageError, "original_restored"):
            self.service.confirm(second.token, True)
        self.assertEqual(self.stage.events, ["move", "restore"])
        self.assertEqual(self.registry.commits, [])
        self.registry = Registry((registration(),))
        self.service = storage.VideoStorageService(self.registry)
        self.stage = FakeStage()
        self.stage.fail_finish = True
        second = self.delete()
        with self.assertRaisesRegex(storage.StorageError, "committed_stage_retained"):
            self.service.confirm(second.token, True)
        self.assertEqual(self.stage.events, ["move", "finish"])
        self.assertEqual(self.service.recovery_items()[0][1], "committed")


_HOSTED = (os.environ.get("GITHUB_ACTIONS") == "true"
           and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
           and os.environ.get("RUNNER_OS") in ("Windows", "Linux"))


@unittest.skipUnless(_HOSTED, "physical removal checks require the hosted test environment")
class HostedStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve(strict=True)
        self.source = self.root / "clip.mp4"
        self.cache = self.root / "cache.bin"
        self.result = self.root / "result.sqlite3"
        self.source.write_bytes(b"video")
        self.cache.write_bytes(b"cache")
        with closing(sqlite3.connect(self.result)) as db:
            db.execute("CREATE TABLE samples (label TEXT, value REAL)")
            db.executemany("INSERT INTO samples VALUES (?, ?)", (("left", -1.0), ("right", 1.0)))
            db.commit()
        self.registry = Registry((storage.Registration(
            VideoReference("video", self.inspect(self.source), self.inspect(self.cache)),
            True, self.inspect(self.result)),))
        self.service = storage.VideoStorageService(self.registry, staging=str(self.root))

    def inspect(self, path):
        info = path.stat()
        return FileEvidence(str(path), info.st_dev, info.st_ino, info.st_size,
                            sha256(path.read_bytes()).hexdigest(), info.st_nlink,
                            True, False, "windows" if os.name == "nt" else "posix")

    def verify(self, reference_id):
        self.assertEqual(reference_id, "video")
        item = self.registry.entries[0]
        with closing(sqlite3.connect(self.result.as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute("SELECT label, value FROM samples ORDER BY value").fetchall()
        exported = json.loads(json.dumps(rows))
        supported = len(rows) == 2 and rows[0][1] < 0 < rows[1][1]
        return replace(receipt(item), file=self.inspect(self.result),
                       expected_digest=item.result.digest, reloaded=bool(rows),
                       export_checked=exported == [list(row) for row in rows],
                       prediction_checked=supported, prediction_label="right" if supported else "",
                       prediction_support=1 if supported else 0)

    def test_registered_temporary_files_only(self):
        self.registry.verify_result = self.verify
        first = self.service.begin("video", "delete_source")
        second = self.service.confirm(first.token, True)
        self.assertTrue(self.source.exists())
        self.service.confirm(second.token, True)
        self.assertFalse(self.source.exists())
        self.assertEqual(self.cache.read_bytes(), b"cache")
        self.assertEqual(self.inspect(self.result), next(iter(self.registry.intents.values()))[0].result.file)

    def test_owned_cache_only_is_removed(self):
        first = self.service.begin("video", "clear_cache")
        self.service.confirm(first.token, True)
        self.assertFalse(self.cache.exists())
        self.assertEqual(self.source.read_bytes(), b"video")
        self.assertTrue(self.result.exists())

    def test_modified_file_and_missing_staging_are_not_removed(self):
        self.registry.verify_result = self.verify
        if os.name != "nt":
            service = storage.VideoStorageService(self.registry)
            first = service.begin("video", "delete_source")
            second = service.confirm(first.token, True)
            with self.assertRaisesRegex(storage.StorageError, "staging_unavailable"):
                service.confirm(second.token, True)
            self.assertEqual(self.registry.intents, {})
            self.assertEqual(service.recovery_items(), ())
            self.assertEqual(self.source.read_bytes(), b"video")
        first = self.service.begin("video", "delete_source")
        second = self.service.confirm(first.token, True)
        self.source.write_bytes(b"changed")
        with self.assertRaises(storage.StorageError):
            self.service.confirm(second.token, True)
        self.assertEqual(self.source.read_bytes(), b"changed")
        self.assertTrue(self.result.exists())
        self.assertEqual(self.registry.commits, [])

    def test_commit_failure_restores_original(self):
        self.registry.verify_result = self.verify
        self.registry.fail_commit = "before"
        original = self.inspect(self.source)
        first = self.service.begin("video", "delete_source")
        second = self.service.confirm(first.token, True)
        with self.assertRaisesRegex(storage.StorageError, "original_restored"):
            self.service.confirm(second.token, True)
        self.assertEqual(self.inspect(self.source), original)
        self.assertEqual(self.registry.commits, [])

    def test_restore_refuses_a_new_file_after_staging(self):
        self.registry.verify_result = self.verify
        original = self.source.read_bytes()

        def collide(*args, **kwargs):
            # This is a new fixture, never an overwrite of the staged original.
            with self.source.open("xb") as replacement:
                replacement.write(b"new")
            raise RuntimeError("injected_commit_failure")

        first = self.service.begin("video", "delete_source")
        second = self.service.confirm(first.token, True)
        with patch.object(self.registry, "commit", side_effect=collide):
            with self.assertRaisesRegex(storage.StorageError, "recovery_required") as caught:
                self.service.confirm(second.token, True)
        self.assertEqual(caught.exception.phase, "restore")
        self.assertEqual(caught.exception.cause_phase, "commit")
        intent, state = self.service.recovery_items()[0]
        self.assertEqual(state, "staged")
        self.assertEqual(self.source.read_bytes(), b"new")
        self.assertEqual(Path(intent.staging_path).read_bytes(), original)
        self.assertTrue(self.result.exists())
        self.assertEqual(self.registry.commits, [])

    def test_restore_never_overwrites_a_new_file(self):
        self.registry.verify_result = self.verify
        self.registry.fail_commit = "after"
        first = self.service.begin("video", "delete_source")
        second = self.service.confirm(first.token, True)
        with self.assertRaisesRegex(storage.StorageError, "committed_stage_retained"):
            self.service.confirm(second.token, True)
        intent, state = self.service.recovery_items()[0]
        self.assertEqual(state, "committed")
        self.source.write_bytes(b"new")
        with self.assertRaisesRegex(storage.StorageError, "manual_recovery_required"):
            self.service.restore_pending(intent.intent_id, confirmed=True)
        self.assertEqual(self.source.read_bytes(), b"new")
        self.assertEqual(Path(intent.staging_path).read_bytes(), b"video")


if __name__ == "__main__":
    unittest.main()
