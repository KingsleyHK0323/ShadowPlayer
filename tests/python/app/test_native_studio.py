"""Synthetic studio host tests. OpenAI-Codex_StudioHost56. OpenAI-Codex_RetirementX. OpenAI-Codex_RetirementFixtureAF."""

import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

_SOURCE = str(Path(__file__).resolve().parents[3] / "src" / "python")
if not sys.path or sys.path[0] != _SOURCE:
    sys.path.insert(0, _SOURCE)

from shadowplayer_worker.app.native_workspace import NativeWorkspace
from shadowplayer_worker.workspace import learning_store_v2 as store
from shadowplayer_worker.workspace.studio_repository import StudioRepository


class StudioHostTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.parent = Path(temporary.name).resolve()
        self.root = self.parent / "game-root"
        self.other = self.parent / "other-root"
        self.root.mkdir()
        self.other.mkdir()
        self.host = NativeWorkspace()
        self.addCleanup(self.host.close)

    def control(self, action, value="", confirmed=False):
        return self.host.handle("workspace_studio", dict(action=action, value=value, confirmed=confirmed))

    def workspace(self, action, value="", confirmed=False):
        return self.host.handle("workspace_" + action, dict(value=value, confirmed=confirmed))

    def knowledge(self, action, value="", edits=None):
        return self.host.handle("workspace_knowledge", dict(
            action=action, value=value, edits=edits or {}, query="", filter=0, language="en-US"))

    def video(self, game):
        return self.host.handle("workspace_video", dict(
            action="cancel-job", value="", edits={}, language="en-US", game_id=game, payload={}))

    def open_games(self):
        self.workspace("root_open", str(self.root))
        repo = StudioRepository(self.root, registered_roots=(self.root,))
        return repo.create_game("First"), repo.create_game("Second")

    # OpenAI-Codex_LegacyRecordsHost: Exercise the real helper through workspace_studio.
    def test_records_preview_cancel_save_and_interleaved_operations(self):
        self.workspace("root_open", str(self.root))
        source, target = self.root / "legacy.sqlite3", self.root / "editable.jsonl"
        game_id = "0123456789abcdef0123456789abcdef"
        opened = store.LearningStore.create(game_id)
        try:
            opened.import_records(b'{"n":1}\n', format="jsonl")
            original = opened.to_bytes()
        finally:
            opened.close()
        source.write_bytes(original)
        request = json.dumps(dict(source=str(source), destination=str(target)))
        readonly = self.control("records-preview", json.dumps(dict(source=str(source), destination="")))
        self.assertEqual(readonly["status"], "records_preview")
        self.assertEqual(readonly["records"]["ticket"], "")
        self.assertEqual(readonly["records"]["game_id"], game_id)
        preview = self.control("records-preview", request)
        self.assertEqual(preview["status"], "records_preview")
        ticket = preview["records"]["ticket"]
        self.assertEqual(self.control("records-cancel", ticket)["status"], "cancelled")
        self.assertEqual(self.control("records-save", ticket, True)["status"], "records_stale")
        for operation in ("files", "virtual"):
            ticket = self.control("records-preview", request)["records"]["ticket"]
            if operation == "virtual":
                with self.assertRaises(ValueError):
                    self.workspace(operation)
            else:
                self.workspace(operation)
            self.assertEqual(self.control("records-save", ticket, True)["status"], "records_stale")
        ticket = self.control("records-preview", request)["records"]["ticket"]
        self.assertEqual(self.control("records-save", ticket, True)["status"], "records_saved")
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(json.loads(target.read_bytes())["payload"], {"n": 1})
        self.assertEqual(self.control("records-save", ticket, True)["status"], "records_stale")

    def test_records_edit_and_migration_invalidate_each_others_tickets(self):
        self.workspace("root_open", str(self.root))
        source, target = self.root / "legacy.sqlite3", self.root / "editable.jsonl"
        game_id = "0123456789abcdef0123456789abcdef"
        db = store._connection()
        store._install(db, game_id)
        opened = store.LearningStore(db, game_id)
        try:
            opened.import_records(b'{"n":1}\n', format="jsonl")
            source.write_bytes(opened.to_bytes())
        finally:
            opened.close()
        draft = self.root / "draft.jsonl"
        draft.write_bytes(b'{"a":1}\n')
        listing = self.workspace("files")
        self.workspace("file_open", str(listing["files"].index("draft.jsonl")))
        request = json.dumps(dict(source=str(source), destination=str(target)))
        ticket = self.control("records-preview", request)["records"]["ticket"]
        self.workspace("edit", '{"a":2}\n')
        self.assertIn(self.control("records-save", ticket, True)["status"], ("dirty", "records_stale"))
        self.workspace("discard", "", True)
        self.assertEqual(self.control("records-save", ticket, True)["status"], "records_stale")
        self.assertEqual(draft.read_bytes(), b'{"a":1}\n')
        self.assertFalse(target.exists())
        migration = json.dumps(dict(source=str(source), backup=str(self.root / "backup.sqlite3"),
                                    destination=str(self.root / "new.sqlite3")))
        ticket = self.control("migration-preview", migration)["migration"]["ticket"]
        records = self.control("records-preview", request)["records"]["ticket"]
        self.assertEqual(self.control("migration-apply", ticket, True)["status"], "migration_stale")
        self.assertEqual(self.control("records-save", records, True)["status"], "records_stale")

    def test_records_knowledge_revoke_root_and_source_changes_invalidate(self):
        first, _ = self.open_games()
        self.assertEqual(self.control("select", first)["game_id"], first)
        source, target = self.root / "legacy.sqlite3", self.root / "editable.jsonl"
        opened = store.LearningStore.create("0123456789abcdef0123456789abcdef")
        try:
            opened.import_records(b'{"n":1}\n', format="jsonl")
            original = opened.to_bytes()
        finally:
            opened.close()
        source.write_bytes(original)
        request = json.dumps(dict(source=str(source), destination=str(target)))
        ticket = self.control("records-preview", request)["records"]["ticket"]
        self.knowledge("refresh")
        self.assertEqual(self.control("records-save", ticket, True)["status"], "records_stale")
        ticket = self.control("records-preview", request)["records"]["ticket"]
        self.control("revoke")
        self.assertEqual(self.control("records-save", ticket, True)["status"], "records_stale")
        ticket = self.control("records-preview", request)["records"]["ticket"]
        source.write_bytes(b"invalid database")
        self.assertEqual(self.control("records-save", ticket, True)["status"], "records_stale")
        self.assertFalse(target.exists())
        source.write_bytes(original)
        ticket = self.control("records-preview", request)["records"]["ticket"]
        self.workspace("root_open", str(self.other))
        self.assertEqual(self.control("records-save", ticket, True)["status"], "records_stale")
        self.assertFalse(target.exists())

    def test_records_unknown_write_is_not_reported_as_a_safe_retry(self):
        from unittest.mock import patch
        self.workspace("root_open", str(self.root))
        source, target = self.root / "legacy.sqlite3", self.root / "editable.jsonl"
        opened = store.LearningStore.create("0123456789abcdef0123456789abcdef")
        try:
            opened.import_records(b'{"n":1}\n', format="jsonl")
            source.write_bytes(opened.to_bytes())
        finally:
            opened.close()
        request = json.dumps(dict(source=str(source), destination=str(target)))
        ticket = self.control("records-preview", request)["records"]["ticket"]
        with patch.object(self.host._studio._records, "save", side_effect=ValueError("legacy_records_unknown")):
            self.assertEqual(self.control("records-save", ticket, True)["status"], "records_unknown")
        self.assertEqual(self.control("records-save", ticket, True)["status"], "records_stale")

    def test_selection_reuses_repository_and_revocation_keeps_draft(self):
        first, second = self.open_games()
        self.assertEqual(self.control("select", first)["game_id"], first)
        repository = self.host._studio._repository
        self.assertEqual(self.knowledge("new-game")["editing"], True)
        draft = self.knowledge("field-edited", "game-name", {"game-name": "Unsaved"})
        self.assertTrue(draft["dirty"])
        self.assertIs(self.host._studio._repository, repository)
        self.assertEqual(self.control("revoke")["status"], "revoked")
        with self.assertRaises(ValueError):
            self.video(first)
        self.assertEqual(self.control("select", second)["status"], "dirty")
        self.assertEqual(self.control("reset")["status"], "dirty")
        with self.assertRaises(ValueError):
            self.workspace("root_open", str(self.other))
        self.assertEqual(self.host._root(), self.root)
        refreshed = self.knowledge("refresh")
        self.assertTrue(refreshed["dirty"])
        self.assertIs(self.host._studio._repository, repository)
        self.knowledge("discard")
        self.assertEqual(self.control("select", second)["game_id"], second)
        with self.assertRaises(ValueError):
            self.video(first)
        self.assertEqual(self.control("select", second)["game_id"], second)
        self.assertIn("busy", self.video(second))

    def test_no_root_and_unknown_game_do_not_create_or_authorize(self):
        self.assertEqual(self.control("games")["status"], "no_root")
        with self.assertRaises(ValueError):
            self.video("0" * 32)
        self.assertFalse((self.root / ".shadowplayer-studio").exists())
        self.workspace("root_open", str(self.root))
        self.assertEqual(self.control("games")["games"], [])
        self.assertEqual(self.control("select", "0" * 32)["status"], "invalid")
        self.assertFalse((self.root / ".shadowplayer-studio").exists())

    # OpenAI-Codex_StudioMigration: Build a validated v2 fixture with distinct data origins.
    def legacy_v2(self, game_id):
        db = store._connection()
        store._install(db, game_id)
        old = store.LearningStore(db, game_id)
        try:
            session = old.add("session", {"name": "Synthetic"})
            observed = old.add("observation", {"x": 1}, session_id=session, origin="observed")
            old.add("observation", {"note": "manual"}, session_id=session, origin="manual")
            proof = old.sample_source(observed)
            old.confirm_sample(observed, expected_revision=1, source_sha256=proof["sha256"],
                               reviewer="Synthetic reviewer", confirmed=True)
            previous = None
            for revision, value in enumerate(({"count": 1}, {"count": 1.0}), 1):
                encoded = store._encode(value)
                current = store._document_encoded("knowledge", revision, "Synthetic edit", encoded)
                with old.transaction():
                    db.execute("INSERT OR REPLACE INTO user_documents VALUES (?,?,?,?)",
                               ("knowledge", revision, "Synthetic edit", encoded))
                    old._audit("document", store.DOMAINS["knowledge"], revision, previous, current)
                previous = current
            return old.to_bytes(), old.history(), old.samples()
        finally:
            old.close()

    def test_v2_migration_preserves_identity_history_and_separate_samples(self):
        self.workspace("root_open", str(self.root))
        source, backup, destination = (self.root / n for n in ("v2.sqlite3", "backup.sqlite3", "v3.sqlite3"))
        game_id = "0123456789abcdef0123456789abcdef"
        original, history, samples = self.legacy_v2(game_id)
        source.write_bytes(original)
        request = json.dumps(dict(source=str(source), backup=str(backup), destination=str(destination)))
        preview = self.control("migration-preview", request)["migration"]
        self.assertEqual((preview["source_version"], preview["target_version"], preview["game_id"]),
                         (2, 3, game_id))
        self.assertEqual(self.control("migration-cancel", preview["ticket"])["status"], "cancelled")
        self.assertFalse(backup.exists())
        self.assertFalse(destination.exists())
        preview = self.control("migration-preview", request)["migration"]
        self.assertEqual(self.control("migration-apply", preview["ticket"], True)["status"], "migrated")
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(store.discover_game_id(destination.read_bytes()), game_id)
        migrated = store.LearningStore.open_file(destination, game_id)
        try:
            self.assertEqual(store._version(migrated._db), 3)
            self.assertEqual(migrated.history(), history)
            self.assertEqual(migrated.samples(), samples)
            self.assertEqual(migrated.read_document("knowledge"), (2, {"count": 1.0}))
            self.assertIs(type(migrated.read_document("knowledge")[1]["count"]), float)
        finally:
            migrated.close()
        self.assertEqual(self.control("migration-apply", preview["ticket"], True)["status"], "migration_stale")

    def test_v2_source_replacement_corruption_and_nonportable_id_are_rejected(self):
        self.workspace("root_open", str(self.root))
        source, backup, destination = (self.root / n for n in ("v2.sqlite3", "backup.sqlite3", "v3.sqlite3"))
        original, _, _ = self.legacy_v2("0123456789abcdef0123456789abcdef")
        other, _, _ = self.legacy_v2("fedcba9876543210fedcba9876543210")
        request = json.dumps(dict(source=str(source), backup=str(backup), destination=str(destination)))
        source.write_bytes(original)
        ticket = self.control("migration-preview", request)["migration"]["ticket"]
        source.write_bytes(other)
        self.assertEqual(self.control("migration-apply", ticket, True)["status"], "migration_stale")
        source.write_bytes(original + b"corrupt")
        self.assertEqual(self.control("migration-preview", request)["status"], "migration_invalid")
        db = store._connection()
        try:
            store._install(db, "legacy-nonportable-id")
            db.commit()
            source.write_bytes(db.serialize())
        finally:
            db.close()
        self.assertEqual(self.control("migration-preview", request)["status"], "migration_invalid")
        self.assertFalse(backup.exists())
        self.assertFalse(destination.exists())

    def test_migration_preview_cancel_change_and_success(self):
        self.workspace("root_open", str(self.root))
        source, backup, destination = (self.root / n for n in ("old.sqlite3", "backup.sqlite3", "new.sqlite3"))
        db = sqlite3.connect(":memory:")
        try:
            store._install(db)
            db.execute("INSERT INTO records VALUES (1,'Example','manual',?)", ('{"n":1}',))
            db.execute("UPDATE metadata SET value=2 WHERE key='next_id'")
            db.commit()
            original = db.serialize()
        finally:
            db.close()
        source.write_bytes(original)
        value = json.dumps(dict(source=str(source), backup=str(backup), destination=str(destination)))
        preview = self.control("migration-preview", value)
        self.assertEqual(preview["status"], "preview")
        self.assertEqual((preview["migration"]["source_version"],
                          preview["migration"]["target_version"]), (1, 3))
        ticket = preview["migration"]["ticket"]
        self.assertFalse(backup.exists())
        self.assertFalse(destination.exists())
        self.assertEqual(self.control("migration-cancel", ticket)["status"], "cancelled")
        self.assertEqual(self.control("migration-apply", ticket, True)["status"], "migration_stale")
        output = self.root / "output"
        output.mkdir()
        moved = self.root / "moved"
        redirected = json.dumps(dict(source=str(source), backup=str(output / "backup.sqlite3"),
                                     destination=str(output / "new.sqlite3")))
        ticket = self.control("migration-preview", redirected)["migration"]["ticket"]
        output.rename(moved)
        output.mkdir()
        self.assertEqual(self.control("migration-apply", ticket, True)["status"], "migration_stale")
        self.assertEqual(list(output.iterdir()), [])
        self.assertEqual(list(moved.iterdir()), [])
        ticket = self.control("migration-preview", value)["migration"]["ticket"]
        source.write_bytes(original + b"changed")
        self.assertEqual(self.control("migration-apply", ticket, True)["status"], "migration_stale")
        self.assertFalse(backup.exists())
        self.assertFalse(destination.exists())
        source.write_bytes(original)
        preview = self.control("migration-preview", value)["migration"]
        result = self.control("migration-apply", preview["ticket"], True)
        self.assertEqual(result["status"], "migrated")
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(backup.read_bytes(), original)
        migrated = store.LearningStore.open_file(destination, preview["game_id"])
        try:
            self.assertEqual(json.loads(migrated.export_records(format="json"))[0]["payload"], {"n": 1})
        finally:
            migrated.close()
        self.assertEqual(self.control("migration-preview", value)["status"], "migration_invalid")
        self.assertEqual(backup.read_bytes(), original)


    # OpenAI-Codex_LeaseStudioU: Keep the real video close/ack contract in the synthetic host.
    def leased_studio(self, kind):
        from contextlib import contextmanager
        from shadowplayer_worker.app.native_video import NativeVideo

        first, second = self.open_games()
        self.control("select", first)
        studio = self.host._studio
        events = []

        class Storage:
            @contextmanager
            def use(self, repository, game, clip):
                events.append("acquired")
                try:
                    yield
                finally:
                    events.append("released")

            def revoke(self):
                events.append("revoked")

        video = NativeVideo(storage=Storage())
        video._game_id = first
        video._acquire(studio._repository, first, "synthetic", "a" * 32, kind)
        studio._video, studio._video_enabled = video, True
        return first, second, studio, video, events

    def video_ack(self, game, action, job):
        return self.host.handle("workspace_video", dict(
            action=action, value=job, edits={}, language="en-US", game_id=game, payload={}))

    def test_retirement_blocks_switch_and_writes_until_exact_join(self):
        for kind, action in (("preview", "finish-preview"), ("analysis", "cancel-job")):
            with self.subTest(kind=kind):
                # Each case needs both an independent host and a fresh game root.
                self.host.close()
                self.host = NativeWorkspace()
                self.addCleanup(self.host.close)
                self.root = self.parent / ("retirement-" + kind)
                self.root.mkdir()
                first, second, studio, video, events = self.leased_studio(kind)
                with self.assertRaises(ValueError):
                    self.control("revoke")
                self.assertIs(studio._video, video)
                self.assertTrue(studio._retiring)
                self.assertNotIn("released", events)
                with self.assertRaises(ValueError):
                    self.control("select", second)
                with self.assertRaises(ValueError):
                    self.workspace("root_open", str(self.other))
                with self.assertRaises(ValueError):
                    self.control("migration-apply", "b" * 32, True)
                self.assertEqual(self.host._root(), self.root)
                self.assertEqual(studio._game, first)
                wrong_kind = "cancel-job" if kind == "preview" else "finish-preview"
                self.assertEqual(self.video_ack(first, wrong_kind, "a" * 32), {"released": False})
                self.assertEqual(self.video_ack(first, action, "b" * 32), {"released": False})
                with self.assertRaises(ValueError):
                    self.video_ack(second, action, "a" * 32)
                self.assertNotIn("released", events)
                self.assertEqual(self.video_ack(first, action, "a" * 32), {"released": True})
                self.assertEqual(events.count("released"), 1)
                self.assertIsNone(studio._video)
                self.assertFalse(studio._retiring)
                self.assertEqual(self.control("select", second)["game_id"], second)
                with self.assertRaises(ValueError):
                    self.video_ack(first, action, "a" * 32)

    def test_replaced_root_allows_only_the_retiring_join(self):
        from unittest.mock import patch

        for kind, action, wrong_kind in (("preview", "finish-preview", "cancel-job"),
                                         ("analysis", "cancel-job", "finish-preview")):
            with self.subTest(kind=kind):
                self.host.close()
                self.host = NativeWorkspace()
                self.addCleanup(self.host.close)
                # Each case uses a distinct registered root, without accessing real media.
                self.root = self.parent / ("root-" + kind)
                self.root.mkdir()
                first, second, studio, video, events = self.leased_studio(kind)
                old_root = self.parent / ("old-" + kind)
                self.root.rename(old_root)
                self.root.mkdir()
                # The first failed root check revokes authority but must retain the lease.
                with self.assertRaisesRegex(ValueError, "studio_busy"):
                    self.control("revoke")
                self.assertTrue(studio._retiring)
                self.assertNotIn("released", events)
                with self.assertRaises(ValueError):
                    self.control("select", second)
                with patch.object(self.host, "_checked_root", side_effect=AssertionError("root I/O")), \
                     patch.object(video, "handle", side_effect=AssertionError("repository dispatch")), \
                     patch.object(video, "close", side_effect=AssertionError("repeat close")):
                    self.assertEqual(self.video_ack(first, wrong_kind, "a" * 32), {"released": False})
                    self.assertEqual(self.video_ack(first, action, "b" * 32), {"released": False})
                    valid = dict(action=action, value="a" * 32, edits={}, language="en-US",
                                 game_id=first, payload={})
                    for changes in ({"game_id": second}, {"payload": {"extra": 1}},
                                    {"edits": {"unknown": "x"}}, {"language": "bad"},
                                    {"value": "not-a-ticket"}, {"extra": True},
                                    {"action": "refresh"}, {"edits": {"video_path": True}}):
                        with self.subTest(changes=changes), self.assertRaises(ValueError):
                            self.host.handle("workspace_video", {**valid, **changes})
                    self.assertNotIn("released", events)
                    self.assertEqual(self.host.handle("workspace_video", valid), {"released": True})
                self.assertEqual(events.count("released"), 1)
                self.assertFalse(studio._retiring)
                self.assertIsNone(studio._video)
                # OpenAI-Codex_RetirementFixY: Studio control reports a replaced root
                # as a fixed view; other routes still reject the stale root.
                with self.assertRaisesRegex(ValueError, "^workspace_studio_root$"):
                    self.video_ack(first, action, "a" * 32)
                for request in (("select", second), ("reset", ""), ("revoke", ""), ("games", "")):
                    with self.subTest(request=request):
                        self.assertEqual(self.control(*request), {
                            "games": [], "game_id": "", "status": "root_changed"})
                        self.assertFalse(studio._video_enabled)
                        self.assertFalse(studio._retiring)
                        self.assertIsNone(studio._video)
                with self.assertRaisesRegex(ValueError, "^workspace_studio_root$"):
                    self.knowledge("new-game")
                with self.assertRaises(ValueError):
                    self.workspace("files")
                self.assertEqual(list(self.root.iterdir()), [])
                self.assertEqual(events.count("released"), 1)

    def test_idle_revoke_and_pending_close_preserve_session_until_ack(self):
        first, second, studio, video, events = self.leased_studio("preview")
        repository = studio._repository
        studio.close()
        self.assertIs(studio._repository, repository)
        self.assertIs(studio._video, video)
        self.assertTrue(studio._retiring)
        self.assertEqual(self.video_ack(first, "finish-preview", "a" * 32), {"released": True})
        self.assertEqual(events.count("released"), 1)
        self.assertEqual(self.control("revoke")["status"], "revoked")
        self.assertEqual(self.control("select", second)["game_id"], second)
        studio.close()
        self.assertIsNone(studio._repository)

    def test_retiring_video_does_not_dispatch_knowledge_or_reacquire(self):
        from unittest.mock import patch

        first, _, studio, video, events = self.leased_studio("preview")
        with self.assertRaises(ValueError):
            studio.revoke()
        with patch.object(studio, "_knowledge_service") as knowledge:
            with self.assertRaises(ValueError):
                self.knowledge("new-game")
            knowledge.assert_not_called()
        with patch.object(studio, "_video_service") as acquire:
            with self.assertRaises(ValueError):
                self.video(first)
            acquire.assert_not_called()
        self.assertIs(studio._video, video)
        self.assertNotIn("released", events)
        self.assertEqual(self.video_ack(first, "finish-preview", "a" * 32), {"released": True})


# OpenAI-Codex_StudioHost56
if __name__ == "__main__":
    unittest.main()
# OpenAI-Codex_LegacyRecordsHost
# OpenAI-Codex_LeaseStudioU
