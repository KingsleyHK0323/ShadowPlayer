"""Synthetic SQLite migration and exchange tests. OpenAI-Codex_Store56.
OpenAI-Codex_StepsStoreV.
"""

import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

_SOURCE = str(Path(__file__).resolve().parents[3] / "src" / "python")
if not sys.path or sys.path[0] != _SOURCE:
    sys.path.insert(0, _SOURCE)

from shadowplayer_worker.workspace import learning_store_v2 as store


def legacy_bytes():
    """Build the exact v1 schema independently of the migration implementation."""
    db = sqlite3.connect(":memory:")
    try:
        db.execute("PRAGMA application_id=1397774163")
        db.execute("PRAGMA user_version=1")
        db.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY CHECK (key = 'next_id'), "
                   "value INTEGER NOT NULL CHECK (value > 0)) WITHOUT ROWID")
        db.execute("CREATE TABLE records (id INTEGER PRIMARY KEY CHECK (id > 0), "
                   "label TEXT NOT NULL CHECK (length(label) BETWEEN 1 AND 200), "
                   "kind TEXT NOT NULL CHECK (length(kind) BETWEEN 1 AND 80), payload TEXT NOT NULL)")
        db.execute("INSERT INTO metadata VALUES ('next_id',8)")
        db.execute("INSERT INTO records VALUES (7,'示範','manual',?)", ('{"n":2}',))
        db.commit()
        return db.serialize()
    finally:
        db.close()


class LearningStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.db = store.LearningStore.create("game-a")
        self.addCleanup(self.db.close)

    def test_migration_preserves_original_and_legacy_exchange(self):
        original = legacy_bytes()
        source, backup, target = (self.root / name for name in ("old.sqlite3", "backup.sqlite3", "new.sqlite3"))
        source.write_bytes(original)
        digest = store.migrate_file(source, backup, target, "game-a")
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(digest, hashlib.sha256(target.read_bytes()).hexdigest())
        migrated = store.LearningStore.open_file(target, "game-a")
        self.addCleanup(migrated.close)
        records = json.loads(migrated.export_records(format="json"))
        self.assertEqual(records, [{"$schema": store.RECORD_SCHEMA, "label": "示範",
                                    "kind": "manual", "payload": {"n": 2}}])
        self.assertEqual(migrated.samples(), ())
        self.assertEqual(migrated.history()[0][1:4], ("record", 7, 1))
        with self.assertRaises((ValueError, OSError)):
            store.migrate_file(source, backup, target, "game-a")
        self.assertEqual(source.read_bytes(), original)
        with self.assertRaises(ValueError):
            store.LearningStore.open_file(target, "game-b")

    def test_migration_failure_retains_verified_backup_and_source(self):
        source, backup, target = (self.root / name for name in ("old", "backup", "new"))
        original = legacy_bytes()
        source.write_bytes(original)
        with patch.object(store, "_extend", side_effect=ValueError("synthetic")):
            with self.assertRaises(ValueError):
                store.migrate_file(source, backup, target, "game-a")
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(backup.read_bytes(), original)
        self.assertFalse(target.exists())

    def test_unknown_or_damaged_version_is_not_migrated(self):
        db = sqlite3.connect(":memory:")
        try:
            db.deserialize(legacy_bytes())
            db.execute("PRAGMA user_version=99")
            unknown = db.serialize()
        finally:
            db.close()
        for data in (b"not a database", unknown):
            with self.subTest(length=len(data)):
                source = self.root / ("source-" + str(len(data)))
                source.write_bytes(data)
                backup = self.root / ("backup-" + str(len(data)))
                target = self.root / ("target-" + str(len(data)))
                with self.assertRaises(ValueError):
                    store.migrate_file(source, backup, target, "game-a")
                self.assertEqual(source.read_bytes(), data)
                self.assertFalse(backup.exists())
                self.assertFalse(target.exists())

    def test_sessions_actions_annotations_models_and_explicit_training(self):
        session = self.db.add("session", {"method": "manual"})
        observation = self.db.add("observation", {"frame": 1}, session_id=session)
        action = self.db.add("action", {"direction": "left"}, session_id=session,
                             parent_id=observation, ordinal=0, origin="observed")
        self.db.add("action", {"direction": "right"}, session_id=session,
                    parent_id=observation, ordinal=1)
        outcome = self.db.add("outcome", {"success": True}, session_id=session)
        self.db.add("annotation", {"label": "reviewed"}, session_id=session, parent_id=action)
        model = self.db.add("model_version", {"version": "v1"})
        self.db.add("evaluation", {"score": 0.5}, parent_id=model)
        self.assertEqual(len(self.db.list_items(kind="action", session_id=session)), 2)
        self.assertEqual(self.db.samples(), ())
        with self.assertRaises(ValueError):
            self.db.confirm_sample(action, expected_revision=1)
        digest = self.db.sample_source(action)["sha256"]
        sample = self.db.confirm_sample(action, expected_revision=1, source_sha256=digest,
                                        reviewer="Synthetic reviewer", confirmed=True)
        self.assertTrue(self.db.update(action, {"direction": "up"}, expected_revision=1))
        self.assertFalse(self.db.update(action, {"direction": "up"}, expected_revision=2))
        self.assertEqual(self.db.samples(), ((sample, action, 1, {"direction": "left"}),))
        with self.assertRaises(ValueError):
            self.db.update(action, {}, expected_revision=1)
        self.assertEqual(self.db.get(outcome)["kind"], "outcome")
        restored = store.LearningStore.from_zip(self.db.export_zip(), "game-a")
        self.addCleanup(restored.close)
        self.assertEqual(restored.list_items(), self.db.list_items())
        self.assertEqual(restored.samples(), self.db.samples())
        self.assertEqual(restored.history(), self.db.history())

    def test_transaction_rollback_and_relationships(self):
        session = self.db.add("session", {})
        observation = self.db.add("observation", {}, session_id=session)
        before = self.db.to_bytes()
        with self.assertRaises(ValueError):
            with self.db.transaction():
                self.db.add("action", {}, session_id=session, parent_id=observation, ordinal=0)
                self.db.add("action", {}, session_id=session, parent_id=observation, ordinal=0)
        self.assertEqual(self.db.to_bytes(), before)
        other = self.db.add("session", {})
        with self.assertRaises(ValueError):
            self.db.add("action", {}, session_id=other, parent_id=observation, ordinal=0)
        with self.assertRaises(ValueError):
            self.db.add("annotation", {}, session_id=session, parent_id=other)
        self.assertEqual(self.db.list_items(kind="action"), ())

    def test_json_jsonl_and_record_zip_do_not_promote(self):
        raw = '{"n":1}\n{"n":2}\n'.encode()
        self.assertEqual(self.db.import_records(raw, format="jsonl"), 2)
        envelopes = json.loads(self.db.export_records(format="json"))
        self.assertEqual([r["payload"]["n"] for r in envelopes], [1, 2])
        other = store.LearningStore.create("game-b")
        self.addCleanup(other.close)
        self.assertEqual(store.import_record_zip(other, store.export_record_zip(self.db, format="jsonl")), 2)
        self.assertEqual(other.export_records(format="jsonl"), self.db.export_records(format="jsonl"))
        self.assertEqual(other.samples(), ())
        self.assertEqual(other.import_records(b'[{"n":3}]', format="json"), 1)
        for invalid in (b'{"x":1,"x":2}', b'{"x":NaN}', b'\xff'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                other.import_records(invalid, format="json")
        self.assertEqual(len(json.loads(other.export_records(format="json"))), 3)

    def test_existing_learning_zip_is_preserved_without_training(self):
        from shadowplayer_worker.learning.learning_package import save_package
        from shadowplayer_worker.learning.play_style import PlayStyle

        policy = PlayStyle()
        for i in range(12):
            policy.record(float(i), -10.0 if i % 2 else 10.0, 20.0, -1 if i % 2 else 1)
        self.assertTrue(policy.train())
        path = self.root / "project.zip"
        save_package(policy, path)
        original = path.read_bytes()
        ident = store.import_learning_zip(self.db, original)
        self.assertEqual(self.db.samples(), ())
        self.assertEqual(store.export_learning_zip(self.db, ident), original)
        self.db.update(ident, {"note": "edited"}, expected_revision=1)
        self.assertEqual(store.export_learning_zip(self.db, ident), original)
        with self.assertRaises(ValueError):
            store.import_learning_zip(self.db, b"invalid")
        restored = store.LearningStore.from_zip(self.db.export_zip(), "game-a")
        self.addCleanup(restored.close)
        self.assertEqual(store.export_learning_zip(restored, ident), original)

    def test_archive_rejects_unexpected_members_and_wrong_game(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("../records.json", "{}")
        with self.assertRaises(ValueError):
            store.import_record_zip(self.db, output.getvalue())
        with self.assertRaises(ValueError):
            store.LearningStore.from_zip(self.db.export_zip(), "game-b")
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("records.json", "{}")
            archive.writestr("extra", "{}")
        with self.assertRaises(ValueError):
            store.import_record_zip(self.db, output.getvalue())

    def test_snapshot_is_exclusive_and_migration_rejects_sidecars(self):
        target = self.root / "snapshot.sqlite3"
        self.db.save_new(target)
        original = target.read_bytes()
        with self.assertRaises(OSError):
            self.db.save_new(target)
        self.assertEqual(target.read_bytes(), original)
        source = self.root / "legacy.sqlite3"
        source.write_bytes(legacy_bytes())
        (self.root / "legacy.sqlite3-wal").write_bytes(b"synthetic")
        with self.assertRaises(ValueError):
            store.migrate_file(source, self.root / "backup", self.root / "new", "game-a")
        self.assertFalse((self.root / "backup").exists())

    def test_rejects_schema_tampering_and_nonfinite_values(self):
        raw = self.db.to_bytes()
        db = sqlite3.connect(":memory:")
        try:
            db.deserialize(raw)
            db.execute("CREATE TABLE unexpected (value TEXT)")
            db.commit()
            tampered = db.serialize()
        finally:
            db.close()
        with self.assertRaises(ValueError):
            store.LearningStore.from_bytes(tampered, "game-a")
        with self.assertRaises(ValueError):
            self.db.add("session", {"value": float("inf")})
        self.assertEqual(self.db.list_items(), ())


    def test_jsonl_preserves_unicode_separators_and_cr_lf(self):
        values = [{"text": "a\u0085b\u2028c\u2029d"}, {"text": "last"}]
        raw = (json.dumps(values[0], ensure_ascii=False) + "\r\n" +
               json.dumps(values[1], ensure_ascii=False) + "\r").encode("utf-8")
        self.assertEqual(self.db.import_records(raw, format="jsonl"), 2)
        exported = [json.loads(line) for line in
                    self.db.export_records(format="jsonl").decode("utf-8").split("\n") if line]
        self.assertEqual([row["payload"] for row in exported], values)
        self.assertEqual(self.db.samples(), ())

    def test_review_requires_observed_exact_revision_and_explicit_reviewer(self):
        session = self.db.add("session", {})
        for origin in ("manual", "external", "unknown"):
            item = self.db.add("observation", {"n": 1}, session_id=session, origin=origin)
            with self.assertRaises(ValueError):
                self.db.sample_source(item)
            with self.assertRaises(ValueError):
                self.db.confirm_sample(item, expected_revision=1, source_sha256="0" * 64,
                                       reviewer="Reviewer", confirmed=True)
        item = self.db.add("observation", {"n": 2}, session_id=session, origin="observed")
        digest = self.db.sample_source(item)["sha256"]
        for args in (dict(source_sha256=digest, reviewer="Reviewer", confirmed=False),
                     dict(source_sha256=digest, reviewer="", confirmed=True),
                     dict(source_sha256="0" * 64, reviewer="Reviewer", confirmed=True)):
            with self.assertRaises(ValueError):
                self.db.confirm_sample(item, expected_revision=1, **args)
        self.db.update(item, {"n": 3}, expected_revision=1)
        with self.assertRaises(ValueError):
            self.db.confirm_sample(item, expected_revision=2, source_sha256=digest,
                                   reviewer="Reviewer", confirmed=True)
        self.assertEqual(self.db.samples(), ())

    def test_audit_binds_item_relationships_and_sample_source(self):
        session = self.db.add("session", {})
        other = self.db.add("session", {})
        observation = self.db.add("observation", {"n": 1}, session_id=session, origin="observed")
        action = self.db.add("action", {"n": 2}, session_id=session,
                             parent_id=observation, ordinal=0, origin="observed")
        self.db.confirm_sample(action, expected_revision=1, source_sha256=self.db.sample_source(action)["sha256"],
                               reviewer="Reviewer", confirmed=True)
        original = self.db.to_bytes()
        for sql, params in (
            ("UPDATE items SET session_id=? WHERE id=?", (other, observation)),
            ("UPDATE items SET ordinal=? WHERE id=?", (1, action)),
            ("UPDATE items SET origin=? WHERE id=?", ("manual", action)),
            ("UPDATE samples SET source_id=?", (observation,)),
            ("UPDATE samples SET source_revision=?", ("invalid",)),
        ):
            db = sqlite3.connect(":memory:")
            try:
                db.deserialize(original)
                db.execute(sql, params)
                db.commit()
                damaged = db.serialize()
            finally:
                db.close()
            with self.subTest(sql=sql), self.assertRaises(ValueError):
                store.LearningStore.from_bytes(damaged, "game-a")

    def test_manual_documents_revisions_are_separate_and_portable(self):
        game_id = "0123456789abcdef0123456789abcdef"
        manual = store.LearningStore.create_manual(game_id)
        self.addCleanup(manual.close)
        self.assertEqual(manual.read_document("knowledge"), (0, None))
        self.assertEqual(manual.read_document("video"), (0, None))
        self.assertEqual(manual.write_document("knowledge", 0, {"b": 2, "a": "手動"}, "Initial"), 1)
        self.assertEqual(manual.write_document("knowledge", 1, {"a": "手動", "b": 2}, "No change"), 1)
        self.assertEqual(manual.write_document("knowledge", 1, {"a": "修訂"}, "Revision"), 2)
        self.assertEqual(manual.write_document("video", 0, {"notes": []}, "Video notes"), 1)
        with self.assertRaises(ValueError):
            manual.write_document("knowledge", 1, {}, "Conflict")
        self.assertEqual([v["revision"] for v in manual.document_history("knowledge")], [1, 2])
        self.assertEqual(manual.document_history("knowledge")[0]["value"], {"a": "手動", "b": 2})
        self.assertEqual(manual.samples(), ())
        self.assertEqual(manual.export_records(format="json"), b"[]")
        self.assertEqual(store.discover_game_id(manual.to_bytes()), game_id)
        for _ in range(8):
            restored = store.LearningStore.from_zip(manual.export_zip(), game_id)
            try:
                self.assertEqual(restored.read_document("knowledge"), (2, {"a": "修訂"}))
                self.assertEqual(restored.document_history("video"), manual.document_history("video"))
                self.assertEqual(restored.samples(), ())
            finally:
                restored.close()
        for invalid in ("ABCDEF" * 5 + "AB", "../game", "game-a"):
            with self.assertRaises(ValueError):
                store.LearningStore.create_manual(invalid)
        with self.assertRaises(ValueError):
            store.discover_game_id(self.db.to_bytes())
        with self.assertRaises(ValueError):
            self.db.write_document("knowledge", 0, {}, "Legacy identity")

    def test_document_steps_are_bounded_private_and_do_not_replay_values(self):
        game = store.LearningStore.create_manual()
        self.addCleanup(game.close)
        game.write_document("knowledge", 0, {"private": "/secret/first"}, "Unrecognized /secret/first")
        game.add("session", {"private": "not a document"})
        game.write_document("video", 0, {"private": "clip"}, "Video review")
        game.write_document("knowledge", 1, {"private": "second"}, "Video review")
        game.write_document("video", 1, {"private": "third"}, "Video storage reference")
        game.write_document("video", 2, {"private": "fourth"}, "Independent video result")
        before = game.to_bytes()
        statements = []
        game._db.set_trace_callback(statements.append)
        try:
            with patch.object(game, "document_history", side_effect=AssertionError("expanded")), \
                 patch.object(game, "history", side_effect=AssertionError("expanded")), \
                 patch.object(store, "_replay_document", side_effect=AssertionError("replayed")):
                first = game.document_steps(limit=2)
                second = game.document_steps(before_seq=first["items"][-1]["seq"], limit=2)
                last = game.document_steps(before_seq=second["items"][-1]["seq"], limit=2)
        finally:
            game._db.set_trace_callback(None)
        self.assertEqual(first, {"items": [
            {"seq": 6, "domain": "video", "revision": 3, "action": "independent-result"},
            {"seq": 5, "domain": "video", "revision": 2, "action": "storage-reference"},
        ], "has_more": True})
        self.assertEqual(second, {"items": [
            {"seq": 4, "domain": "knowledge", "revision": 2, "action": "changed"},
            {"seq": 3, "domain": "video", "revision": 1, "action": "review"},
        ], "has_more": True})
        self.assertEqual(last, {"items": [
            {"seq": 1, "domain": "knowledge", "revision": 1, "action": "changed"},
        ], "has_more": False})
        self.assertTrue(all("LIMIT" in statement.upper() for statement in statements))
        self.assertNotIn("private", repr(first) + repr(second) + repr(last))
        self.assertNotIn("/secret", repr(first) + repr(second) + repr(last))
        self.assertEqual(game.to_bytes(), before)
        self.assertEqual(game.write_document("video", 3, {"private": "fourth"}, "No change"), 3)
        with self.assertRaises(ValueError):
            game.write_document("video", 2, {"private": "failed"}, "Conflict")
        self.assertEqual(game.to_bytes(), before)
        self.assertEqual(game.document_steps(before_seq=1), {"items": [], "has_more": False})

    def test_document_step_actions_are_exact_and_domain_bound(self):
        knowledge = ("create-game", "save", "delete", "create-field", "edit-field",
                     "delete-field", "new-profile", "copy-profile", "edit-profile",
                     "use-profile", "import", "restore")
        video = ("add-clip", "add-clips", "review-area", "add-mask", "remove-mask",
                 "analyze", "save-annotation", "confirm-observation", "reject-observation",
                 "save-configuration", "save-sync", "relink", "reload", "merge", "unlink",
                 "clear-cache", "delete-source", "recover-source")
        for domain, actions, other in (("knowledge", knowledge, "video"),
                                       ("video", video, "knowledge")):
            for action in actions:
                with self.subTest(domain=domain, action=action):
                    self.assertEqual(store._DOCUMENT_STEP_ACTIONS.get(
                        (domain, domain + ":" + action), "changed"), action)
                    self.assertEqual(store._DOCUMENT_STEP_ACTIONS.get(
                        (other, domain + ":" + action), "changed"), "changed")
                    self.assertEqual(store._DOCUMENT_STEP_ACTIONS.get(
                        (domain, domain + ":" + action + " "), "changed"), "changed")
        for domain, summary in (("knowledge", "Video review"), ("video", "knowledge:save"),
                                ("knowledge", "knowledge:unknown"), ("video", "video:unknown")):
            self.assertEqual(store._DOCUMENT_STEP_ACTIONS.get((domain, summary), "changed"), "changed")

        game = store.LearningStore.create_manual()
        self.addCleanup(game.close)
        game.write_document("knowledge", 0, {"private": 1}, "knowledge:create-game")
        game.write_document("video", 0, {"private": 2}, "video:add-clips")
        game.write_document("video", 1, {"private": 3}, "knowledge:save")
        self.assertEqual([row["action"] for row in game.document_steps()["items"]],
                         ["changed", "add-clips", "create-game"])

    def test_document_step_window_requires_exact_bounded_integers(self):
        game = store.LearningStore.create_manual()
        self.addCleanup(game.close)
        for value in (True, False, 0, -1, 51, 1.0, "1", None, store.MAX_ID + 1):
            with self.subTest(limit=value), self.assertRaises(ValueError):
                game.document_steps(limit=value)
        for value in (True, False, 0, -1, 1.0, "1", store.MAX_ID + 1):
            with self.subTest(before_seq=value), self.assertRaises(ValueError):
                game.document_steps(before_seq=value)
        self.assertEqual(game.document_steps(before_seq=store.MAX_ID, limit=50),
                         {"items": [], "has_more": False})

    def test_legacy_v2_document_steps_are_read_without_migration(self):
        game_id = "0123456789abcdef0123456789abcdef"
        db = store._connection()
        try:
            store._install(db, game_id)
            value = store._encode({"private": "旧資料"})
            envelope = store._document_encoded("video", 1, "Video review", value)
            db.execute("INSERT INTO user_documents VALUES (?,?,?,?)",
                       ("video", 1, "Video review", value))
            db.execute("INSERT INTO changes(entity,entity_id,revision,before_value,after_value) "
                       "VALUES (?,?,?,?,?)", ("document", 2, 1, None, envelope))
            original = db.serialize()
        finally:
            db.close()
        legacy = store.LearningStore.from_bytes(original, game_id)
        try:
            before = legacy.to_bytes()
            self.assertEqual(legacy.document_steps(),
                             {"items": [{"seq": 1, "domain": "video", "revision": 1,
                                         "action": "review"}], "has_more": False})
            self.assertEqual(legacy.to_bytes(), before)
            self.assertEqual(store._version(legacy._db), 2)
            self.assertEqual(legacy.document_history("video")[0]["value"], {"private": "旧資料"})
        finally:
            legacy.close()

    def test_document_numeric_types_are_distinct_revisions(self):
        manual = store.LearningStore.create_manual()
        self.addCleanup(manual.close)
        self.assertEqual(manual.write_document("knowledge", 0, {"n": 1}, "Integer"), 1)
        self.assertEqual(manual.write_document("knowledge", 1, {"n": 1.0}, "Float"), 2)
        self.assertEqual(manual.write_document("knowledge", 2, {"n": True}, "Boolean"), 3)
        history = manual.document_history("knowledge")
        self.assertEqual([type(row["value"]["n"]) for row in history], [int, float, bool])

    def test_history_rejects_type_changes_and_noncontiguous_sequences(self):
        self.db.import_records(b'{"n":1}', format="json")
        raw = self.db.to_bytes()
        for sql, params in (
            ("UPDATE records SET payload=?", ('{"n":true}',)),
            ("UPDATE records SET payload=?", ('{"n":1.0}',)),
            ("UPDATE changes SET seq=?", (-1,)),
            ("UPDATE changes SET seq=?", (2,)),
        ):
            db = sqlite3.connect(":memory:")
            try:
                db.deserialize(raw)
                db.execute(sql, params)
                db.commit()
                damaged = db.serialize()
            finally:
                db.close()
            with self.subTest(sql=sql, params=params), self.assertRaises(ValueError):
                store.LearningStore.from_bytes(damaged, "game-a")

    def test_document_transaction_rolls_back_all_revisions(self):
        manual = store.LearningStore.create_manual()
        self.addCleanup(manual.close)
        before = manual.to_bytes()
        with self.assertRaises(ValueError):
            with manual.transaction():
                manual.write_document("knowledge", 0, {"n": 1}, "Initial")
                manual.write_document("knowledge", 0, {"n": 2}, "Conflict")
        self.assertEqual(manual.to_bytes(), before)
        self.assertEqual(manual.document_history("knowledge"), [])

    def test_storage_rejects_hardlinked_source_and_preserves_backup(self):
        source, alias, backup, target = (self.root / name for name in ("source", "alias", "backup", "target"))
        original = legacy_bytes()
        source.write_bytes(original)
        try:
            os.link(source, alias)
        except OSError:
            self.skipTest("Hard links are unavailable on this filesystem")
        with self.assertRaises(ValueError):
            store.migrate_file(source, backup, target, "game-a")
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(alias.read_bytes(), original)
        self.assertFalse(backup.exists())
        self.assertFalse(target.exists())

    def test_storage_rejects_sensitive_paths_sidecars_and_overwrite(self):
        with self.assertRaises(ValueError):
            self.db.save_new(self.root / ".env")
        with self.assertRaises(ValueError):
            self.db.save_new(self.root / "snapshot.sqlite3-wal")
        target = self.root / "snapshot.sqlite3"
        target.write_bytes(b"unchanged")
        with self.assertRaises(OSError):
            self.db.save_new(target)
        self.assertEqual(target.read_bytes(), b"unchanged")
        target.unlink()
        (self.root / "snapshot.sqlite3-journal").write_bytes(b"synthetic")
        with self.assertRaises(ValueError):
            self.db.save_new(target)
        self.assertFalse(target.exists())


# OpenAI-Codex_Store56
# OpenAI-Codex_StoreCompact56

class CompactDocumentTests(unittest.TestCase):
    """Synthetic format, recovery and storage bounds. OpenAI-Codex_StoreCompact56."""

    GAME = "0123456789abcdef0123456789abcdef"

    def legacy_v2(self):
        db = store._connection()
        try:
            store._install(db, self.GAME)
            value = {"notes": ["初稿"], "number": 1}
            encoded = store._encode(value)
            db.execute("INSERT INTO user_documents VALUES (?,?,?,?)", ("knowledge", 1, "Initial", encoded))
            db.execute("INSERT INTO changes(entity,entity_id,revision,before_value,after_value) "
                       "VALUES ('document',1,1,NULL,?)",
                       (store._document_encoded("knowledge", 1, "Initial", encoded),))
            return db.serialize()
        finally:
            db.close()

    def version(self, raw):
        db = sqlite3.connect(":memory:")
        try:
            db.deserialize(raw)
            return db.execute("PRAGMA user_version").fetchone()[0]
        finally:
            db.close()

    def test_small_edits_keep_reconstructible_bounded_history(self):
        session = store.LearningStore.create_manual(self.GAME)
        self.addCleanup(session.close)
        padding = "標" * 24000
        values = []
        for index in range(40):
            value = {"body": padding, "notes": [{"position": index, "active": bool(index % 2)}]}
            values.append(value)
            self.assertEqual(session.write_document("video", index, value, "Annotation"), index + 1)
            if index == 0:
                initial = len(session.to_bytes())
        raw = session.to_bytes()
        self.assertEqual(self.version(raw), 3)
        self.assertLess(len(raw), initial * 12)
        restored = store.LearningStore.from_zip(session.export_zip(), self.GAME)
        try:
            for revision in (1, 2, 31, 32, 33, 40):
                self.assertEqual(restored.read_document_revision("video", revision), values[revision - 1])
            with self.assertRaises(ValueError):
                restored.read_document_revision("video", 41)
            self.assertEqual(len(restored.document_history("video")), len(values))
        finally:
            restored.close()
        # Fixed labels and aggregate counts only, with no document content.
        print("STUDIO_COMPACT_SAMPLE revisions={} initial_bytes={} final_bytes={}".format(
            len(values), initial, len(raw)))

    def test_v2_read_noop_and_explicit_recoverable_migration(self):
        raw = self.legacy_v2()
        self.assertEqual(self.version(raw), 2)
        session = store.LearningStore.from_bytes(raw, self.GAME)
        try:
            self.assertEqual(session.read_document("knowledge")[0], 1)
            self.assertEqual(session.write_document("knowledge", 1, {"number": 1, "notes": ["初稿"]}, "No change"), 1)
            self.assertEqual(self.version(session.to_bytes()), 2)
            self.assertEqual(session.write_document("knowledge", 1, {"number": 1.0, "notes": ["修訂"]}, "Edit"), 2)
            self.assertEqual(self.version(session.to_bytes()), 3)
            self.assertIs(type(session.read_document_revision("knowledge", 1)["number"]), int)
            self.assertIs(type(session.read_document_revision("knowledge", 2)["number"]), float)
        finally:
            session.close()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, backup, destination = (root / name for name in ("old.sqlite3", "backup.sqlite3", "new.sqlite3"))
            source.write_bytes(raw)
            digest = store.migrate_compact_file(source, backup, destination, self.GAME)
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(backup.read_bytes(), raw)
            self.assertEqual(self.version(destination.read_bytes()), 3)
            self.assertEqual(hashlib.sha256(destination.read_bytes()).hexdigest(), digest)
            recovered = store.LearningStore.from_bytes(backup.read_bytes(), self.GAME)
            try:
                self.assertEqual(recovered.read_document("knowledge")[0], 1)
            finally:
                recovered.close()
            with self.assertRaises(OSError):
                store.migrate_compact_file(source, backup, destination, self.GAME)
            self.assertEqual(backup.read_bytes(), raw)

    def test_replay_rejects_tampering_and_expansion_limits(self):
        session = store.LearningStore.create_manual(self.GAME)
        self.addCleanup(session.close)
        session.write_document("knowledge", 0, {"padding": "x" * 2000, "n": 1}, "Initial")
        session.write_document("knowledge", 1, {"padding": "x" * 2000, "n": 1.0}, "Edit")
        raw = session.to_bytes()
        for field, value in (("sha256", "0" * 64), ("base_sha256", "0" * 64),
                             ("domain", "video"), ("format", "unknown"),
                             ("splice", [-1, 0, "x"]), ("splice", [0, 0, "x" * 5000000]),
                             ("splice", [0, 0, float("nan")])):
            db = sqlite3.connect(":memory:")
            try:
                db.deserialize(raw)
                entry = json.loads(db.execute(
                    "SELECT after_value FROM changes WHERE entity='document' AND revision=2").fetchone()[0])
                self.assertIn("splice", entry)
                entry[field] = value
                encoded = json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                db.execute("UPDATE changes SET after_value=? WHERE entity='document' AND revision=2", (encoded,))
                db.commit()
                damaged = db.serialize()
            finally:
                db.close()
            with self.subTest(field=field), self.assertRaises(ValueError):
                store.LearningStore.from_bytes(damaged, self.GAME)
        with patch.object(store, "MAX_REPLAY_BYTES", 100), self.assertRaises(ValueError):
            store.LearningStore.from_bytes(raw, self.GAME)
        with patch.object(store, "MAX_HISTORY_BYTES", 100), self.assertRaises(ValueError):
            session.document_history("knowledge")
        self.assertEqual(session.read_document_revision("knowledge", 2)["n"], 1.0)
        with self.assertRaises(ValueError):
            session.write_document("knowledge", 2, {"n": float("inf")}, "Invalid")
        self.assertEqual(session.to_bytes(), raw)


if __name__ == "__main__":
    unittest.main()
