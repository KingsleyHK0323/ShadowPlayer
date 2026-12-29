"""Synthetic coverage for explicit legacy-record exports.

OpenAI-Codex_LegacyRecords56
"""

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

_SOURCE = str(Path(__file__).resolve().parents[3] / "src" / "python")
if not sys.path or sys.path[0] != _SOURCE:
    sys.path.insert(0, _SOURCE)

from shadowplayer_worker.app.native_legacy_records import NativeLegacyRecords, _summary
from shadowplayer_worker.workspace import learning_store_v2 as store
from shadowplayer_worker.workspace import learning_workspace as workspace


class LegacyRecordsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "source.sqlite3"
        self.destination = self.root / "edit.jsonl"
        self.context = object()
        self.helper = NativeLegacyRecords()

    def make_source(self, version, data=b'{"n":1}\n'):
        game_id = "0123456789abcdef0123456789abcdef"
        if version == 2:
            db = store._connection()
            store._install(db, game_id)
            opened = store.LearningStore(db, game_id)
        else:
            opened = store.LearningStore.create(game_id)
        try:
            opened.import_records(data, format="jsonl")
            return opened.to_bytes()
        finally:
            opened.close()

    def request(self, destination=None):
        return json.dumps({"source": str(self.source),
                           "destination": str(destination) if destination else ""})

    def preview(self, destination=None, **overrides):
        options = dict(confirmed=False, check_root=lambda: self.root, context=self.context)
        options.update(overrides)
        return self.helper.preview(self.root, self.request(destination), **options)

    def save(self, ticket, **overrides):
        options = dict(confirmed=True, check_root=lambda: self.root, context=self.context)
        options.update(overrides)
        return self.helper.save(self.root, ticket, **options)

    def test_v2_v3_read_preview_and_explicit_new_copy(self):
        for version in (2, 3):
            with self.subTest(version=version):
                original = self.make_source(version)
                self.source.write_bytes(original)
                target = self.root / f"edit-{version}.jsonl"
                read_only = self.preview()
                self.assertEqual((read_only["source_version"], read_only["records"], read_only["ticket"]),
                                 (version, 1, ""))
                plan = self.preview(target)
                self.assertRegex(plan["ticket"], r"^[0-9a-f]{32}$")
                self.assertFalse(target.exists())
                self.assertEqual(self.source.read_bytes(), original)
                result = self.save(plan["ticket"])
                data = target.read_bytes()
                self.assertEqual(result, {"destination": str(target), "bytes": len(data),
                                          "sha256": hashlib.sha256(data).hexdigest()})
                self.assertEqual(plan["sha256"], result["sha256"])
                row = json.loads(data)
                self.assertEqual(row["payload"], {"n": 1})
                self.assertEqual(self.source.read_bytes(), original)
                with self.assertRaisesRegex(ValueError, "legacy_records_stale"):
                    self.save(plan["ticket"])

    def test_cancel_context_revocation_and_confirmation(self):
        self.source.write_bytes(self.make_source(3))
        ticket = self.preview(self.destination)["ticket"]
        self.assertEqual(self.helper.cancel(ticket, confirmed=False, context=self.context),
                         {"status": "cancelled"})
        with self.assertRaisesRegex(ValueError, "legacy_records_stale"):
            self.save(ticket)
        for options in ({"confirmed": False}, {"context": object()},
                        {"check_root": lambda: self.root.parent}):
            ticket = self.preview(self.destination)["ticket"]
            with self.assertRaisesRegex(ValueError, "legacy_records_stale"):
                self.save(ticket, **options)
        ticket = self.preview(self.destination)["ticket"]
        self.helper.revoke()
        with self.assertRaisesRegex(ValueError, "legacy_records_stale"):
            self.save(ticket)
        self.assertFalse(self.destination.exists())

    def test_changed_source_or_existing_destination_never_overwritten(self):
        self.source.write_bytes(self.make_source(2))
        ticket = self.preview(self.destination)["ticket"]
        self.source.write_bytes(self.make_source(2, b'{"n":2}\n'))
        with self.assertRaisesRegex(ValueError, "legacy_records_stale"):
            self.save(ticket)
        ticket = self.preview(self.destination)["ticket"]
        self.destination.write_bytes(b"existing")
        with self.assertRaisesRegex(ValueError, "legacy_records_stale"):
            self.save(ticket)
        self.assertEqual(self.destination.read_bytes(), b"existing")
        with self.assertRaisesRegex(ValueError, "legacy_records_invalid"):
            self.preview(self.destination)

    def test_invalid_paths_sidecars_and_unverified_database(self):
        self.source.write_bytes(self.make_source(3))
        for target in (self.root.parent / "outside.jsonl", self.root / ".." / "outside.jsonl",
                       self.root / "wrong.json", self.root / ".shadowplayer-studio" / "x.jsonl"):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "legacy_records_invalid"):
                self.preview(target)
        sidecar = Path(str(self.source) + "-wal")
        sidecar.write_bytes(b"synthetic")
        with self.assertRaisesRegex(ValueError, "legacy_records_invalid"):
            self.preview(self.destination)
        sidecar.unlink()
        self.source.write_bytes(b"not a database")
        with self.assertRaisesRegex(ValueError, "legacy_records_invalid"):
            self.preview(self.destination)
        self.assertFalse(self.destination.exists())

    def test_hardlinks_and_symlink_parents_are_rejected(self):
        self.source.write_bytes(self.make_source(3))
        link = self.root / "linked.sqlite3"
        try:
            os.link(self.source, link)
        except OSError:
            self.skipTest("Hard links unavailable")
        with self.assertRaisesRegex(ValueError, "legacy_records_invalid"):
            self.preview(self.destination)
        link.unlink()
        folder = self.root / "folder"
        folder.mkdir()
        alias = self.root / "alias"
        try:
            alias.symlink_to(folder, target_is_directory=True)
        except OSError:
            self.skipTest("Directory links unavailable")
        with self.assertRaisesRegex(ValueError, "legacy_records_invalid"):
            self.preview(alias / "edit.jsonl")

    def test_size_empty_and_summary_limits_do_not_issue_tickets(self):
        self.source.write_bytes(self.make_source(3))
        with patch.object(workspace, "MAX_DATA_BYTES", 1):
            self.assertEqual(self.preview(self.destination)["ticket"], "")
        self.source.write_bytes(self.make_source(3, b""))
        result = self.preview(self.destination)
        self.assertEqual((result["records"], result["bytes"], result["preview"], result["ticket"]),
                         (0, 0, "", ""))
        summary = _summary("line\n\u2028\x00" + "x" * 200, "manual")
        self.assertLessEqual(len(summary), 160)
        self.assertTrue(all(char.isprintable() for char in summary))

    def test_uncertain_write_consumes_ticket_without_retry(self):
        self.source.write_bytes(self.make_source(3))
        ticket = self.preview(self.destination)["ticket"]
        write = store._write_new
        state = {"changed": False}

        def change_after_write(path, data):
            write(path, data)
            state["changed"] = True

        def check_root():
            return self.root.parent if state["changed"] else self.root

        with patch.object(store, "_write_new", side_effect=change_after_write):
            with self.assertRaisesRegex(ValueError, "legacy_records_unknown"):
                self.save(ticket, check_root=check_root)
        self.assertTrue(self.destination.exists())
        with self.assertRaisesRegex(ValueError, "legacy_records_stale"):
            self.save(ticket)


# OpenAI-Codex_LegacyRecords56
