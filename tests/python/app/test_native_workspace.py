# OpenAI-Codex_EditorExactU
"""Synthetic workspace session tests. OpenAI-Codex_WorkspaceData, OpenAI-Codex_RootSession."""

from dataclasses import replace
import hashlib
import json
import os
import stat
from types import SimpleNamespace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from shadowplayer_worker.app.native_workspace import NativeWorkspace, _root_token, _step_display_target
from shadowplayer_worker.workspace import learning_workspace_store as store
from shadowplayer_worker.workspace import learning_workspace_steps as steps


class NativeWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.parent = Path(self.temporary.name).resolve(strict=True)
        self.first = self.parent / "game-a"
        self.second = self.parent / "game-b"
        self.first.mkdir()
        self.second.mkdir()
        self.session = NativeWorkspace()
        self.addCleanup(self.session.close)

    def action(self, name, value="", confirmed=False):
        return self.session.handle("workspace_" + name, {"value": value, "confirmed": confirmed})

    def open_file(self, root, name):
        self.action("root_open", str(root))
        listing = self.action("files")
        return self.action("file_open", str(listing["files"].index(name)))

    # OpenAI-Codex_LegacyRecordsHost: Even rejected workspace operations revoke previews.
    def test_virtual_and_invalid_operations_revoke_record_preview(self):
        self.action("root_open", str(self.first))
        studio = self.session._studio_session()
        with patch.object(studio, "revoke_records", wraps=studio.revoke_records) as revoke:
            with self.assertRaises(ValueError):
                self.session.handle("workspace_virtual", {"value": "", "confirmed": False})
            revoke.assert_called_once_with()
            revoke.reset_mock()
            with self.assertRaises(ValueError):
                self.session.handle(None, {})
            revoke.assert_called_once_with()

    # OpenAI-Codex_StepMetrics: Project only the selected game's safe Step values.
    # OpenAI-Codex_RecordStepsAI: Real publications belong to Files, not a Studio game.
    def test_studio_file_publications_record_one_root_scoped_step_each(self):
        from shadowplayer_worker.workspace import learning_store_v2 as learning

        self.action("root_open", str(self.first))
        game_id = "0123456789abcdef0123456789abcdef"
        current = learning.LearningStore.create(game_id)
        try:
            current.import_records(b'{"n":1}\n', format="jsonl")
            source = self.first / "current.sqlite3"
            source.write_bytes(current.to_bytes())
        finally:
            current.close()
        legacy_db = learning._connection()
        try:
            learning._install(legacy_db, game_id)
            legacy = learning.LearningStore(legacy_db, game_id)
            old_bytes = legacy.to_bytes()
        finally:
            legacy_db.close()
        old = self.first / "old.sqlite3"
        old.write_bytes(old_bytes)
        output = self.first / "export.jsonl"
        backup = self.first / "backup.sqlite3"
        converted = self.first / "converted.sqlite3"

        def studio(action, value="", confirmed=False):
            return self.session.handle("workspace_studio", {
                "action": action, "value": value, "confirmed": confirmed,
            })

        plan = studio("records-preview", json.dumps({
            "source": str(source), "destination": str(output),
        }))
        self.assertEqual(plan["status"], "records_preview")
        saved = studio("records-save", plan["records"]["ticket"], True)
        self.assertEqual(saved["status"], "records_saved")
        self.assertTrue(output.is_file())
        plan = studio("migration-preview", json.dumps({
            "source": str(old), "backup": str(backup), "destination": str(converted),
        }))
        self.assertEqual(plan["status"], "preview")
        migrated = studio("migration-apply", plan["migration"]["ticket"], True)
        self.assertEqual(migrated["status"], "migrated")
        self.assertEqual(backup.read_bytes(), old_bytes)
        self.assertTrue(converted.is_file())
        self.assertEqual(old.read_bytes(), old_bytes)

        snapshot = self.action("files")
        self.assertEqual(len(snapshot["steps"]), 2)
        self.assertIn("database_export_jsonl | export.jsonl | saved", snapshot["steps"][0])
        self.assertIn("create_database | converted.sqlite3 | saved", snapshot["steps"][1])
        history = self.session._history.for_game(store.game_identity(self.first))
        self.assertEqual(history[1].before.count, 0)
        self.assertEqual(history[1].after.paths, ("backup.sqlite3", "converted.sqlite3"))
        self.assertEqual(history[1].count, 1)
        encoded = json.dumps(snapshot["step_changes"]) + json.dumps(snapshot["steps"])
        for private in (str(self.first), game_id, plan["migration"]["ticket"], saved["records"]["sha256"]):
            self.assertNotIn(private, encoded)
        self.action("root_open", str(self.second))
        self.assertEqual(self.action("files")["steps"], [])
        self.action("root_switch", "0")
        self.assertEqual(self.action("files")["steps"], snapshot["steps"])

    # OpenAI-Codex_WorkspaceStepsAQ: Verified exports belong to the Files root.
    def test_knowledge_export_records_once_and_only_after_confirmation(self):
        self.action("root_open", str(self.first))

        def knowledge(action, value="", edits=None):
            return self.session.handle("workspace_knowledge", {
                "action": action, "value": value, "edits": edits or {},
                "query": "", "filter": 0, "language": "en-US",
            })

        knowledge("new-game")
        review = knowledge("save", edits={"game-name": "Synthetic game"})
        game = knowledge("confirm", review["review_id"])["game_id"]
        self.assertTrue(game)
        output = self.first / "knowledge.json"
        # OpenAI-Codex_WorkspaceCancelAR: Cancel uses an empty value and retires the review.
        review = knowledge("review-export", str(output))
        self.assertTrue(review["reviewing"])
        self.assertTrue(review["can_confirm"])
        self.assertTrue(review["review_id"])
        cancelled = knowledge("cancel-review")
        self.assertFalse(cancelled["reviewing"])
        self.assertFalse(cancelled["can_confirm"])
        self.assertEqual(cancelled["review_id"], "")
        self.assertEqual(cancelled["notice"], "Review cancelled.")
        self.assertFalse(output.exists())
        # OpenAI-Codex_WorkspaceCancelAR: Inspect history without revoking the review.
        self.assertEqual(self.session._snapshot()["steps"], [])
        stale = knowledge("confirm", review["review_id"])
        self.assertEqual(stale["notice"], "The data changed. Refresh and review it again.")
        self.assertFalse(stale["can_confirm"])
        self.assertFalse(output.exists())
        self.assertEqual(self.action("files")["steps"], [])

        review = knowledge("review-export", str(output))
        self.assertTrue(review["reviewing"])
        self.assertTrue(review["can_confirm"])
        repository = self.session._studio._repository
        with patch.object(repository, "write_export", wraps=repository.write_export) as write:
            saved = knowledge("confirm", review["review_id"])
            self.assertTrue(output.is_file())
            exported = output.read_bytes()
            snapshot = self.session._snapshot()
            self.assertEqual(len(snapshot["steps"]), 1)
            self.assertIn("export_items | knowledge.json | saved", snapshot["steps"][0])
            replay = knowledge("confirm", review["review_id"])
            self.assertEqual(replay["notice"], "The data changed. Refresh and review it again.")
            self.assertFalse(replay["can_confirm"])
            write.assert_called_once()
        self.assertEqual(output.read_bytes(), exported)
        self.assertEqual(self.action("files")["steps"], snapshot["steps"])
        self.assertNotIn(str(self.first), json.dumps(snapshot["step_changes"]))
        self.assertNotIn(review["review_id"], json.dumps(snapshot["steps"]))
        self.action("root_open", str(self.second))
        self.assertEqual(self.action("files")["steps"], [])
        self.action("root_switch", "0")
        self.assertEqual(self.action("files")["steps"], snapshot["steps"])
        self.assertEqual(saved["game_id"], game)

    # OpenAI-Codex_WorkspaceStepsAQ: A failed publication cannot create a Step.
    def test_knowledge_export_failure_does_not_record(self):
        self.action("root_open", str(self.first))

        def knowledge(action, value="", edits=None):
            return self.session.handle("workspace_knowledge", {
                "action": action, "value": value, "edits": edits or {},
                "query": "", "filter": 0, "language": "en-US",
            })

        knowledge("new-game")
        review = knowledge("save", edits={"game-name": "Synthetic game"})
        knowledge("confirm", review["review_id"])
        output = self.first / "failed.json"
        # OpenAI-Codex_WorkspaceCancelAR: An uncertain write cannot reuse its review.
        review = knowledge("review-export", str(output))
        self.assertTrue(review["reviewing"])
        self.assertTrue(review["can_confirm"])
        repository = self.session._studio._repository
        with patch.object(repository, "write_export", side_effect=OSError("synthetic failure")) as write:
            result = knowledge("confirm", review["review_id"])
            self.assertEqual(result["notice"], "The write result is unknown. Refresh and check before continuing.")
            self.assertFalse(result["can_confirm"])
            replay = knowledge("confirm", review["review_id"])
            self.assertEqual(replay["notice"], "The data changed. Refresh and review it again.")
            self.assertFalse(replay["can_confirm"])
            write.assert_called_once()
        self.assertFalse(output.exists())
        self.assertTrue(self.session._studio._knowledge._uncertain)
        self.assertFalse(result["can_confirm"])
        self.assertEqual(self.action("files")["steps"], [])

    # OpenAI-Codex_WorkspaceStepsAQ: Eviction is attributed only after a record succeeds.
    def test_step_eviction_marks_only_the_evicted_root(self):
        self.action("root_open", str(self.first))
        self.action("root_open", str(self.second))
        self.session._history = steps.StepHistory(max_steps=2)
        pair = steps.path_snapshots(((None, "example.json"),))
        self.session._step("create_file", self.first, "example.json", pair)
        self.session._step("create_file", self.second, "example.json", pair)
        self.session._step("invalid action", self.second, "example.json", pair)
        self.assertNotIn("step_history_incomplete", self.action("files"))
        self.session._step("create_file", self.second, "another.json", pair)
        self.assertNotIn("step_history_incomplete", self.action("files"))
        self.action("root_switch", "0")
        self.assertIs(self.action("files")["step_history_incomplete"], True)
        self.action("root_switch", "1")
        self.assertNotIn("step_history_incomplete", self.action("files"))
        self.assertEqual(len(self.session._history._steps), 2)

    # OpenAI-Codex_RecordStepsAI: Uncertain and cancelled replies cannot publish history.
    def test_studio_file_steps_ignore_unconfirmed_unknown_and_invalid_results(self):
        self.action("root_open", str(self.first))
        studio = self.session._studio_session()
        valid = {"status": "records_saved", "records": {
            "destination": str(self.first / "export.jsonl"), "bytes": 1, "sha256": "a" * 64,
        }}
        cases = (
            ("records-save", False, valid),
            ("records-cancel", False, {"status": "cancelled"}),
            ("records-save", True, {"status": "records_stale"}),
            ("migration-apply", True, {"status": "migration_incomplete"}),
            ("migration-apply", False, {"status": "cancelled"}),
        )
        with patch.object(studio, "bind"), patch.object(self.session._history, "record") as record:
            for action, confirmed, reply in cases:
                with self.subTest(action=action, status=reply["status"]):
                    with patch.object(studio, "control", return_value=reply):
                        result = self.session.handle("workspace_studio", {
                            "action": action, "value": "", "confirmed": confirmed,
                        })
                    self.assertIs(result, reply)
            record.assert_not_called()
        snapshot = self.action("files")
        self.assertEqual(snapshot["steps"], [])
        self.assertNotIn("warning", snapshot)

    def test_studio_file_step_failure_preserves_completed_reply_and_root_boundary(self):
        self.action("root_open", str(self.first))
        self.action("root_open", str(self.second))
        self.action("root_switch", "0")
        studio = self.session._studio_session()
        reply = {"status": "records_saved", "records": {
            "destination": str(self.first / "export.jsonl"), "bytes": 1, "sha256": "a" * 64,
        }}
        request = {"action": "records-save", "value": "ticket", "confirmed": True}
        with patch.object(studio, "bind"), patch.object(studio, "control", return_value=reply) as control:
            for failure in (None, OSError("synthetic")):
                with self.subTest(failure=type(failure).__name__):
                    with patch.object(self.session._history, "record", side_effect=failure,
                                      return_value=None) as record:
                        self.assertIs(self.session.handle("workspace_studio", request), reply)
                    record.assert_called_once()
                    self.action("root_switch", "1")
                    other = self.action("files")
                    self.assertNotIn("warning", other)
                    self.assertEqual(other["steps"], [])
                    returned = self.action("root_switch", "0")
                    self.assertEqual(returned["warning"], "step_unavailable")
                    self.assertEqual(self.action("files")["warning"], "step_unavailable")
                    self.assertNotIn("warning", self.action("files"))
            self.assertEqual(control.call_count, 2)

        def changed_root(*args):
            self.session._root_index = 1
            return reply

        with patch.object(studio, "bind"), patch.object(studio, "control", side_effect=changed_root):
            try:
                self.assertIs(self.session.handle("workspace_studio", request), reply)
            finally:
                self.session._root_index = 0
        snapshot = self.action("files")
        self.assertEqual(snapshot["steps"], [])
        self.assertEqual(snapshot["warning"], "step_unavailable")

    # OpenAI-Codex_StepsWarningAJ: A completed publication survives a failed history write.
    def test_studio_completed_file_warning_is_root_scoped_and_not_consumed_by_switch(self):
        self.action("root_open", str(self.first))
        self.action("root_open", str(self.second))
        self.action("root_switch", "0")
        studio = self.session._studio_session()
        output = self.first / "completed.jsonl"
        reply = {"status": "records_saved", "records": {
            "destination": str(output), "bytes": 3, "sha256": "a" * 64,
        }}

        def completed(*args):
            with output.open("xb") as stream:
                stream.write(b"{}\n")
            return reply

        with patch.object(studio, "bind"), patch.object(studio, "control", side_effect=completed) as control, \
                patch.object(self.session._history, "record", side_effect=OSError("synthetic")) as record:
            result = self.session.handle("workspace_studio", {
                "action": "records-save", "value": "ticket", "confirmed": True,
            })
            self.assertIs(result, reply)
            control.assert_called_once()
            record.assert_called_once()
        self.assertEqual(output.read_bytes(), b"{}\n")
        other = self.action("root_switch", "1")
        self.assertNotIn("warning", other)
        self.assertNotIn("warning", self.action("files"))
        self.assertEqual(self.action("root_switch", "0")["warning"], "step_unavailable")
        self.assertEqual(self.action("files")["warning"], "step_unavailable")
        self.assertNotIn("warning", self.action("files"))
        self.assertEqual(output.read_bytes(), b"{}\n")
        self.assertEqual(self.session._snapshot()["steps"], [])

    def test_studio_file_step_rejects_external_or_malformed_paths(self):
        self.action("root_open", str(self.first))
        studio = self.session._studio_session()
        for path in (str(self.second / "outside.jsonl"), "relative.jsonl",
                     str(self.first / "wrong.sqlite3"), str(self.first / "bad\n.jsonl")):
            reply = {"status": "records_saved", "records": {
                "destination": path, "bytes": 1, "sha256": "a" * 64,
            }}
            with self.subTest(path=path), patch.object(studio, "bind"), \
                    patch.object(studio, "control", return_value=reply):
                result = self.session.handle("workspace_studio", {
                    "action": "records-save", "value": "ticket", "confirmed": True,
                })
                self.assertIs(result, reply)
            snapshot = self.action("files")
            self.assertEqual(snapshot["steps"], [])
            self.assertEqual(snapshot["warning"], "step_unavailable")

    def test_step_changes_include_same_length_jsonl_without_private_values(self):
        file = self.first / "private-file.jsonl"
        initial = '{"count":1,"password":"secret-before","name":"private-before"}\n'
        edited = '{"count":2,"password":"secret-afterx","name":"private-afterx"}\n'
        self.assertEqual(len(initial.encode("utf-8")), len(edited.encode("utf-8")))
        file.write_bytes(initial.encode("utf-8"))
        self.open_file(self.first, file.name)
        result = self.action("edit", edited)
        changes = result["step_changes"]
        self.assertEqual(len(changes), len(result["steps"]))
        change = changes[-1]
        self.assertEqual(change["number"], int(result["steps"][-1].split(":", 1)[0]))
        self.assertEqual(change["kind"], "jsonl_text")
        self.assertEqual(change["before"], [True, 1, len(initial.encode("utf-8")), 1])
        self.assertEqual(change["after"], [True, 1, len(edited.encode("utf-8")), 1])
        self.assertEqual(change["fields"], [["$[0].count", 1, 2]])
        self.assertTrue(change["limited"])
        encoded = json.dumps(changes)
        for private in ("password", "secret-before", "secret-afterx", "private-before", "private-afterx", file.name):
            self.assertNotIn(private, encoded)
        self.assertEqual(file.read_bytes(), initial.encode("utf-8"))
        unchanged = self.action("edit", edited)
        self.assertFalse(unchanged["changed"])
        self.assertEqual(unchanged["step_changes"], changes)
        discarded = self.action("discard", confirmed=True)
        self.assertEqual(discarded["step_changes"], changes)

    def test_step_changes_limit_fields_and_remain_separate_by_game(self):
        first = self.first / "data.json"
        second = self.second / "data.json"
        first.write_bytes(b'{"count":1,"score":1,"x":1,"y":1}')
        second.write_bytes(b'{"count":4}')
        self.open_file(self.first, first.name)
        edited = self.action("edit", '{"count":2,"score":2,"x":2,"y":2}')
        change = edited["step_changes"][-1]
        self.assertEqual(change["fields"], [["$.count", 1, 2], ["$.score", 1, 2], ["$.x", 1, 2]])
        self.assertTrue(change["limited"])
        self.action("discard", confirmed=True)
        opened = self.open_file(self.second, second.name)
        self.assertEqual(opened["step_changes"], [])
        other = self.action("edit", '{"count":5}')
        self.assertEqual(other["step_changes"][-1]["fields"], [["$.count", 4, 5]])
        self.assertFalse(other["step_changes"][-1]["limited"])
        self.action("discard", confirmed=True)
        restored = self.action("root_switch", "0")
        self.assertEqual(restored["step_changes"], edited["step_changes"])
        self.assertEqual(restored["steps"], edited["steps"])

    def test_roots_are_independent_and_dirty_navigation_is_rejected(self):
        (self.first / "data.json").write_text('{"count": 1}\n', encoding="utf-8")
        (self.second / "data.json").write_text('{"count": 2}\n', encoding="utf-8")
        initial = self.open_file(self.first, "data.json")
        self.assertEqual(initial["root_index"], 0)
        draft = self.action("edit", '{"count": 3}\n')
        self.assertTrue(draft["dirty"])
        self.assertTrue(draft["can_save"])
        self.assertIn("edit_draft", draft["steps"][0])
        with self.assertRaises(ValueError):
            self.action("root_open", str(self.second))
        self.assertEqual((self.first / "data.json").read_text(encoding="utf-8"), '{"count": 1}\n')
        cancelled = self.action("discard")
        self.assertTrue(cancelled["dirty"])
        self.assertEqual(cancelled["warning"], "confirmation_required")
        discarded = self.action("discard", confirmed=True)
        self.assertFalse(discarded["dirty"])
        self.assertEqual(discarded["steps"], draft["steps"])
        second = self.action("root_open", str(self.second))
        self.assertEqual(second["root_index"], 1)
        self.assertEqual(second["steps"], [])
        first = self.action("root_switch", "0")
        self.assertEqual(first["steps"], draft["steps"])

    def test_save_keeps_backup_and_rejects_external_change(self):
        file = self.first / "data.json"
        file.write_text('{"count": 1}\n', encoding="utf-8")
        self.open_file(self.first, file.name)
        self.action("edit", '{"count": 2}\n')
        denied = self.action("save", '{"count": 2}\n')
        self.assertTrue(denied["dirty"])
        saved = self.action("save", '{"count": 2}\n', confirmed=True)
        self.assertFalse(saved["dirty"])
        self.assertEqual(file.read_text(encoding="utf-8"), '{"count": 2}\n')
        self.assertTrue(any("save_text" in step for step in saved["steps"]))
        self.assertEqual(len(list((self.first / ".shadowplayer-backups").glob("*.bak"))), 1)
        unchanged = self.action("save", '{"count": 2}\n', confirmed=True)
        self.assertFalse(unchanged["changed"])
        self.assertEqual(unchanged["steps"], saved["steps"])
        self.action("edit", '{"count": 4}\n')
        file.write_text('{"count": 5}\n', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.action("save", '{"count": 4}\n', confirmed=True)
        self.assertEqual(file.read_text(encoding="utf-8"), '{"count": 5}\n')
        self.assertTrue(self.action("files")["dirty"])

    def test_create_trash_restore_and_path_boundaries(self):
        self.action("root_open", str(self.first))
        denied = self.action("new_json", "new.json")
        self.assertEqual(denied["warning"], "confirmation_required")
        self.assertFalse((self.first / "new.json").exists())
        created = self.action("new_json", "new.json", confirmed=True)
        self.assertEqual(created["file_name"], "new.json")
        with self.assertRaises(ValueError):
            self.action("new_json", "../outside.json", confirmed=True)
        self.assertFalse((self.parent / "outside.json").exists())
        (self.first / ".ssh").mkdir()
        with self.assertRaises(ValueError):
            self.action("new_json", ".ssh/hidden.json", confirmed=True)
        self.assertFalse((self.first / ".ssh" / "hidden.json").exists())
        with self.assertRaises((ValueError, OSError)):
            self.action("root_open", str(self.first / ".." / "game-b"))
        trashed = self.action("trash", confirmed=True)
        self.assertFalse((self.first / "new.json").exists())
        self.assertEqual(trashed["restore_target"], "new.json")
        self.assertTrue(any("move_to_recovery" in step for step in trashed["steps"]))
        restored = self.action("restore", confirmed=True)
        self.assertTrue((self.first / "new.json").exists())
        self.assertTrue(any("restore_recovery_item" in step for step in restored["steps"]))

    def test_root_creation_and_overlap_are_explicit(self):
        self.action("root_open", str(self.first))
        with self.assertRaises(ValueError):
            self.action("root_open", str(self.parent))
        target = (self.parent / "new-game").resolve()
        self.action("root_create", str(target))
        self.assertFalse(target.exists())
        result = self.action("root_create", str(target), confirmed=True)
        self.assertTrue(target.is_dir())
        self.assertEqual(result["root_index"], 1)
        self.assertEqual(result["workspace_path"], str(target.resolve(strict=True)))
        self.assertEqual(result["roots"][1], str(target.resolve(strict=True)))

    # OpenAI-Codex_RecordConfirmAP: A checked write must match the current database and row.
    def test_checked_record_targets_reject_stale_or_malformed_requests(self):
        first = self.first / "data.sqlite3"
        second = self.second / "data.sqlite3"
        store.create_database(self.first, first)
        store.create_database(self.second, second)
        initial = self.open_file(self.first, first.name)

        def checked(action, snapshot, value="", **overrides):
            params = {"value": value, "confirmed": True, "root_token": snapshot["root_token"],
                      "database": snapshot["file_name"], "record_id": None}
            params.update(overrides)
            return self.session.handle("workspace_checked_record_" + action, params)

        fields = {"label": "sample", "kind": "event", "payload": {"count": 1}}
        created = checked("create", initial, json.dumps(fields))
        self.assertTrue(created["changed"])
        first_id = int(created["records"][0].split(": ", 1)[0])
        fields["label"] = "other"
        created = checked("create", created, json.dumps(fields), record_id=first_id)
        second_id = int(created["records"][created["record_index"]].split(": ", 1)[0])
        self.assertNotEqual(first_id, second_id)
        selected = self.action("record", "0")
        self.assertEqual(int(selected["records"][0].split(": ", 1)[0]), first_id)
        before_rows = store.open_database(self.first, first).rows
        before_steps = selected["steps"]
        for action, overrides in (
            ("save", {"root_token": "0" * 64, "record_id": first_id}),
            ("save", {"database": "other.sqlite3", "record_id": first_id}),
            ("save", {"record_id": second_id}),
            ("save", {"record_id": True}),
            ("save", {"record_id": None}),
            ("delete", {"record_id": second_id}),
            ("delete", {"record_id": first_id, "confirmed": False}),
            ("delete", {"record_id": first_id, "extra": 1}),
            ("create", {"record_id": None}),
        ):
            with self.assertRaisesRegex(ValueError, "workspace_request"):
                checked(action, selected, json.dumps(fields) if action != "delete" else "", **overrides)
            self.assertEqual(store.open_database(self.first, first).rows, before_rows)
            self.assertEqual(self.session._snapshot()["steps"], before_steps)

        fields["payload"]["count"] = 2
        updated = checked("save", selected, json.dumps(fields), record_id=first_id)
        self.assertTrue(updated["changed"])
        self.assertEqual(json.loads(updated["document"]), fields)
        other = self.open_file(self.second, second.name)
        self.assertEqual(other["file_name"], selected["file_name"])
        with self.assertRaisesRegex(ValueError, "workspace_request"):
            checked("delete", selected, record_id=first_id)
        self.assertEqual(store.open_database(self.second, second).rows, ())
        selected = self.open_file(self.first, first.name)
        selected = self.action("record", "0")
        deleted = checked("delete", selected, record_id=first_id)
        self.assertTrue(deleted["changed"])
        self.assertEqual(len(store.open_database(self.first, first).rows), 1)
        self.assertEqual(store.open_database(self.first, first).rows[0].id, second_id)
        # A deleted row's index can be reused by another row.
        remaining = self.action("record", "0")
        self.assertEqual(remaining["record_index"], selected["record_index"])
        rows_after_delete = store.open_database(self.first, first).rows
        steps_after_delete = remaining["steps"]
        with self.assertRaisesRegex(ValueError, "workspace_request"):
            checked("delete", selected, record_id=first_id)
        self.assertEqual(store.open_database(self.first, first).rows, rows_after_delete)
        self.assertEqual(self.session._snapshot()["steps"], steps_after_delete)
    def test_sqlite_record_form_and_no_change(self):
        database = self.first / "data.sqlite3"
        store.create_database(self.first, database)
        initial = self.open_file(self.first, database.name)
        self.assertEqual(initial["records"], [])
        fields = {"label": "sample", "kind": "event", "payload": {"count": 1}}
        raw = json.dumps(fields)
        denied = self.action("record_create", raw)
        self.assertEqual(denied["warning"], "confirmation_required")
        created = self.action("record_create", raw, confirmed=True)
        self.assertEqual(len(created["records"]), 1)
        self.assertEqual(created["record_index"], 0)
        selected = self.action("record", "0")
        self.assertEqual(json.loads(selected["document"]), fields)
        same = self.action("record_save", raw, confirmed=True)
        self.assertFalse(same["changed"])
        self.assertEqual(same["steps"], created["steps"])
        fields["payload"]["count"] = 2
        updated = self.action("record_save", json.dumps(fields), confirmed=True)
        self.assertTrue(updated["changed"])
        self.assertEqual(json.loads(updated["document"]), fields)
        self.assertEqual(updated["step_changes"][-1]["kind"], "sqlite_row")
        self.assertEqual(updated["step_changes"][-1]["fields"], [["$.payload.count", 1, 2]])
        self.assertEqual(same["step_changes"], created["step_changes"])
        deleted = self.action("record_delete", confirmed=True)
        self.assertEqual(deleted["records"], [])
        self.assertTrue(any("database_row_delete" in step for step in deleted["steps"]))
        self.assertEqual(store.open_database(self.first, database).rows, ())

    def test_invalid_json_and_closed_session_do_not_write(self):
        file = self.first / "data.jsonl"
        file.write_bytes(b'{"count": 1}\n')
        self.open_file(self.first, file.name)
        draft = self.action("edit", '{"count":\n')
        self.assertEqual(draft["document"].encode("utf-8"), b'{"count":\n')
        rejected = self.action("save", '{"count":', confirmed=True)
        self.assertFalse(rejected["changed"])
        self.assertEqual(rejected["warning"], "invalid_document")
        after_failure = self.action("files")
        self.assertEqual(after_failure["steps"], draft["steps"])
        self.assertEqual(after_failure["document"].encode("utf-8"), b'{"count":\n')
        self.assertEqual(file.read_bytes(), b'{"count": 1}\n')
        discarded = self.action("discard", confirmed=True)
        self.assertFalse(discarded["dirty"])
        self.assertEqual(discarded["document"].encode("utf-8"), b'{"count": 1}\n')
        self.assertEqual(discarded["steps"], draft["steps"])
        self.session.close()
        with self.assertRaises(ValueError):
            self.action("files")
        self.assertTrue(draft["dirty"])

    def test_invalid_save_does_not_replace_draft_and_discard_reopens(self):
        file = self.first / "data.json"
        original = '{"count": 1}\n'
        file.write_bytes(original.encode("utf-8"))
        opened = self.open_file(self.first, file.name)
        rejected = self.action("save", '{"count":', confirmed=True)
        self.assertEqual(rejected["warning"], "invalid_document")
        self.assertFalse(rejected["changed"])
        self.assertEqual(rejected["document"], original)
        self.assertEqual(rejected["steps"], opened["steps"])
        self.assertFalse(rejected["dirty"])
        self.assertEqual(file.read_bytes(), original.encode("utf-8"))
        self.action("discard", confirmed=True)
        self.assertEqual(self.open_file(self.first, file.name)["document"], original)
        corrected = self.action("save", '{"count": 2}\n', confirmed=True)
        self.assertTrue(corrected["changed"])
        self.assertTrue(any("save_text" in step for step in corrected["steps"]))

    # OpenAI-Codex_EditorExactU: Preserve the full native draft across pages.
    def test_mixed_native_drafts_preserve_every_unedited_byte(self):
        cases = (
            ("mixed.json", '{\r\n  "first": "漢",\n  "second": 1\r}\n',
             '{\r\n  "first": "漢",\n  "second": 2\r}\n'),
            ("mixed.jsonl", '{"a":"漢"}\r\n{"b":1}\n{"c":3}\r{"d":4}',
             '{"a":"漢"}\r\n{"b":2}\n{"c":3}\r{"d":4}'),
        )
        untouched = self.first / "other.json"
        untouched.write_bytes(b'{"keep":true}\r\n')
        for name, original, draft in cases:
            with self.subTest(name=name):
                path = self.first / name
                before = b"\xef\xbb\xbf" + original.encode("utf-8")
                path.write_bytes(before)
                self.open_file(self.first, name)
                edited = self.action("edit", draft)
                self.assertEqual(edited["document"], draft)
                saved = self.action("save", draft, confirmed=True)
                self.assertTrue(saved["changed"])
                self.assertEqual(saved["document"], draft)
                self.assertEqual(path.read_bytes(), b"\xef\xbb\xbf" + draft.encode("utf-8"))
                self.assertEqual(untouched.read_bytes(), b'{"keep":true}\r\n')
        backups = tuple((self.first / ".shadowplayer-backups").glob("*.bak"))
        self.assertEqual(len(backups), len(cases))

    def test_bom_over_limit_preserves_session_and_can_be_corrected(self):
        path = self.first / "budget.json"
        original = b'\xef\xbb\xbf{"n":1}'
        path.write_bytes(original)
        self.open_file(self.first, path.name)
        draft = self.action("edit", '{"n":2}')
        limit = 4 * 1024 * 1024
        too_large = '{"n":3}' + " " * (limit - len('{"n":3}'))
        rejected = self.action("save", too_large, confirmed=True)
        self.assertFalse(rejected["changed"])
        self.assertEqual(rejected["warning"], "document_too_large")
        self.assertEqual(rejected["document"], draft["document"])
        self.assertEqual(rejected["steps"], draft["steps"])
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse((self.first / ".shadowplayer-backups").exists())
        corrected = self.action("save", '{"n":3}', confirmed=True)
        self.assertTrue(corrected["changed"])
        self.assertEqual(corrected["document"], '{"n":3}')
        self.assertEqual(path.read_bytes(), b'\xef\xbb\xbf{"n":3}')
        self.assertEqual(len(tuple((self.first / ".shadowplayer-backups").glob("*.bak"))), 1)

    def test_save_preserves_original_newline_style_without_adding_a_final_newline(self):
        cases = (
            (b'{"n":1}', '{"n":2}', b'{"n":2}'),
            (b'{"n":1}\r\n', '{"n":2}\n', b'{"n":2}\r\n'),
            (b'{"n":1}\n', '{"n":2}\r\n', b'{"n":2}\n'),
            (b'\xef\xbb\xbf{"n":1}\r', '{"n":2}\n', b'\xef\xbb\xbf{"n":2}\r'),
            (b'{"n":1}\r\n', '{"n":2}', b'{"n":2}'),
        )
        for index, (original, edited, expected) in enumerate(cases):
            with self.subTest(index=index):
                root = self.parent / f"newline-{index}"
                root.mkdir()
                file = root / "data.json"
                file.write_bytes(original)
                self.open_file(root, file.name)
                saved = self.action("save", edited, confirmed=True)
                self.assertTrue(saved["changed"])
                self.assertEqual(file.read_bytes(), expected)
                self.assertEqual(saved["document"], expected.decode("utf-8-sig"))
                backups = tuple((root / ".shadowplayer-backups").glob("*.bak"))
                self.assertEqual(len(backups), 1)
                self.assertEqual(backups[0].read_bytes(), original)

    def test_four_mib_utf8_json_and_jsonl_round_trip(self):
        limit = 4 * 1024 * 1024
        values = (
            ("large.json", json.dumps({"text": '"' * ((limit - 32) // 2)}, ensure_ascii=False)),
            ("large.jsonl", json.dumps({"text": "漢" * ((limit - 32) // 3)}, ensure_ascii=False) + "\n"),
        )
        for name, value in values:
            with self.subTest(name=name):
                value += " " * (limit - len(value.encode("utf-8")))
                self.assertEqual(len(value.encode("utf-8")), limit)
                file = self.first / name
                file.write_bytes(b"{}")
                self.open_file(self.first, name)
                edited = self.action("edit", value)
                self.assertEqual(edited["document"], value)
                saved = self.action("save", value, confirmed=True)
                self.assertTrue(saved["changed"])
                self.assertEqual(file.read_bytes(), value.encode("utf-8"))
                with self.assertRaises(ValueError):
                    self.action("edit", value + " ")
                self.assertEqual(self.action("files")["document"], value)

    def test_pagination_and_invalid_requests(self):
        database = self.first / "data.sqlite3"
        initial = store.create_database(self.first, database)
        for index in range(3):
            initial = store.insert_record(initial, label=f"row {index}", kind="event", payload=index)
        with patch("shadowplayer_worker.app.native_workspace._PAGE_SIZE", 2):
            first = self.open_file(self.first, database.name)
            self.assertTrue(first["more_records"])
            second = self.action("db_page", "1")
            self.assertEqual(second["record_page"], 1)
            self.assertEqual(len(second["records"]), 1)
            self.assertFalse(second["more_records"])
            self.assertEqual(self.action("record", "0")["record_index"], 0)
            self.assertEqual(self.action("db_page", "-1")["record_page"], 0)
            for name, value in (("record", "-1"), ("db_page", "2"), ("file_open", "01")):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    self.action(name, value)
        with self.assertRaises(ValueError):
            self.session.handle("workspace_files", {"value": "", "confirmed": 1})


    def test_root_token_binds_each_selected_directory_and_rejects_replacement(self):
        empty = self.action("root_create", str(self.parent / "not-created"))
        self.assertEqual(empty["root_token"], "")
        first = self.action("root_open", str(self.first))
        second = self.action("root_open", str(self.second))
        info = self.first.lstat()
        expected = hashlib.sha256(
            f"shadowplayer-native-root/1|{info.st_dev}|{info.st_ino}".encode("ascii")
        ).hexdigest()
        self.assertEqual(first["root_token"], expected)
        self.assertNotEqual(first["root_token"], second["root_token"])
        moved = self.parent / "original"
        self.first.rename(moved)
        try:
            self.first.mkdir()
            for op, value, confirmed in (
                ("root_open", str(self.first), False), ("root_switch", "0", False),
            ):
                with self.subTest(op=op), self.assertRaises(ValueError):
                    self.action(op, value, confirmed)
            self.assertEqual(self.action("root_switch", "1")["root_token"], second["root_token"])
        finally:
            if self.first.exists():
                self.first.rename(self.parent / "replacement")
            moved.rename(self.first)
        self.assertEqual(self.action("root_switch", "0")["root_token"], expected)

    def test_root_identity_requires_a_real_directory_and_nonzero_inode(self):
        for mode, device, inode, attributes in (
            (stat.S_IFDIR, 1, 0, 0), (stat.S_IFDIR, None, 1, 0),
            (stat.S_IFLNK, 1, 1, 0), (stat.S_IFDIR, 1, 1, 0x400),
        ):
            info = SimpleNamespace(st_mode=mode, st_dev=device, st_ino=inode,
                                   st_file_attributes=attributes)
            with self.subTest(info=info), patch.object(store, "register_game_root", return_value=self.first), \
                    patch.object(Path, "lstat", return_value=info), self.assertRaises(ValueError):
                _root_token(self.first)

    def test_replaced_root_rejects_mutation_and_preserves_draft(self):
        file = self.first / "data.json"
        file.write_bytes(b'{"n":1}')
        self.open_file(self.first, file.name)
        draft = self.action("edit", '{"n":2}')
        moved = self.parent / "original"
        self.first.rename(moved)
        try:
            self.first.mkdir()
            replacement = self.first / file.name
            replacement.write_bytes(b'{"n":3}')
            for op, value in (("save", '{"n":2}'), ("new_db", "new.sqlite3")):
                with self.subTest(op=op), self.assertRaises(ValueError):
                    self.action(op, value, confirmed=True)
            self.assertEqual(replacement.read_bytes(), b'{"n":3}')
            self.assertFalse((self.first / "new.sqlite3").exists())
        finally:
            if self.first.exists():
                self.first.rename(self.parent / "replacement")
            moved.rename(self.first)
        self.assertEqual(self.action("files")["document"], draft["document"])
        self.assertEqual(file.read_bytes(), b'{"n":1}')

    def test_create_database_is_confirmed_exclusive_and_reopens_exact_document(self):
        initial = self.action("root_open", str(self.first))
        denied = self.action("new_db", "data.sqlite3")
        self.assertEqual(denied["warning"], "confirmation_required")
        self.assertEqual(denied["steps"], initial["steps"])
        target = self.first / "data.sqlite3"
        self.assertFalse(target.exists())
        created = self.action("new_db", target.name, confirmed=True)
        self.assertTrue(created["changed"])
        self.assertEqual(created["file_name"], target.name)
        self.assertEqual(created["records"], [])
        self.assertEqual(created["root_token"], initial["root_token"])
        self.assertEqual(created["steps"], ["1: create_file | data.sqlite3 | saved"])
        original = target.read_bytes()
        with self.assertRaises((ValueError, OSError)):
            self.action("new_db", target.name, confirmed=True)
        for name in ("../outside.sqlite3", "bad.json", ".ssh/hidden.sqlite3"):
            with self.subTest(name=name), self.assertRaises((ValueError, OSError)):
                self.action("new_db", name, confirmed=True)
        self.assertEqual(target.read_bytes(), original)
        self.assertFalse((self.parent / "outside.sqlite3").exists())
        fields = {"label": "row", "kind": "event", "payload": {"漢": [1, 2]}}
        self.action("record_create", json.dumps(fields, ensure_ascii=False), confirmed=True)
        listing = self.action("files")
        self.action("file_open", str(listing["files"].index(target.name)))
        selected = self.action("record", "0")
        self.assertEqual(json.loads(selected["document"]), fields)
        self.assertNotEqual(selected["records"][0], selected["document"])


    def test_recheck_file_reads_exact_current_text_without_writing_or_recording(self):
        file = self.first / "data.json"
        file.write_bytes(b'{"n":1}\n')
        initial = self.open_file(self.first, file.name)
        index = str(initial["file_index"])
        first = b'{\r\n  "n": 2\r\n}'
        file.write_bytes(first)
        unchanged = self.action("file_open", index)
        self.assertFalse(unchanged["changed"])
        self.assertEqual(unchanged["document"], initial["document"])
        checked = self.action("recheck_file", index)
        self.assertTrue(checked["changed"])
        self.assertNotIn("warning", checked)
        self.assertEqual(checked["document"], first.decode("utf-8"))
        self.assertEqual(checked["steps"], initial["steps"])
        self.assertEqual(file.read_bytes(), first)
        second = b'{"n":3}\n'
        file.write_bytes(second)
        again = self.action("recheck_file", index)
        self.assertTrue(again["changed"])
        self.assertNotIn("warning", again)
        self.assertNotEqual(again["document"], checked["document"])
        self.assertEqual(again["document"], second.decode("utf-8"))
        self.assertEqual(again["steps"], initial["steps"])
        self.assertEqual(file.read_bytes(), second)

    def test_recheck_failure_preserves_document_and_rejects_other_targets(self):
        file = self.first / "data.jsonl"
        file.write_bytes(b'{"n":1}\n')
        (self.first / "other.json").write_bytes(b'{}')
        initial = self.open_file(self.first, file.name)
        index = str(initial["file_index"])
        other = str(initial["files"].index("other.json"))
        original_document = self.session._document
        for value, confirmed in ((other, False), ("99", False), (index, True)):
            with self.subTest(value=value, confirmed=confirmed), self.assertRaises(ValueError):
                self.action("recheck_file", value, confirmed)
        file.write_bytes(b'\xff')
        with self.assertRaises(ValueError):
            self.action("recheck_file", index)
        self.assertIs(self.session._document, original_document)
        self.assertEqual(self.session._draft, initial["document"])
        self.assertEqual(file.read_bytes(), b'\xff')
        file.write_bytes(b'{"n":2}\r\n')
        with patch.object(self.session, "_snapshot", side_effect=ValueError("snapshot_failed")):
            with self.assertRaises(ValueError):
                self.action("recheck_file", index)
        self.assertIs(self.session._document, original_document)
        self.assertEqual(self.session._draft, initial["document"])
        file.write_bytes(b'{"n":2}\r\n')
        draft = self.action("edit", '{"n":9}\n')
        with self.assertRaises(ValueError):
            self.action("recheck_file", index)
        self.assertEqual(self.session._draft, draft["document"])
        self.assertEqual(file.read_bytes(), b'{"n":2}\r\n')
        self.assertEqual(self.action("files")["steps"], draft["steps"])

    def test_recheck_rejects_database_and_replaced_root(self):
        self.action("root_open", str(self.first))
        created = self.action("new_db", "data.sqlite3", confirmed=True)
        with self.assertRaises(ValueError):
            self.action("recheck_file", str(created["file_index"]))
        file = self.first / "data.json"
        file.write_bytes(b'{}')
        listing = self.action("files")
        initial = self.action("file_open", str(listing["files"].index(file.name)))
        moved = self.parent / "original"
        self.first.rename(moved)
        try:
            self.first.mkdir()
            (self.first / file.name).write_bytes(b'{"replacement":true}')
            with self.assertRaises(ValueError):
                self.action("recheck_file", str(initial["file_index"]))
            self.assertEqual(self.session._draft, initial["document"])
            self.assertEqual((self.first / file.name).read_bytes(), b'{"replacement":true}')
        finally:
            if self.first.exists():
                self.first.rename(self.parent / "replacement")
            moved.rename(self.first)


    # OpenAI-Codex_WorkspaceCopies: Exercise tickets with isolated synthetic files.
    def test_transfer_file_and_folder_copy_and_single_step(self):
        self.action("root_open", str(self.first))
        external = self.parent / "external"
        external.mkdir()
        source = external / "data.json"
        source.write_bytes(b'{"n":1}')
        before = self.action("files")["steps"]
        preview = self.action("import_plan", str(source))
        self.assertEqual(set(preview), {"kind", "ticket", "root_token", "source", "target", "files", "bytes", "directory"})
        self.assertIs(preview["directory"], False)
        self.assertEqual(preview["kind"], "import")
        self.assertRegex(preview["ticket"], r"^[0-9a-f]{32}$")
        self.assertEqual((preview["files"], preview["bytes"]), (1, 7))
        self.assertFalse((self.first / source.name).exists())
        copied = self.action("transfer_apply", preview["ticket"], confirmed=True)
        self.assertEqual((self.first / source.name).read_bytes(), source.read_bytes())
        self.assertEqual(len(copied["steps"]), len(before) + 1)
        self.assertIn("import_items", copied["steps"][-1])
        with self.assertRaises(ValueError):
            self.action("transfer_apply", preview["ticket"], confirmed=True)
        folder = external / "group"
        folder.mkdir()
        (folder / "part.jsonl").write_bytes(b'{}\n')
        plan = self.action("import_plan", str(folder))
        self.assertIs(plan["directory"], True)
        self.action("transfer_apply", plan["ticket"], confirmed=True)
        self.assertEqual((self.first / "group" / "part.jsonl").read_bytes(), b'{}\n')
        for item in ("data.json", "group"):
            request = json.dumps({"item": item, "folder": str(external)})
            # Export must refuse the existing same-name destination.
            with self.assertRaises(ValueError):
                self.action("export_plan", request)
        destination = self.parent / "destination"
        destination.mkdir()
        for item in ("data.json", "group"):
            request = json.dumps({"item": item, "folder": str(destination)})
            plan = self.action("export_plan", request)
            prior = self.action("transfer_apply", plan["ticket"], confirmed=True)
            self.assertTrue(prior["changed"])
            self.assertIn("export_items", prior["steps"][-1])
        self.assertEqual((destination / "data.json").read_bytes(), source.read_bytes())
        self.assertEqual((destination / "group" / "part.jsonl").read_bytes(), b'{}\n')

    def test_empty_directory_transfers_record_one_step_each(self):
        self.action("root_open", str(self.first))
        external = self.parent / "external"
        external.mkdir()
        destination = self.parent / "destination"
        destination.mkdir()
        for name, nested in (("empty", False), ("external copy", True)):
            with self.subTest(name=name):
                source = external / name
                source.mkdir()
                if nested:
                    (source / "child").mkdir()
                before = self.action("files")["steps"]
                plan = self.action("import_plan", str(source))
                self.assertEqual(set(plan), {"kind", "ticket", "root_token", "source", "target", "files", "bytes", "directory"})
                self.assertIs(plan["directory"], True)
                self.assertEqual((plan["files"], plan["bytes"]), (0, 0))
                imported = self.action("transfer_apply", plan["ticket"], confirmed=True)
                self.assertTrue(imported["changed"])
                self.assertNotIn("warning", imported)
                self.assertEqual(len(imported["steps"]), len(before) + 1)
                self.assertIn("import_items", imported["steps"][-1])
                request = json.dumps({"item": name, "folder": str(destination)})
                plan = self.action("export_plan", request)
                self.assertIs(plan["directory"], True)
                self.assertEqual((plan["files"], plan["bytes"]), (0, 0))
                exported = self.action("transfer_apply", plan["ticket"], confirmed=True)
                self.assertTrue(exported["changed"])
                self.assertNotIn("warning", exported)
                self.assertEqual(len(exported["steps"]), len(before) + 2)
                self.assertIn("export_items", exported["steps"][-1])
                history = self.session._history.for_game(store.game_identity(self.first))
                self.assertEqual(history[-1].before.paths, (name,))
                self.assertEqual(history[-1].after.paths, (name,))
                self.assertEqual(history[-1].after.hidden_paths, ("[path hidden]",))
                self.assertIn("Exported copy; source retained", history[-1].summary)
                self.assertTrue(source.is_dir())
                self.assertNotIn(str(external), exported["steps"][-2])
                self.assertNotIn(str(destination), exported["steps"][-1])
                self.assertTrue((destination / name).is_dir())
                self.assertEqual((destination / name / "child").is_dir(), nested)
                with self.assertRaises(ValueError):
                    self.action("transfer_apply", plan["ticket"], confirmed=True)

    def test_completed_export_reports_step_failure_without_retry_or_noop_warning(self):
        source = self.first / "external copy"
        source.mkdir()
        (source / "data.json").write_bytes(b'{}')
        destination = self.parent / "destination"
        destination.mkdir()
        self.action("root_open", str(self.first))
        plan = self.action("export_plan", json.dumps({"item": source.name, "folder": str(destination)}))
        with patch.object(self.session._history, "record", return_value=None) as record:
            result = self.action("transfer_apply", plan["ticket"], confirmed=True)
        record.assert_called_once()
        self.assertTrue(result["changed"])
        self.assertEqual(result["warning"], "step_unavailable")
        self.assertEqual((destination / source.name / "data.json").read_bytes(), b'{}')
        self.assertEqual((source / "data.json").read_bytes(), b'{}')
        with self.assertRaises(ValueError):
            self.action("transfer_apply", plan["ticket"], confirmed=True)
        self.open_file(self.first, "external copy/data.json")
        with patch.object(self.session._history, "record", return_value=None) as record:
            unchanged = self.action("edit", '{}')
            reloaded = self.action("reload_file", confirmed=True)
        record.assert_not_called()
        self.assertFalse(unchanged["changed"])
        self.assertNotIn("warning", unchanged)
        self.assertTrue(reloaded["changed"])
        self.assertNotIn("warning", reloaded)

    def test_transfer_cancel_stale_and_changed_inputs_never_publish(self):
        self.action("root_open", str(self.first))
        self.action("root_open", str(self.second))
        self.action("root_switch", "0")
        source = self.parent / "data.json"
        source.write_bytes(b'{}')
        plan = self.action("import_plan", str(source))
        self.action("transfer_cancel", plan["ticket"])
        with self.assertRaises(ValueError):
            self.action("transfer_apply", plan["ticket"], confirmed=True)
        plan = self.action("import_plan", str(source))
        self.action("files")
        with self.assertRaises(ValueError):
            self.action("transfer_apply", plan["ticket"], confirmed=True)
        plan = self.action("import_plan", str(source))
        source.write_bytes(b'{"changed":true}')
        with self.assertRaises(ValueError):
            self.action("transfer_apply", plan["ticket"], confirmed=True)
        self.assertFalse((self.first / source.name).exists())
        plan = self.action("import_plan", str(source))
        (self.first / source.name).write_bytes(b'{"keep":true}')
        with self.assertRaises(ValueError):
            self.action("transfer_apply", plan["ticket"], confirmed=True)
        self.assertEqual((self.first / source.name).read_bytes(), b'{"keep":true}')
        for path in (self.first, self.second, self.parent):
            with self.assertRaises(ValueError):
                self.action("import_plan", str(path))
        destination = self.parent / "out"
        destination.mkdir()
        request = json.dumps({"item": source.name, "folder": str(destination)})
        plan = self.action("export_plan", request)
        destination.rename(self.parent / "moved-out")
        destination.mkdir()
        with self.assertRaises(ValueError):
            self.action("transfer_apply", plan["ticket"], confirmed=True)
        self.assertFalse((destination / source.name).exists())
        plan = self.action("export_plan", request)
        self.action("root_switch", "1")
        with self.assertRaises(ValueError):
            self.action("transfer_apply", plan["ticket"], confirmed=True)
        self.assertFalse((destination / source.name).exists())
        with self.assertRaises(ValueError):
            self.action("export_plan", json.dumps({"item": "../data.json", "folder": str(destination)}))

    def test_reload_requires_clean_confirmed_current_file_and_preserves_history(self):
        for name, initial, replacement in (
            ("data.json", b'{"n":1}', b'{"n":2}'),
            ("data.jsonl", b'{"n":1}\n', b'{"n":2}\n'),
        ):
            with self.subTest(name=name):
                file = self.first / name
                file.write_bytes(initial)
                opened = self.open_file(self.first, name)
                file.write_bytes(replacement)
                with self.assertRaises(ValueError):
                    self.action("reload_file")
                reloaded = self.action("reload_file", confirmed=True)
                self.assertTrue(reloaded["changed"])
                self.assertEqual(reloaded["document"].encode("utf-8"), replacement)
                self.assertEqual(reloaded["steps"], opened["steps"])
                self.action("edit", '{"draft":true}')
                with self.assertRaises(ValueError):
                    self.action("reload_file", confirmed=True)
                self.assertEqual(self.action("files")["document"], '{"draft":true}')
                self.assertEqual(file.read_bytes(), replacement)
                self.action("discard", confirmed=True)
                file.unlink()
                with self.assertRaises(ValueError):
                    self.action("reload_file", confirmed=True)
                self.assertEqual(self.session._draft.encode("utf-8"), replacement)
        database = self.first / "data.sqlite3"
        document = store.create_database(self.first, database)
        opened = self.open_file(self.first, database.name)
        store.insert_record(document, label="external", kind="event", payload={"n": 1})
        reloaded = self.action("reload_file", confirmed=True)
        self.assertEqual(len(reloaded["records"]), 1)
        self.assertEqual(reloaded["steps"], opened["steps"])


    # OpenAI-Codex_WorkspaceOrganize: Use only synthetic workspace files.
    def test_organization_step_display_uses_only_complete_safe_pairs(self):
        history = steps.StepHistory()
        pair = steps.path_snapshots((("a | b.json", "c → d.json"),))
        item = history.record("a" * 64, "rename_item", "old.json", before=pair[0], after=pair[1])
        self.assertIsNotNone(item)
        self.assertEqual(_step_display_target(item), '"a \\u007c b.json" → "c \\u2192 d.json"')
        for before in (
            replace(item.before, paths=()),
            replace(item.before, hidden_paths=("[path hidden]",)),
            replace(item.before, paths=("../outside.json",)),
            replace(item.before, paths=("/outside.json",)),
            replace(item.before, paths=("bad\nname.json",)),
            replace(item.before, paths=("[redacted]",)),
            replace(item.before, paths=("x" * 161,)),
            replace(item.before, omitted_count=1),
        ):
            self.assertEqual(_step_display_target(replace(item, before=before)), "old.json")
        self.assertEqual(_step_display_target(replace(item, action="save_text")), "old.json")

    def test_organization_case_follows_platform(self):
        source = self.first / "case.json"
        source.write_bytes(b'{}')
        self.open_file(self.first, source.name)
        renamed = self.action("rename_file", "CASE.json", confirmed=True)
        if os.name == "nt":
            self.assertFalse(renamed["changed"])
            self.assertTrue(source.is_file())
        else:
            self.assertTrue(renamed["changed"])
            self.assertEqual(renamed["file_name"], "CASE.json")
            self.assertIn('"case.json" → "CASE.json"', renamed["steps"][-1])
    def test_organize_creates_renames_and_moves_selected_document(self):
        source = self.first / "data.jsonl"
        source.write_bytes(b'{"n":1}\n')
        neighbor = self.first / "other.jsonl"
        neighbor.write_bytes(b'{"n":2}\n')
        opened = self.open_file(self.first, source.name)
        denied = self.action("new_folder", "group")
        self.assertEqual(denied["warning"], "confirmation_required")
        self.assertFalse((self.first / "group").exists())
        created = self.action("new_folder", "group", confirmed=True)
        self.assertTrue(created["changed"])
        self.assertEqual(created["folders"], ["group"])
        self.assertEqual(len(created["steps"]), len(opened["steps"]) + 1)
        self.assertIn("create_folder", created["steps"][-1])
        nested = self.action("new_folder", "group/child", confirmed=True)
        self.assertEqual(nested["folders"], ["group", "group/child"])
        renamed = self.action("rename_file", "renamed.jsonl", confirmed=True)
        self.assertEqual(renamed["file_name"], "renamed.jsonl")
        self.assertEqual(len(renamed["steps"]), len(nested["steps"]) + 1)
        self.assertIn("rename_item", renamed["steps"][-1])
        self.assertIn('"data.jsonl" → "renamed.jsonl"', renamed["steps"][-1])
        self.assertFalse(source.exists())
        moved = self.action("move_file", "group/child", confirmed=True)
        self.assertEqual(moved["file_name"], "group/child/renamed.jsonl")
        self.assertEqual(moved["document"], '{"n":1}\n')
        self.assertEqual(len(moved["steps"]), len(renamed["steps"]) + 1)
        self.assertIn("move_items", moved["steps"][-1])
        self.assertIn('"renamed.jsonl" → "group/child/renamed.jsonl"', moved["steps"][-1])
        self.assertEqual((self.first / "group" / "child" / "renamed.jsonl").read_bytes(), b'{"n":1}\n')
        self.assertEqual(neighbor.read_bytes(), b'{"n":2}\n')
        same = self.action("move_file", "group/child", confirmed=True)
        self.assertFalse(same["changed"])
        self.assertEqual(same["steps"], moved["steps"])
        back = self.action("move_file", ".", confirmed=True)
        self.assertEqual(back["file_name"], "renamed.jsonl")
        self.assertEqual(len(back["steps"]), len(moved["steps"]) + 1)
        same = self.action("rename_file", "renamed.jsonl", confirmed=True)
        self.assertFalse(same["changed"])
        self.assertEqual(same["steps"], back["steps"])

    def test_organize_rejects_unsafe_paths_dirty_and_collisions(self):
        source = self.first / "data.json"
        source.write_bytes(b'{"n":1}')
        (self.first / "taken.json").write_bytes(b'{"keep":true}')
        (self.first / "group").mkdir()
        (self.first / "group" / source.name).write_bytes(b'{"keep":true}')
        opened = self.open_file(self.first, source.name)
        for operation, value in (
            ("rename_file", "../other.json"), ("rename_file", "other.jsonl"),
            ("rename_file", "taken.json"), ("move_file", "group"),
            ("move_file", "../game-b"), ("move_file", str(self.second)),
            ("new_folder", ".shadowplayer-trash/x"), ("new_folder", ".ssh/x"),
            ("new_folder", "missing/child"), ("new_folder", "C:/escape"),
            ("new_folder", r"\\server\share"), ("new_folder", r"group\child"),
            ("new_folder", "group/CON.txt"), ("new_folder", "group/../child"),
        ):
            with self.subTest(operation=operation, value=value), self.assertRaises((ValueError, OSError)):
                self.action(operation, value, confirmed=True)
        self.assertEqual(source.read_bytes(), b'{"n":1}')
        self.assertEqual((self.first / "taken.json").read_bytes(), b'{"keep":true}')
        self.assertEqual((self.first / "group" / source.name).read_bytes(), b'{"keep":true}')
        self.action("edit", '{"n":2}')
        for operation, value in (("new_folder", "new"), ("rename_file", "new.json"),
                                 ("move_file", "group")):
            with self.subTest(operation=operation), self.assertRaises(ValueError):
                self.action(operation, value, confirmed=True)
        self.assertEqual(self.session._draft, '{"n":2}')
        self.assertFalse((self.first / "new").exists())
        self.assertEqual(self.session._snapshot()["steps"][:-1], opened["steps"])

    def test_organize_rechecks_source_and_rejects_sqlite(self):
        source = self.first / "data.json"
        source.write_bytes(b'{"n":1}')
        self.open_file(self.first, source.name)
        source.write_bytes(b'{"n":2}')
        with self.assertRaises(ValueError):
            self.action("rename_file", "renamed.json", confirmed=True)
        self.assertFalse((self.first / "renamed.json").exists())
        self.assertEqual(source.read_bytes(), b'{"n":2}')
        self.action("reload_file", confirmed=True)
        database = self.first / "data.sqlite3"
        store.create_database(self.first, database)
        opened = self.open_file(self.first, database.name)
        for operation, value in (("rename_file", "other.sqlite3"), ("move_file", ".")):
            denied = self.action(operation, value, confirmed=True)
            self.assertFalse(denied["changed"])
            self.assertEqual(denied["warning"], "sqlite_organization_unavailable")
            self.assertEqual(denied["steps"], opened["steps"])
        self.assertTrue(database.is_file())

    def test_organize_completed_write_survives_refresh_or_reopen_failure(self):
        source = self.first / "data.json"
        source.write_bytes(b'{"n":1}')
        opened = self.open_file(self.first, source.name)
        with patch.object(self.session, "_refresh", side_effect=OSError("synthetic")):
            renamed = self.action("rename_file", "renamed.json", confirmed=True)
        self.assertTrue(renamed["changed"])
        self.assertEqual(renamed["warning"], "scan_failed")
        self.assertEqual(renamed["file_name"], "")
        self.assertEqual(len(renamed["steps"]), len(opened["steps"]) + 1)
        self.assertEqual((self.first / "renamed.json").read_bytes(), b'{"n":1}')
        self.action("files")
        self.action("file_open", str(self.session._files.index("renamed.json")))
        from shadowplayer_worker.workspace import learning_workspace

        original_open = learning_workspace.open_document

        def fail_reopen(root, path):
            if Path(path).name == "again.json":
                raise OSError("synthetic")
            return original_open(root, path)

        with patch.object(learning_workspace, "open_document", side_effect=fail_reopen):
            renamed_again = self.action("rename_file", "again.json", confirmed=True)
        self.assertTrue(renamed_again["changed"])
        self.assertEqual(renamed_again["warning"], "open_failed")
        self.assertEqual(renamed_again["file_name"], "")
        self.assertEqual((self.first / "again.json").read_bytes(), b'{"n":1}')

    def test_organize_rejects_links_and_changed_root(self):
        import os

        source = self.first / "data.json"
        source.write_bytes(b'{}')
        self.open_file(self.first, source.name)
        with patch("shadowplayer_worker.app.native_workspace._root_token", return_value="changed"):
            with self.assertRaises(ValueError):
                self.action("new_folder", "group", confirmed=True)
        self.assertFalse((self.first / "group").exists())
        try:
            os.link(source, self.first / "alias.json")
        except OSError:
            self.skipTest("Hard links are unavailable on this filesystem")
        with self.assertRaises(ValueError):
            self.action("rename_file", "renamed.json", confirmed=True)
        self.assertTrue(source.is_file())
        self.assertFalse((self.first / "renamed.json").exists())


# OpenAI-Codex_WorkspaceOrganize
    # OpenAI-Codex_GuardedDocument: Inject replacements at the transaction boundary.
    def test_organize_replaced_source_is_restored_without_publishing(self):
        from shadowplayer_worker.workspace import learning_workspace as workspace

        source = self.first / "data.json"
        source.write_bytes(b'{"n":1}')
        (self.first / "group").mkdir()
        opened = self.open_file(self.first, source.name)
        rename = workspace.rename_no_replace
        retained = self.first / "retained.json"

        def replace_before_stage(src, dst):
            if src == source:
                source.rename(retained)
                source.write_bytes(b'{"n":2}')
            return rename(src, dst)

        with patch.object(workspace, "rename_no_replace", side_effect=replace_before_stage):
            with self.assertRaises(ValueError):
                self.action("move_file", "group", confirmed=True)
        self.assertEqual(retained.read_bytes(), b'{"n":1}')
        self.assertEqual(source.read_bytes(), b'{"n":2}')
        self.assertFalse((self.first / "group" / source.name).exists())
        self.assertEqual(self.session._snapshot()["steps"], opened["steps"])

    def test_organize_changed_stage_is_retained_and_never_published(self):
        from shadowplayer_worker.workspace import learning_workspace as workspace

        source = self.first / "data.json"
        source.write_bytes(b'{"n":1}')
        opened = self.open_file(self.first, source.name)
        guard = workspace._guard_document_file
        retained = self.first / "retained.json"

        def replace_stage(path, expected):
            if path.name == "document":
                path.rename(retained)
                path.write_bytes(b'{"n":2}')
            return guard(path, expected)

        with patch.object(workspace, "_guard_document_file", side_effect=replace_stage):
            with self.assertRaises(ValueError):
                self.action("rename_file", "renamed.json", confirmed=True)
        self.assertEqual(retained.read_bytes(), b'{"n":1}')
        self.assertFalse((self.first / "renamed.json").exists())
        self.assertEqual(self.session._snapshot()["steps"], opened["steps"])
        stages = list(self.first.glob(".shadowplayer-batch-*"))
        self.assertEqual(len(stages), 1)
        self.assertEqual((stages[0] / "document").read_bytes(), b'{"n":2}')

    def test_organize_target_created_before_commit_is_not_overwritten(self):
        from shadowplayer_worker.workspace import learning_workspace as workspace

        source = self.first / "data.json"
        target = self.first / "renamed.json"
        source.write_bytes(b'{"n":1}')
        opened = self.open_file(self.first, source.name)
        rename = workspace.rename_no_replace

        def create_target(src, dst):
            if dst == target:
                target.write_bytes(b'{"keep":true}')
            return rename(src, dst)

        with patch.object(workspace, "rename_no_replace", side_effect=create_target):
            with self.assertRaises(OSError):
                self.action("rename_file", target.name, confirmed=True)
        self.assertEqual(source.read_bytes(), b'{"n":1}')
        self.assertEqual(target.read_bytes(), b'{"keep":true}')
        self.assertEqual(self.session._snapshot()["steps"], opened["steps"])

    # OpenAI-Codex_WorkspaceFixR: Revocation precedes validation of unrelated requests.
    def test_invalid_request_revokes_one_shot_record_ticket(self):
        from shadowplayer_worker.app.native_legacy_records import NativeLegacyRecords

        self.action("root_open", str(self.first))
        studio = self.session._studio_session()
        records = NativeLegacyRecords()
        studio._records = records
        for op, params in ((None, {}), ("workspace_virtual", {"value": "", "confirmed": False}),
                           ("workspace_files", {"unexpected": True})):
            with self.subTest(op=op):
                records._plan = object()
                with patch.object(studio, "revoke_records", wraps=studio.revoke_records) as revoke:
                    with self.assertRaises(ValueError):
                        self.session.handle(op, params)
                    revoke.assert_called_once_with()
                self.assertIsNone(records._plan)
                with self.assertRaisesRegex(ValueError, "legacy_records_stale"):
                    records.save(self.first, "a" * 32, confirmed=True,
                                 check_root=lambda: self.first, context=object())

    def test_truncated_scan_keeps_created_and_verified_documents_visible(self):
        from shadowplayer_worker.workspace import learning_workspace as workspace

        for name in ("a.json", "b.json", "c.json"):
            (self.first / name).write_bytes(b"{}")
        scan = workspace.scan_workspace
        module = "shadowplayer_worker.app.native_workspace"
        with patch.object(workspace, "scan_workspace", side_effect=lambda root: scan(root, limit=2)), \
             patch(module + "._FILE_LIST_JSON_LIMIT", 24):
            self.action("root_open", str(self.first))
            for action, name in (("new_json", "z.json"), ("new_db", "z.sqlite3")):
                with self.subTest(action=action):
                    result = self.action(action, name, confirmed=True)
                    self.assertTrue(result["changed"])
                    self.assertEqual(result["warning"], "file_list_truncated")
                    self.assertEqual(result["files"][result["file_index"]], name)
                    self.assertLessEqual(len(json.dumps(result["files"], ensure_ascii=False,
                                             separators=(",", ":")).encode("utf-8")), 24)
                    self.assertTrue((self.first / name).is_file())
                    if action == "new_json":
                        edited = self.action("edit", '{"count":2}')
                        self.assertTrue(edited["dirty"])
                        saved = self.action("save", '{"count":2}', confirmed=True)
                        self.assertTrue(saved["changed"])
                        self.assertEqual(saved["files"][saved["file_index"]], name)
                        self.assertEqual(json.loads((self.first / name).read_bytes()), {"count": 2})
                    else:
                        self.assertEqual(self.action("db")["file_name"], name)
            for name in ("a.json", "b.json", "c.json"):
                self.assertEqual((self.first / name).read_bytes(), b"{}")
        self.assertTrue(scan(self.first, limit=2).truncated)

    def test_truncated_scan_never_adds_unverified_or_oversize_selection(self):
        from shadowplayer_worker.workspace import learning_workspace as workspace

        path = self.first / "z.json"
        path.write_bytes(b'{"n":1}')
        for name in ("a.json", "b.json", "c.json"):
            (self.first / name).write_bytes(b"{}")
        self.open_file(self.first, path.name)
        scan = workspace.scan_workspace
        module = "shadowplayer_worker.app.native_workspace"
        with patch.object(workspace, "scan_workspace", side_effect=lambda root: scan(root, limit=2)):
            with patch(module + "._FILE_LIST_JSON_LIMIT", 5):
                self.session._warning = ""
                self.session._refresh()
                self.assertEqual(self.session._snapshot()["file_index"], -1)
            path.write_bytes(b'{"n":2}')
            self.session._warning = ""
            self.session._refresh()
            self.assertEqual(self.session._snapshot()["file_index"], -1)
            self.assertEqual(self.session._snapshot()["warning"], "file_list_truncated")
        with patch.object(workspace, "scan_workspace", side_effect=OSError("synthetic")):
            self.session._warning = ""
            self.session._refresh()
            self.assertEqual(self.session._snapshot()["file_index"], -1)
            self.assertEqual(self.session._snapshot()["warning"], "scan_failed")
        self.assertEqual(path.read_bytes(), b'{"n":2}')

    def test_failed_open_after_creation_never_pins_unverified_file(self):
        from shadowplayer_worker.workspace import learning_workspace as workspace

        for name in ("a.json", "b.json", "c.json"):
            (self.first / name).write_bytes(b"{}")
        self.action("root_open", str(self.first))
        scan = workspace.scan_workspace
        with patch.object(workspace, "scan_workspace", side_effect=lambda root: scan(root, limit=2)), \
             patch.object(self.session, "_open", side_effect=ValueError("synthetic")):
            result = self.action("new_json", "z.json", confirmed=True)
        self.assertTrue(result["changed"])
        self.assertEqual(result["file_index"], -1)
        self.assertEqual(result["file_name"], "")
        self.assertEqual((self.first / "z.json").read_bytes(), b"{}\n")

# OpenAI-Codex_WorkspaceData
# OpenAI-Codex_WorkspaceFix
# OpenAI-Codex_RootSession

# OpenAI-Codex_StudioHost56
# OpenAI-Codex_LegacyRecordsHost
