"""Offline tests for app-owned game-root and SQLite workspace storage. OpenAI-Codex_store36."""

import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.workspace import learning_workspace_store as store
from shadowplayer_worker.workspace.learning_workspace import (
    WorkspaceConflict,
    WorkspaceError,
    open_document,
    validate_document_text,
)


def _sqlite_binary_capabilities():
    connection = sqlite3.connect(":memory:")
    try:
        return (
            callable(getattr(connection, "serialize", None)),
            callable(getattr(connection, "deserialize", None)),
        )
    finally:
        connection.close()


SQLITE_HAS_SERIALIZE, SQLITE_HAS_DESERIALIZE = _sqlite_binary_capabilities()


def _requires_sqlite_binary(test_method):
    return unittest.skipUnless(
        SQLITE_HAS_SERIALIZE and SQLITE_HAS_DESERIALIZE,
        "This case requires Connection.serialize and Connection.deserialize",
    )(test_method)


class _ConnectionWithoutMethods:
    def __init__(self, connection, hidden_methods):
        self._connection = connection
        self._hidden_methods = frozenset(hidden_methods)

    def __getattr__(self, name):
        if name in self._hidden_methods:
            raise AttributeError(name)
        return getattr(self._connection, name)


class LearningWorkspaceStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "game-data"
        self.root.mkdir()
        self.database_path = self.root / "learning.sqlite3"

    def _database(self):
        return store.create_database(self.root, self.database_path)

    def _backup_bytes(self, document):
        self.assertIsNotNone(document.backup_path)
        return document.backup_path.read_bytes()

    def _serialize_changed_database(self, data, statement):
        connection = sqlite3.connect(":memory:")
        try:
            connection.deserialize(data)
            connection.execute(statement)
            connection.commit()
            return connection.serialize()
        finally:
            connection.close()

    def test_game_identity_is_opaque_and_distinguishes_same_folder_names(self):
        first = self.base / "first" / "game"
        second = self.base / "second" / "game"
        first.mkdir(parents=True)
        second.mkdir(parents=True)

        first_id = store.game_identity(first)
        self.assertEqual(first_id, store.game_identity(first.resolve()))
        self.assertNotEqual(first_id, store.game_identity(second))
        self.assertEqual(len(first_id), 64)
        self.assertNotIn(str(first), first_id)

    def test_register_create_roots_reject_duplicates_overlap_and_reserved_paths(self):
        child = self.root / "child"
        child.mkdir()
        other = self.base / "other" / "game-data"
        other.mkdir(parents=True)

        self.assertEqual(store.register_game_root(other, (self.root,)), other.resolve())
        with self.assertRaises(WorkspaceConflict):
            store.register_game_root(self.root, (self.root,))
        with self.assertRaises(WorkspaceConflict):
            store.register_game_root(child, (self.root,))
        with self.assertRaises(WorkspaceConflict):
            store.register_game_root(self.root, (child,))

        created = store.create_game_root(self.base, "second-game", (self.root,))
        self.assertTrue(created.is_dir())
        with self.assertRaises(WorkspaceConflict):
            store.create_game_root(self.root, "nested-game", (self.root,))
        with self.assertRaises(WorkspaceError):
            store.create_game_root(self.base, "../escape")
        with self.assertRaises(WorkspaceError):
            store.create_game_root(self.base, ".shadowplayer-backups")

        recovery = self.base / ".shadowplayer-trash"
        recovery.mkdir()
        with self.assertRaises(WorkspaceError):
            store.register_game_root(recovery)
        sensitive = self.base / "secrets"
        sensitive.mkdir()
        with self.assertRaises(WorkspaceError):
            store.register_game_root(sensitive)

    def test_transfer_path_rejects_any_open_root_overlap_and_allows_same_basename(self):
        external = self.base / "external"
        external.mkdir()
        external_file = external / "same.jsonl"
        external_file.write_text('{"value":1}\n', encoding="utf-8")
        same_name_other_root = self.base / "other" / "game-data"
        same_name_other_root.mkdir(parents=True)
        other_file = same_name_other_root / "same.jsonl"
        other_file.write_text('{"value":2}\n', encoding="utf-8")

        self.assertEqual(
            store.validate_transfer_path(external_file, (self.root,)),
            external_file.resolve(),
        )
        self.assertEqual(
            store.validate_transfer_path(other_file, (self.root,)),
            other_file.resolve(),
        )
        with self.assertRaises(WorkspaceError):
            store.validate_transfer_path(self.root / "inside.jsonl", (self.root,))
        with self.assertRaises(WorkspaceError):
            store.validate_transfer_path(self.base, (self.root,), directory=True)
        with self.assertRaises(WorkspaceError):
            store.validate_transfer_path(external_file, (self.root,), directory=True)
        with self.assertRaises(WorkspaceError):
            store.validate_transfer_path(external, (self.root,))

    def test_transfer_path_checks_local_reparse_components(self):
        outside = self.base / "external"
        outside.mkdir()
        link = self.base / "linked"
        try:
            os.symlink(outside, link, target_is_directory=True)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"directory symlinks are unavailable: {error}")
        with self.assertRaises(WorkspaceError):
            store.validate_transfer_path(link / "out.jsonl", ())

    @_requires_sqlite_binary
    def test_create_open_and_validate_use_only_the_fixed_schema(self):
        document = self._database()
        self.assertEqual(document.root, self.root.resolve())
        self.assertEqual(document.path, self.database_path.resolve())
        self.assertEqual(document.rows, ())
        original = self.database_path.read_bytes()
        self.assertEqual(store.validate_database_bytes(original), ())
        reopened = store.open_database(self.root, self.database_path)
        self.assertEqual(reopened.rows, ())
        self.assertEqual(reopened.snapshot.sha256, document.snapshot.sha256)
        self.assertIsNone(reopened.backup_path)
        with self.assertRaises(FileExistsError):
            store.create_database(self.root, self.database_path)
        self.assertEqual(self.database_path.read_bytes(), original)

    def test_database_target_must_be_local_contained_and_have_supported_suffix(self):
        external = self.base / "outside.sqlite3"
        with self.assertRaises(WorkspaceError):
            store.create_database(self.root, external)
        with self.assertRaises(WorkspaceError):
            store.create_database(self.root, self.root / "bad.db")
        with self.assertRaises(WorkspaceError):
            store.create_database(self.root, self.root / ".shadowplayer-backups" / "hidden.sqlite3")

        credential_path = self.root / "secret.sqlite3"
        with self.assertRaises(WorkspaceError):
            store.create_database(self.root, credential_path)

    def test_missing_sqlite_binary_methods_fail_cleanly_without_disabling_json_workspaces(self):
        scenarios = (
            frozenset({"serialize"}),
            frozenset({"deserialize"}),
            frozenset({"serialize", "deserialize"}),
        )
        for index, hidden_methods in enumerate(scenarios):
            with self.subTest(hidden_methods=tuple(sorted(hidden_methods))):
                root = self.base / f"missing-sqlite-method-{index}"
                root.mkdir()
                existing = root / "existing.sqlite3"
                original_bytes = b"SQLite format 3\x00" + bytes(128)
                existing.write_bytes(original_bytes)
                new_database = root / "new.sqlite3"
                json_path = root / "sample.json"
                jsonl_path = root / "sample.jsonl"
                json_path.write_text('{"ok":true}', encoding="utf-8")
                jsonl_path.write_bytes(b'{"row":1}\n')

                effective_serialize = (
                    SQLITE_HAS_SERIALIZE and "serialize" not in hidden_methods
                )
                effective_deserialize = (
                    SQLITE_HAS_DESERIALIZE and "deserialize" not in hidden_methods
                )
                creation_diagnostic = (
                    "serialize support" if not effective_serialize else "deserialize support"
                )
                original_connect = store.sqlite3.connect

                def connect_without_methods(*args, **kwargs):
                    connection = original_connect(*args, **kwargs)
                    return _ConnectionWithoutMethods(connection, hidden_methods)

                with patch.object(
                    store.sqlite3,
                    "connect",
                    side_effect=connect_without_methods,
                ):
                    with self.assertRaisesRegex(WorkspaceError, creation_diagnostic):
                        store.create_database(root, new_database)
                    self.assertFalse(new_database.exists())

                    with self.assertRaises(WorkspaceError) as open_error:
                        store.open_database(root, existing)
                    if not effective_deserialize:
                        self.assertIn("deserialize support", str(open_error.exception))

                    json_document = open_document(root, json_path)
                    jsonl_document = open_document(root, jsonl_path)
                    self.assertEqual(json_document.text, '{"ok":true}')
                    self.assertEqual(jsonl_document.text, '{"row":1}\n')
                    self.assertEqual(validate_document_text(json_document.text, ".json"), ())
                    self.assertEqual(validate_document_text(jsonl_document.text, ".jsonl"), ())

                self.assertEqual(existing.read_bytes(), original_bytes)
                self.assertEqual(
                    {entry.name for entry in root.iterdir()},
                    {"existing.sqlite3", "sample.json", "sample.jsonl"},
                )
                self.assertFalse((root / ".shadowplayer-backups").exists())

    def test_non_database_bytes_are_rejected_before_sqlite_binary_use(self):
        with self.assertRaises(WorkspaceError):
            store.validate_database_bytes(b"not a database")

    @_requires_sqlite_binary
    def test_database_bytes_reject_wrong_app_id_and_unknown_schema(self):
        document = self._database()
        data = self.database_path.read_bytes()
        wrong_app_id = self._serialize_changed_database(
            data, "PRAGMA application_id = 1",
        )
        with self.assertRaises(WorkspaceError):
            store.validate_database_bytes(wrong_app_id)
        wrong_version = self._serialize_changed_database(
            data, "PRAGMA user_version = 99",
        )
        with self.assertRaises(WorkspaceError):
            store.validate_database_bytes(wrong_version)
        extra_object = self._serialize_changed_database(
            data, "CREATE TABLE unexpected(value TEXT)",
        )
        with self.assertRaises(WorkspaceError):
            store.validate_database_bytes(extra_object)
        sqlite_lookalike = self._serialize_changed_database(
            data, "CREATE TABLE sqliteX_hidden(value TEXT)",
        )
        with self.assertRaises(WorkspaceError):
            store.validate_database_bytes(sqlite_lookalike)

    @_requires_sqlite_binary
    def test_database_bytes_and_path_reject_trailing_non_page_data(self):
        self._database()
        original = self.database_path.read_bytes()
        connection = sqlite3.connect(":memory:")
        try:
            connection.deserialize(original)
            page_size = connection.execute("PRAGMA page_size").fetchone()[0]
            page_count = connection.execute("PRAGMA page_count").fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(len(original), page_size * page_count)
        with self.assertRaises(WorkspaceError):
            store.validate_database_bytes(original + b"trailing-noise")

        self.database_path.write_bytes(original + b"trailing-noise")
        with self.assertRaises(WorkspaceError):
            store.validate_database_path(self.database_path)

    def test_database_bytes_are_bounded_before_sqlite_deserialization(self):
        with self.assertRaises(WorkspaceError):
            store.validate_database_bytes(b"x" * (store.MAX_DATABASE_BYTES + 1))

    @_requires_sqlite_binary
    def test_database_bytes_reject_malformed_payload_even_with_valid_sqlite_schema(self):
        document = self._database()
        store.insert_record(
            document, label="valid", kind="sample", payload={"value": 1},
        )
        current_bytes = self.database_path.read_bytes()
        corrupted = self._serialize_changed_database(
            current_bytes,
            "UPDATE records SET payload = '{\"value\":NaN}'",
        )
        with self.assertRaises(WorkspaceError):
            store.validate_database_bytes(corrupted)
        self.assertEqual(self.database_path.read_bytes(), current_bytes)

    def test_validate_database_path_accepts_missing_target_without_sqlite_binary(self):
        missing = self.base / "external" / "new.sqlite3"
        missing.parent.mkdir()
        self.assertEqual(
            store.validate_database_path(missing, allow_missing=True),
            missing.resolve(),
        )
        with self.assertRaises(WorkspaceError):
            store.validate_database_path(missing.with_suffix(".db"), allow_missing=True)

    @_requires_sqlite_binary
    def test_validate_database_path_rejects_wal_shm_and_journal_sidecars(self):
        self._database()
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = Path(str(self.database_path) + suffix)
            sidecar.write_bytes(b"synthetic sidecar")
            with self.subTest(sidecar=suffix), self.assertRaises(WorkspaceConflict):
                store.validate_database_path(self.database_path)
            with self.subTest(open_sidecar=suffix), self.assertRaises(WorkspaceConflict):
                store.open_database(self.root, self.database_path)
            sidecar.unlink()

    @_requires_sqlite_binary
    def test_insert_update_delete_keep_exact_backup_and_monotonic_local_ids(self):
        created = self._database()
        original = self.database_path.read_bytes()
        inserted = store.insert_record(
            created,
            label="  Round 1  ",
            kind=" signal ",
            payload={"dx": 0, "action": "wait", "nested": [True, None]},
        )
        self.assertEqual(inserted.rows[0].id, 1)
        self.assertEqual(inserted.rows[0].label, "Round 1")
        self.assertEqual(inserted.rows[0].kind, "signal")
        self.assertEqual(
            json.loads(inserted.rows[0].payload),
            {"action": "wait", "dx": 0, "nested": [True, None]},
        )
        self.assertEqual(self._backup_bytes(inserted), original)
        self.assertEqual(
            hashlib.sha256(self._backup_bytes(inserted)).hexdigest(),
            hashlib.sha256(original).hexdigest(),
        )

        before_update = self.database_path.read_bytes()
        updated = store.update_record(
            inserted,
            1,
            label="Round 1 reviewed",
            kind="reviewed",
            payload={"dx": -1},
        )
        self.assertEqual(updated.rows[0].payload, '{"dx":-1}')
        self.assertEqual(self._backup_bytes(updated), before_update)
        before_noop = self.database_path.read_bytes()
        backup_before_noop = updated.backup_path
        backup_files_before_noop = tuple(sorted(
            path.name for path in (self.root / ".shadowplayer-backups").iterdir()
        ))
        no_op = store.update_record(
            updated, 1, label="Round 1 reviewed", kind="reviewed", payload={"dx": -1},
        )
        self.assertIs(no_op, updated)
        self.assertEqual(self.database_path.read_bytes(), before_noop)
        self.assertEqual(no_op.backup_path, backup_before_noop)
        self.assertEqual(
            tuple(sorted(path.name for path in (self.root / ".shadowplayer-backups").iterdir())),
            backup_files_before_noop,
        )

        deleted = store.delete_record(updated, 1)
        self.assertEqual(deleted.rows, ())
        inserted_again = store.insert_record(
            deleted, label="Round 2", kind="signal", payload={"dx": 1},
        )
        self.assertGreater(inserted_again.rows[0].id, 1)

    @_requires_sqlite_binary
    def test_external_change_stales_document_without_overwriting_new_bytes(self):
        stale = self._database()
        first = store.insert_record(
            stale, label="First", kind="sample", payload={"n": 1},
        )
        current_bytes = self.database_path.read_bytes()
        with self.assertRaises(WorkspaceConflict):
            store.insert_record(
                stale, label="Stale", kind="sample", payload={"n": 2},
            )
        self.assertEqual(self.database_path.read_bytes(), current_bytes)
        self.assertEqual(first.rows[0].label, "First")

    @_requires_sqlite_binary
    def test_invalid_mutation_does_not_create_backup_or_change_database(self):
        document = self._database()
        original = self.database_path.read_bytes()
        with self.assertRaises(WorkspaceError):
            store.insert_record(
                document, label="Bad", kind="sample", payload={"not_finite": float("nan")},
            )
        self.assertEqual(self.database_path.read_bytes(), original)
        self.assertFalse((self.root / ".shadowplayer-backups").exists())

    @_requires_sqlite_binary
    def test_failed_atomic_replace_preserves_original_and_cleans_only_its_stage(self):
        document = self._database()
        original = self.database_path.read_bytes()
        with patch.object(store.os, "replace", side_effect=OSError("synthetic replace failure")):
            with self.assertRaises(OSError):
                store.insert_record(document, label="Would fail", kind="test", payload={"x": 1})
        self.assertEqual(self.database_path.read_bytes(), original)
        self.assertEqual(
            {path.name for path in self.root.iterdir()},
            {"learning.sqlite3", ".shadowplayer-backups"},
        )
        backups = tuple((self.root / ".shadowplayer-backups").iterdir())
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), original)

    @_requires_sqlite_binary
    def test_concurrent_writers_cannot_silently_replace_each_other(self):
        document = self._database()
        barrier = threading.Barrier(2)
        outcomes = []
        outcome_lock = threading.Lock()

        def add(label):
            barrier.wait()
            try:
                result = store.insert_record(
                    document, label=label, kind="concurrent", payload={"label": label},
                )
                outcome = ("ok", result)
            except WorkspaceConflict as error:
                outcome = ("conflict", error)
            with outcome_lock:
                outcomes.append(outcome)

        threads = [
            threading.Thread(target=add, args=("first",)),
            threading.Thread(target=add, args=("second",)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual(sorted(outcome[0] for outcome in outcomes), ["conflict", "ok"])
        reopened = store.open_database(self.root, self.database_path)
        self.assertEqual(len(reopened.rows), 1)

    @_requires_sqlite_binary
    def test_busy_write_lock_fails_immediately_without_replacing_or_backing_up(self):
        document = self._database()
        original = self.database_path.read_bytes()
        locked = threading.Event()
        release = threading.Event()
        errors = []

        def hold_lock():
            try:
                with store._exclusive_database_write(self.database_path):
                    locked.set()
                    release.wait(timeout=5)
            except Exception as error:
                errors.append(error)

        thread = threading.Thread(target=hold_lock)
        thread.start()
        self.assertTrue(locked.wait(timeout=5))
        try:
            with self.assertRaises(WorkspaceConflict):
                store.insert_record(
                    document, label="Blocked", kind="test", payload={"n": 1},
                )
            self.assertEqual(self.database_path.read_bytes(), original)
            self.assertFalse((self.root / ".shadowplayer-backups").exists())
        finally:
            release.set()
            thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])

    @_requires_sqlite_binary
    def test_json_and_jsonl_import_preserve_values_and_only_unwrap_exact_envelopes(self):
        document = self._database()
        envelope = {
            "$schema": store.DATABASE_RECORD_ENVELOPE,
            "label": "Exported row",
            "kind": "review",
            "payload": {"dx": -1, "name": "雪"},
        }
        near_envelope = dict(envelope, id=777)
        values = [
            {"timestamp": 1, "dx": 0, "action": "wait"},
            {"$schema": "another-schema", "all": ["fields", 2]},
            envelope,
            near_envelope,
            ["ordinary", {"nested": True}],
        ]
        json_path = self.root / "source.json"
        json_bytes = json.dumps(values, ensure_ascii=False).encode("utf-8")
        json_path.write_bytes(json_bytes)
        source_document = open_document(self.root, json_path)

        imported = store.import_json_records(
            document,
            json_path,
            expected_source_snapshot=source_document.snapshot,
        )
        self.assertEqual(json_path.read_bytes(), json_bytes)
        self.assertEqual(len(imported.rows), 5)
        self.assertEqual(imported.rows[0].label, "Imported record 1")
        self.assertEqual(imported.rows[0].kind, "json")
        self.assertEqual(json.loads(imported.rows[0].payload), values[0])
        self.assertEqual(imported.rows[2].label, "Exported row")
        self.assertEqual(imported.rows[2].kind, "review")
        self.assertEqual(json.loads(imported.rows[2].payload), envelope["payload"])
        self.assertEqual(json.loads(imported.rows[3].payload), near_envelope)
        self.assertEqual(json.loads(imported.rows[4].payload), values[4])

        jsonl_path = self.root / "source.jsonl"
        jsonl_values = [{"event": "left"}, {"event": "right", "count": 2}]
        jsonl_bytes = b"\r\n".join(
            json.dumps(value, ensure_ascii=False).encode("utf-8")
            for value in jsonl_values
        ) + b"\r\n"
        jsonl_path.write_bytes(jsonl_bytes)
        imported_again = store.import_json_records(imported, jsonl_path)
        self.assertEqual(jsonl_path.read_bytes(), jsonl_bytes)
        self.assertEqual(len(imported_again.rows), 7)
        self.assertEqual(json.loads(imported_again.rows[-1].payload), jsonl_values[-1])

    @_requires_sqlite_binary
    def test_jsonl_import_splits_only_crlf_cr_and_lf(self):
        document = self._database()
        payload = {"text": "line\u2028paragraph\u2029next\u0085end"}
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        source = self.root / "unicode.jsonl"
        source.write_bytes(encoded + b"\n" + json.dumps({"number": 2}).encode("utf-8"))

        imported = store.import_json_records(document, source)
        self.assertEqual(len(imported.rows), 2)
        self.assertEqual(json.loads(imported.rows[0].payload), payload)
        exported = self.base / "unicode-export.jsonl"
        store.export_database_jsonl(imported, exported)
        output_lines = re.split(r"\r\n|\r|\n", exported.read_text(encoding="utf-8").rstrip("\n"))
        self.assertEqual(len(output_lines), 2)
        restored = [json.loads(line) for line in output_lines]
        self.assertEqual(restored[0]["payload"], payload)

    @_requires_sqlite_binary
    def test_import_failure_and_source_change_leave_database_and_source_untouched(self):
        document = self._database()
        broken = self.root / "bad.jsonl"
        broken.write_bytes(b'{"ok":1}\ninvalid-json\n')
        original_db = self.database_path.read_bytes()
        original_source = broken.read_bytes()
        with self.assertRaises(WorkspaceError):
            store.import_json_records(document, broken)
        self.assertEqual(self.database_path.read_bytes(), original_db)
        self.assertEqual(broken.read_bytes(), original_source)
        self.assertFalse((self.root / ".shadowplayer-backups").exists())

        good = self.root / "good.json"
        good.write_text('{"before":true}', encoding="utf-8")
        real_serialize = store._serialize_mutation

        def mutate_source_then_serialize(data, operation):
            replacement = real_serialize(data, operation)
            good.write_text('{"after":true}', encoding="utf-8")
            return replacement

        with patch.object(store, "_serialize_mutation", side_effect=mutate_source_then_serialize):
            with self.assertRaises(WorkspaceConflict):
                store.import_json_records(document, good)
        self.assertEqual(self.database_path.read_bytes(), original_db)
        self.assertEqual(json.loads(good.read_text(encoding="utf-8")), {"after": True})
        self.assertFalse((self.root / ".shadowplayer-backups").exists())

    @_requires_sqlite_binary
    def test_import_rejects_source_changed_since_ui_snapshot(self):
        document = self._database()
        source = self.root / "reviewed.json"
        source.write_text('{"version":1}', encoding="utf-8")
        reviewed = open_document(self.root, source)
        original_db = self.database_path.read_bytes()
        source.write_text('{"version":2}', encoding="utf-8")

        with self.assertRaises(WorkspaceConflict):
            store.import_json_records(
                document,
                source,
                expected_source_snapshot=reviewed.snapshot,
            )
        self.assertEqual(self.database_path.read_bytes(), original_db)
        self.assertFalse((self.root / ".shadowplayer-backups").exists())

    @_requires_sqlite_binary
    def test_export_uses_exact_marker_no_local_ids_and_rejects_overwrite_or_other_roots(self):
        document = store.insert_record(
            self._database(),
            label="Export me",
            kind="sample",
            payload={"value": "雪\u2028data"},
        )
        other_root = self.base / "another-game"
        other_root.mkdir()
        destination = self.base / "backup.jsonl"
        exported = store.export_database_jsonl(
            document, destination, registered=(document.root, other_root),
        )
        self.assertEqual(exported, destination.resolve())
        envelope = json.loads(destination.read_text(encoding="utf-8"))
        self.assertEqual(
            set(envelope),
            {"$schema", "label", "kind", "payload"},
        )
        self.assertEqual(envelope["$schema"], store.DATABASE_RECORD_ENVELOPE)
        self.assertNotIn("id", envelope)
        self.assertEqual(envelope["payload"], {"value": "雪\u2028data"})

        protected = destination.read_bytes()
        with self.assertRaises(FileExistsError):
            store.export_database_jsonl(document, destination)
        self.assertEqual(destination.read_bytes(), protected)
        with self.assertRaises(WorkspaceError):
            store.export_database_jsonl(document, other_root / "cross.jsonl", (other_root,))

    @_requires_sqlite_binary
    def test_empty_database_exports_an_empty_jsonl_file(self):
        document = self._database()
        destination = self.base / "empty.jsonl"
        exported = store.export_database_jsonl(document, destination)
        self.assertEqual(exported.read_bytes(), b"")

    @_requires_sqlite_binary
    def test_database_path_sidecars_are_checked_by_generic_transfer_validation(self):
        self._database()
        sidecar = Path(str(self.database_path) + "-wal")
        sidecar.write_bytes(b"synthetic")
        with self.assertRaises(WorkspaceConflict):
            store.validate_transfer_path(self.database_path, ())
        sidecar.unlink()


if __name__ == "__main__":
    unittest.main()

# Signature: OpenAI-Codex_store36
# Layout: OpenAI-Codex_layout_architect
