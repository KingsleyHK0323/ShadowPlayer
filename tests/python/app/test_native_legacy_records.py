"""Synthetic coverage for explicit legacy-record exports.

OpenAI-Codex_LegacyRecords56
OpenAI-Codex_AssessmentServiceAD
OpenAI-Codex_InventoryDataAI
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

from shadowplayer_worker.app.native_legacy_records import (
    NativeLegacyRecords, _assessment_id, _display_score, _display_version, _inventory, _summary,
)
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

    def test_inventory_counts_validated_items_without_exporting_them(self):
        game_id = "0123456789abcdef0123456789abcdef"
        expected = {"session": 1, "observation": 1, "action": 1, "outcome": 1,
                    "annotation": 1, "model_version": 1, "evaluation": 1,
                    "samples": 1, "changes": 9}
        for version in (2, 3):
            with self.subTest(version=version):
                opened = store.LearningStore.from_bytes(self.make_source(version), game_id)
                try:
                    session = opened.add("session", {"private": "session secret"})
                    observation = opened.add("observation", {"private": "observation secret"},
                                             session_id=session, origin="observed")
                    opened.add("action", {"private": "action secret"}, session_id=session,
                               parent_id=observation, ordinal=0)
                    opened.add("outcome", {"private": "outcome secret"}, session_id=session)
                    opened.add("annotation", {"private": "annotation secret"}, session_id=session,
                               parent_id=observation)
                    model = opened.add("model_version", {"version": "1.0", "private": "model secret"})
                    opened.add("evaluation", {"score": 0.5, "private": "evaluation secret"}, parent_id=model)
                    source = opened.sample_source(observation)
                    opened.confirm_sample(observation, expected_revision=1, source_sha256=source["sha256"],
                                          reviewer="private reviewer", confirmed=True)
                    output = opened.export_records(format="jsonl")
                    original = opened.to_bytes()
                finally:
                    opened.close()
                self.source.write_bytes(original)
                read_only = self.preview()
                self.assertEqual(read_only["inventory"], expected)
                self.assertEqual(read_only["game_id"], game_id)
                self.assertEqual(read_only["ticket"], "")
                self.assertEqual(read_only["records"], 1)
                self.assertEqual(read_only["inventory"]["model_version"],
                                 read_only["assessments"]["models_total"])
                self.assertEqual(read_only["inventory"]["evaluation"],
                                 read_only["assessments"]["evaluations_total"])
                self.assertNotIn("secret", json.dumps(read_only["inventory"]))
                self.assertNotIn("reviewer", json.dumps(read_only["inventory"]))
                self.assertEqual(self.source.read_bytes(), original)
                target = self.root / f"inventory-{version}.jsonl"
                plan = self.preview(target)
                self.assertEqual(plan["inventory"], expected)
                self.save(plan["ticket"])
                self.assertEqual(target.read_bytes(), output)
                self.assertEqual(set(json.loads(output)), {"$schema", "label", "kind", "payload"})
                self.assertNotIn(b"secret", output)
                self.assertEqual(self.source.read_bytes(), original)

    def test_inventory_zero_and_nonlegacy_only_never_issues_export_ticket(self):
        game_id = "0123456789abcdef0123456789abcdef"
        keys = {"session", "observation", "action", "outcome", "annotation",
                "model_version", "evaluation", "samples", "changes"}
        for version in (2, 3):
            with self.subTest(version=version):
                empty = self.make_source(version, b"")
                self.source.write_bytes(empty)
                plan = self.preview(self.destination)
                self.assertEqual(plan["inventory"], dict.fromkeys(keys, 0))
                self.assertEqual(plan["ticket"], "")
                self.assertEqual(self.source.read_bytes(), empty)
                opened = store.LearningStore.from_bytes(empty, game_id)
                try:
                    opened.add("session", {"private": "not a legacy record"})
                    changed = opened.to_bytes()
                finally:
                    opened.close()
                self.source.write_bytes(changed)
                plan = self.preview(self.destination)
                self.assertEqual(plan["inventory"]["session"], 1)
                self.assertEqual(plan["inventory"]["changes"], 1)
                self.assertEqual((plan["records"], plan["bytes"], plan["ticket"]), (0, 0, ""))
                self.assertFalse(self.destination.exists())
                self.assertEqual(self.source.read_bytes(), changed)

    def test_inventory_must_agree_with_assessments(self):
        game_id = "0123456789abcdef0123456789abcdef"
        opened = store.LearningStore.from_bytes(self.make_source(3), game_id)
        try:
            opened.add("model_version", {"version": "1.0"})
            with self.assertRaises(ValueError):
                _inventory(opened._db, {"models_total": 0, "evaluations_total": 0})
            with self.assertRaises(ValueError):
                _inventory(opened._db, {"models_total": 1, "evaluations_total": 1})
            self.assertEqual(_inventory(opened._db, {"models_total": 1, "evaluations_total": 0})["model_version"], 1)
        finally:
            opened.close()

    def test_assessments_are_bounded_read_only_and_do_not_change_jsonl(self):
        versions = ["v1.2", "V12345678.1.2.3", "1.2.3.4.5", "v1.0\n",
                    0, None, True, "v0", "2.3", "123456789"]
        display_versions = ["v1.2", "V12345678.1.2.3", None, None, None, None,
                            None, "v0", "2.3", None]
        scores = [1e12, None, True, 1.25, -1e12, 1e12 + 1, "0", False, 0, -0.5]
        display_scores = [1e12, None, None, 1.25, -1e12, None, None, None, 0, -0.5]
        game_id = "0123456789abcdef0123456789abcdef"
        for version in (2, 3):
            with self.subTest(version=version):
                baseline = self.make_source(version)
                opened = store.LearningStore.from_bytes(baseline, game_id)
                try:
                    expected_jsonl = opened.export_records(format="jsonl")
                    models = [opened.add("model_version", {"version": v, "private": "hidden"})
                              for v in versions]
                    evaluations = [opened.add("evaluation", {"score": score, "notes": "hidden"},
                                              parent_id=models[0]) for score in scores]
                    self.assertTrue(opened.update(models[-1], {"version": "changed-invalid"},
                                                  expected_revision=1))
                    self.assertTrue(opened.update(evaluations[-1], {"score": -0.5, "reviewed": True},
                                                  expected_revision=1))
                    original = opened.to_bytes()
                finally:
                    opened.close()
                self.source.write_bytes(original)
                destination = self.root / f"assessments-{version}.jsonl"
                plan = self.preview(destination)
                expected = {
                    "models_total": 10,
                    "evaluations_total": 10,
                    "recent_models": [
                        {"id": models[i], "revision": 2 if i == 9 else 1,
                         "version": display_versions[i]} for i in range(9, 1, -1)],
                    "recent_evaluations": [
                        {"id": evaluations[i], "revision": 2 if i == 9 else 1,
                         "model_id": models[0], "score": display_scores[i]}
                        for i in range(9, 1, -1)],
                }
                self.assertEqual(plan["assessments"], expected)
                self.assertNotIn("hidden", json.dumps(plan["assessments"]))
                self.assertFalse(destination.exists())
                self.assertEqual(self.source.read_bytes(), original)
                saved = self.save(plan["ticket"])
                self.assertEqual(destination.read_bytes(), expected_jsonl)
                self.assertEqual(saved["sha256"], hashlib.sha256(expected_jsonl).hexdigest())
                self.assertNotIn("assessments", json.loads(expected_jsonl))
                self.assertEqual(self.source.read_bytes(), original)

    def test_assessment_value_limits_and_empty_history(self):
        self.source.write_bytes(self.make_source(3))
        self.assertEqual(self.preview()["assessments"], {
            "models_total": 0, "evaluations_total": 0,
            "recent_models": [], "recent_evaluations": [],
        })
        for value in (True, False, "v1.0\n", "１２", "1.2.3.4.5", "123456789", None):
            with self.subTest(version=value):
                self.assertIsNone(_display_version(value))
        for value in (True, False, float("nan"), float("inf"), -float("inf"),
                      10 ** 1000, -1e12 - 1, "0", None):
            with self.subTest(score=value):
                self.assertIsNone(_display_score(value))
        self.assertEqual(_display_score(0), 0)
        self.assertEqual(_display_score(-1e12), -1e12)
        self.assertEqual(_display_score(1e12), 1e12)
        self.assertEqual(_display_version("V12345678.1.2.3"), "V12345678.1.2.3")
        self.assertEqual(_assessment_id((1 << 63) - 1), (1 << 63) - 1)
        for value in (True, 0, -1, 1 << 63, "1"):
            with self.subTest(identifier=value), self.assertRaises(ValueError):
                _assessment_id(value)

    def test_assessment_change_invalidates_preview_even_when_jsonl_is_unchanged(self):
        game_id = "0123456789abcdef0123456789abcdef"
        opened = store.LearningStore.from_bytes(self.make_source(3), game_id)
        try:
            model = opened.add("model_version", {"version": "1.0"})
            self.source.write_bytes(opened.to_bytes())
            ticket = self.preview(self.destination)["ticket"]
            self.assertTrue(opened.update(model, {"version": "1.1"}, expected_revision=1))
            changed = opened.to_bytes()
            self.source.write_bytes(changed)
        finally:
            opened.close()
        with self.assertRaisesRegex(ValueError, "legacy_records_stale"):
            self.save(ticket)
        self.assertFalse(self.destination.exists())
        self.assertEqual(self.source.read_bytes(), changed)
        with self.assertRaisesRegex(ValueError, "legacy_records_stale"):
            self.save(ticket)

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
