"""Tests for privacy-safe learning workspace operation history. OpenAI-Codex_steps36."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.workspace.learning_workspace_steps import (
    StepHistory,
    StepSnapshot,
    StepValue,
    file_snapshot,
    path_snapshots,
    row_snapshots,
    text_snapshots,
)


GAME_A = "a" * 64
GAME_B = "b" * 64


class LearningWorkspaceStepTests(unittest.TestCase):
    def test_json_text_exposes_changed_safe_scalars_and_hides_strings(self):
        before, after = text_snapshots(
            '{"score":1,"active":true,"name":"Mira"}',
            '{"score":2,"active":false,"name":"Nora"}',
        )

        self.assertEqual({value.path for value in before.values}, {"$.score", "$.active"})
        self.assertEqual({value.path for value in after.values}, {"$.score", "$.active"})
        self.assertIn("$.name", before.hidden_paths)
        self.assertTrue(before.changed and after.changed)
        self.assertNotIn("Mira", repr((before, after)))
        self.assertNotIn("Nora", repr((before, after)))

        step = StepHistory().record(GAME_A, "edit", "資料/train.json", before=before, after=after, scope="draft")
        self.assertIsNotNone(step)
        self.assertIn("$.score: 1 -> 2", step.summary)
        self.assertIn("$.active: true -> false", step.summary)
        self.assertIn("hidden", step.summary)
        self.assertIn("資料/train.json", step.target)

    def test_same_length_string_only_change_is_recorded_without_raw_text(self):
        before_text = '{"label":"Mira"}'
        after_text = '{"label":"Nora"}'
        self.assertEqual(len(before_text), len(after_text))
        before, after = text_snapshots(before_text, after_text)
        self.assertTrue(before.changed)
        self.assertIn("$.label", before.hidden_paths)

        step = StepHistory().record(GAME_A, "edit", "editor", before=before, after=after)
        self.assertIsNotNone(step)
        self.assertIn("value hidden", step.summary)
        self.assertNotIn("Mira", repr(step))
        self.assertNotIn("Nora", repr(step))

    def test_non_ascii_and_sensitive_json_keys_never_expose_values(self):
        before, after = text_snapshots(
            '{"密碼":111,"apiKey":222,"score":7}',
            '{"密碼":333,"apiKey":444,"score":7}',
        )
        self.assertTrue(before.changed)
        self.assertEqual(before.values, ())
        self.assertEqual(after.values, ())
        self.assertIn("$.[field]", before.hidden_paths)
        self.assertIn("$.[redacted]", before.hidden_paths)
        self.assertNotIn("密碼", repr((before, after)))
        self.assertNotIn("apiKey", repr((before, after)))
        self.assertNotIn("111", repr((before, after)))
        self.assertNotIn("444", repr((before, after)))

        mismatched_before, mismatched_after = text_snapshots(
            '{"密碼":101}', '{"private value":202}',
        )
        self.assertTrue(mismatched_before.changed)
        self.assertEqual(mismatched_before.values, ())
        self.assertEqual(mismatched_after.values, ())
        self.assertNotIn("密碼", repr((mismatched_before, mismatched_after)))
        self.assertNotIn("private value", repr((mismatched_before, mismatched_after)))
        self.assertNotIn("101", repr((mismatched_before, mismatched_after)))
        self.assertNotIn("202", repr((mismatched_before, mismatched_after)))

    def test_jsonl_crlf_cr_and_lf_are_counted_and_compared_as_lines(self):
        before, after = text_snapshots(
            '{"score":1}\r\n{"score":2}\r',
            '{"score":1}\r\n{"score":3}\n',
            jsonl=True,
        )
        self.assertEqual(before.line_count, 2)
        self.assertEqual(after.line_count, 2)
        self.assertEqual(before.values[0].path, "$[line 2].score")
        self.assertEqual(after.values[0].value, 3)

        pure_cr_before, pure_cr_after = text_snapshots(
            '{"score":1}\r{"score":2}\r',
            '{"score":1}\r{"score":4}\r',
            jsonl=True,
        )
        self.assertEqual(pure_cr_before.line_count, 2)
        self.assertEqual(pure_cr_after.line_count, 2)
        self.assertEqual(pure_cr_before.values[0].path, "$[line 2].score")
        self.assertEqual(pure_cr_after.values[0].value, 4)

    def test_large_jsonl_diff_is_bounded_and_does_not_use_free_text_as_a_field(self):
        before_lines = [f'{{"index":{index},"note_{index}":"private_{index}"}}' for index in range(180)]
        after_lines = [f'{{"index":{index + 1},"note_{index}":"private_{index}x"}}' for index in range(180)]
        before, after = text_snapshots("\n".join(before_lines), "\n".join(after_lines), jsonl=True)

        self.assertTrue(before.changed)
        self.assertLessEqual(len(before.values), 64)
        self.assertLessEqual(len(before.hidden_paths), 64)
        self.assertGreater(before.omitted_count, 0)
        self.assertEqual(len(before.values), len(after.values))
        self.assertLessEqual(len(before.hidden_paths), len(after.hidden_paths))
        self.assertNotIn("private_", repr((before, after)))
        step = StepHistory().record(GAME_A, "edit", "events.jsonl", before=before, after=after)
        self.assertIsNotNone(step)
        self.assertLessEqual(len(step.summary), 512)

    def test_row_update_uses_safe_id_and_redacts_labels_and_sensitive_payload(self):
        before, after = row_snapshots(
            {"id": 42, "label": "Private before", "kind": "sample", "payload": '{"score":1,"password":1234}'},
            {"id": 42, "label": "Private after", "kind": "sample", "payload": '{"score":2,"password":5678}'},
        )
        self.assertTrue(before.changed and after.changed)
        self.assertIn("$.id", {value.path for value in before.values})
        self.assertIn("$.payload.score", {value.path for value in before.values})
        self.assertIn("$.payload.[redacted]", before.hidden_paths)
        self.assertNotIn("Private before", repr((before, after)))
        self.assertNotIn("1234", repr((before, after)))
        self.assertNotIn("5678", repr((before, after)))

        step = StepHistory().record(GAME_A, "update", "notes table", before=before, after=after)
        self.assertIsNotNone(step)
        self.assertIn("row id 42", step.summary)
        self.assertIn("1 -> 2", step.summary)
        self.assertNotIn("Private after", step.summary)

    def test_row_insert_and_delete_summaries_identify_safe_numeric_row_id(self):
        row = {"id": 17, "label": "Private label", "kind": "note", "payload": "secret payload"}
        absent, inserted = row_snapshots(None, row)
        history = StepHistory()
        insert_step = history.record(GAME_A, "insert", "notes table", before=absent, after=inserted)
        self.assertIsNotNone(insert_step)
        self.assertFalse(insert_step.before.present)
        self.assertTrue(insert_step.after.present)
        self.assertEqual(insert_step.before.count, 0)
        self.assertEqual(insert_step.after.count, 1)
        self.assertIn("Inserted row id 17", insert_step.summary)
        self.assertNotIn("Private label", repr(insert_step))
        self.assertNotIn("secret payload", repr(insert_step))

        removed, present = row_snapshots(row, None)
        delete_step = history.record(GAME_A, "delete", "notes table", before=removed, after=present)
        self.assertIsNotNone(delete_step)
        self.assertIn("Removed row id 17", delete_step.summary)

    def test_row_reader_supports_sqlite_rows_and_masks_non_ascii_payload_keys(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        connection.row_factory = sqlite3.Row
        connection.execute("CREATE TABLE samples (id, label, kind, payload)")
        connection.execute("INSERT INTO samples VALUES (?, ?, ?, ?)", (5, "Alpha", "sample", '{"密碼":77}'))
        before = connection.execute("SELECT id, label, kind, payload FROM samples").fetchone()
        connection.execute("UPDATE samples SET payload = ? WHERE id = ?", ('{"密碼":99}', 5))
        after = connection.execute("SELECT id, label, kind, payload FROM samples").fetchone()

        before_snapshot, after_snapshot = row_snapshots(before, after)
        self.assertTrue(before_snapshot.changed)
        self.assertFalse(any(value.path.endswith("[field]") for value in before_snapshot.values))
        self.assertIn("$.payload.[field]", before_snapshot.hidden_paths)
        self.assertNotIn("密碼", repr((before_snapshot, after_snapshot)))
        self.assertNotIn("77", repr((before_snapshot, after_snapshot)))
        self.assertNotIn("99", repr((before_snapshot, after_snapshot)))

    def test_path_snapshots_preserve_chinese_names_and_side_specific_counts(self):
        before, after = path_snapshots([(None, "資料/回合.jsonl")])
        self.assertFalse(before.present)
        self.assertEqual(before.count, 0)
        self.assertTrue(after.present)
        self.assertEqual(after.count, 1)
        self.assertEqual(after.paths, ("資料/回合.jsonl",))

        move_before, move_after = path_snapshots([
            ("資料/a.json", "封存/a.json"),
            ("資料/b.json", "封存/b.json"),
        ])
        self.assertEqual(move_before.count, 2)
        self.assertEqual(move_after.count, 2)
        self.assertEqual(move_before.paths[0], "資料/a.json")
        self.assertEqual(move_after.paths[0], "封存/a.json")

        removed_before, removed_after = path_snapshots([("資料/a.json", None)])
        self.assertTrue(removed_before.present)
        self.assertEqual(removed_before.count, 1)
        self.assertFalse(removed_after.present)
        self.assertEqual(removed_after.count, 0)

    def test_external_and_masked_same_name_changes_remain_distinguishable(self):
        before, after = path_snapshots([
            (r"C:\Users\One\report.json", r"D:\Other\report.json"),
            ("password-one/token.json", "password-two/token.json"),
        ])
        self.assertTrue(before.changed and after.changed)
        self.assertEqual(before.paths[0], "[external path]")
        self.assertEqual(after.paths[0], "[external path]")
        self.assertEqual(before.paths[1], after.paths[1])
        self.assertEqual(before.omitted_count, 0)
        step = StepHistory().record(GAME_A, "move", "[external path]", before=before, after=after, count=2)
        self.assertIsNotNone(step)
        self.assertIn("path hidden", step.summary)
        self.assertNotIn("C:\\Users", repr(step))
        self.assertNotIn("D:\\Other", repr(step))
        self.assertNotIn("password-one", repr(step))

        unsafe_before, unsafe_after = path_snapshots([("../outside.json", "inside.json")])
        self.assertEqual(unsafe_before.paths, ("[unsafe path]",))
        self.assertEqual(unsafe_after.paths, ("inside.json",))

    def test_batch_path_details_are_capped_with_omitted_count(self):
        changes = [(f"in/{index}.json", f"out/{index}.json") for index in range(70)]
        before, after = path_snapshots(changes)
        self.assertEqual(before.count, 70)
        self.assertEqual(after.count, 70)
        self.assertEqual(len(before.paths), 64)
        self.assertEqual(len(after.paths), 64)
        self.assertEqual(before.omitted_count, 6)
        self.assertEqual(after.omitted_count, 6)

        step = StepHistory().record(GAME_A, "batch_move", "workspace", before=before, after=after)
        self.assertIsNotNone(step)
        self.assertEqual(step.count, 70)
        self.assertIn("6 more path change(s) omitted", step.summary)
        self.assertLessEqual(len(step.summary), 512)

    def test_file_snapshot_and_normalization_preserve_supported_sizes(self):
        before = file_snapshot("資料/training.json", present=True, size_bytes=1_100_000)
        after = file_snapshot("資料/training.json", present=True, size_bytes=1_100_001)
        step = StepHistory().record(GAME_A, "save", "資料/training.json", before=before, after=after)
        self.assertIsNotNone(step)
        self.assertEqual(step.before.size_bytes, 1_100_000)
        self.assertEqual(step.after.size_bytes, 1_100_001)

        many_cr_lines = "\r" * 1_100_001
        line_before, line_after = text_snapshots(
            many_cr_lines, many_cr_lines + "x", jsonl=True,
        )
        line_step = StepHistory().record(
            GAME_A, "edit", "large.jsonl", before=line_before, after=line_after,
        )
        self.assertIsNotNone(line_step)
        self.assertEqual(line_step.before.line_count, 1_100_001)
        self.assertEqual(line_step.after.line_count, 1_100_002)

        large_text = "{" + " " * 1_100_000 + "}"
        text_before, text_after = text_snapshots(large_text, large_text[:-1] + " ")
        self.assertEqual(text_before.size_bytes, len(large_text.encode("utf-8")))

    def test_history_is_globally_numbered_bounded_and_scoped(self):
        instant = datetime(2026, 12, 14, 5, 0, 1, tzinfo=timezone.utc)
        history = StepHistory(max_steps=2, clock=lambda: instant)

        def make_step(game_id: str, old: int, new: int, scope: str = "saved"):
            before, after = text_snapshots(f'{{"v":{old}}}', f'{{"v":{new}}}')
            return history.record(game_id, "save", "sample.json", before=before, after=after, scope=scope)

        first = make_step(GAME_A, 1, 2, "draft")
        second = make_step(GAME_B, 2, 3)
        third = make_step(GAME_B, 3, 4)
        fourth = make_step(GAME_A, 4, 5)
        self.assertEqual((first.number, second.number, third.number, fourth.number), (1, 2, 3, 4))
        self.assertEqual(len(history._steps), 2)
        self.assertEqual(history.for_game(GAME_A, scope="draft"), ())
        self.assertEqual(history.for_game(GAME_A)[0].number, 4)
        self.assertTrue(fourth.time.endswith("Z"))
        self.assertEqual(history.close_game(GAME_B), 1)
        next_step = make_step(GAME_A, 5, 6)
        self.assertEqual(next_step.number, 5)

    def test_next_eviction_tracks_only_successful_records_and_game_closes(self):
        # OpenAI-Codex_SourceCode02: The preview must not change history.
        history = StepHistory(max_steps=2)
        before, after = text_snapshots('{"v":1}', '{"v":2}')
        same, same_after = text_snapshots('{"v":1}', '{"v":1}')
        self.assertIsNone(history.next_eviction)
        first = history.record(GAME_A, "edit", "a.json", before=before, after=after)
        self.assertEqual(first.number, 1)
        self.assertIsNone(history.next_eviction)
        second = history.record(GAME_B, "edit", "b.json", before=before, after=after)
        self.assertEqual(second.number, 2)
        self.assertEqual(history.next_eviction, (GAME_A, 1))
        self.assertIsNone(history.record(GAME_A, "edit", "a.json", before=same, after=same_after))
        self.assertIsNone(history.record("invalid", "edit", "a.json", before=before, after=after))
        self.assertIsNone(history.record(GAME_A, "edit", "a.json", before=before, after=after, count=-1))
        self.assertEqual(history.next_eviction, (GAME_A, 1))
        self.assertEqual(history.for_game(GAME_A), (first,))
        third = history.record(GAME_B, "edit", "b.json", before=before, after=after)
        self.assertEqual(third.number, 3)
        self.assertEqual(history.for_game(GAME_A), ())
        self.assertEqual(history.next_eviction, (GAME_B, 2))
        self.assertEqual(history.close_game(GAME_B), 2)
        self.assertIsNone(history.next_eviction)
        fourth = history.record(GAME_A, "edit", "a.json", before=before, after=after)
        self.assertEqual(fourth.number, 4)
        self.assertIsNone(history.next_eviction)

    def test_noop_invalid_identity_and_bad_snapshot_fail_closed(self):
        same_before, same_after = text_snapshots('{"v":1}', '{"v":1}')
        history = StepHistory()
        self.assertIsNone(history.record(GAME_A, "edit", "data.json", before=same_before, after=same_after))

        changed_before, changed_after = text_snapshots('{"v":1}', '{"v":2}')
        self.assertIsNone(history.record("not-a-game-id", "edit", "data.json", before=changed_before, after=changed_after))
        self.assertIsNone(history.record(GAME_A, "Invalid Action", "data.json", before=changed_before, after=changed_after))
        invalid_value_snapshot = StepSnapshot(
            "json_text", True, 1, changed=True,
            values=(StepValue("$.label", "number", "raw secret"),),
        )
        self.assertIsNone(history.record(GAME_A, "edit", "data.json", before=invalid_value_snapshot, after=changed_after))
        self.assertIsNone(history.record(GAME_A, "edit", "data.json", before=changed_before, after=changed_after, count=-1))
        self.assertEqual(history.for_game(GAME_A), ())

    def test_record_revalidates_nested_sensitive_and_unknown_value_paths(self):
        history = StepHistory()
        unsafe_paths = (
            ("json_text", "$.password"),
            ("json_text", "$.PaSsWoRd"),
            ("sqlite_row", "$.payload.password"),
            ("sqlite_row", "$.payload.privateColumn"),
            ("sqlite_row", "$.payload.name"),
            ("sqlite_row", "$.payload"),
            ("json_text", "$.samples[0].token"),
            ("jsonl_text", "$[line 2].secret"),
            ("jsonl_text", "$[line 3].PASSWORD"),
            ("json_text", "$.privateColumn"),
            ("json_text", "$.密碼"),
            ("json_text", "$.active"),
        )
        for index, (kind, path) in enumerate(unsafe_paths):
            with self.subTest(kind=kind, path=path):
                before = StepSnapshot(
                    kind, True, 1,
                    values=(StepValue(path, "number", index + 100),), changed=True,
                )
                after = StepSnapshot(
                    kind, True, 1,
                    values=(StepValue(path, "number", index + 200),), changed=True,
                )
                self.assertIsNone(
                    history.record(GAME_A, "update", "sample.json", before=before, after=after),
                )
        self.assertEqual(history.for_game(GAME_A), ())

    def test_record_accepts_only_known_safe_scalar_paths_for_valid_snapshot_kinds(self):
        history = StepHistory()
        cases = (
            ("json_text", "$.id", 1, 2),
            ("json_text", "$.score", 3, 4),
            ("json_text", "$.samples[0].score", 5, 6),
            ("jsonl_text", "$[line 2].score", 7, 8),
            ("json_text", "$.action", -1, 0),
            ("json_text", "$.action_id", 9, 10),
            ("jsonl_text", "$[line 3].sample_id", 11, 12),
            ("sqlite_row", "$.id", 9, 10),
            ("sqlite_row", "$.payload.score", 13, 14),
        )
        steps = []
        for kind, path, old, new in cases:
            before = StepSnapshot(
                kind, True, 1,
                values=(StepValue(path, "number", old),), changed=True,
            )
            after = StepSnapshot(
                kind, True, 1,
                values=(StepValue(path, "number", new),), changed=True,
            )
            steps.append(history.record(GAME_A, "update", "sample.json", before=before, after=after))
        self.assertTrue(all(step is not None for step in steps))
        self.assertIn("$.action: -1 -> 0", steps[4].summary)
        self.assertIn("$[line 3].sample_id: 11 -> 12", steps[6].summary)
        self.assertIn("$.payload.score: 13 -> 14", steps[-1].summary)

        bool_before, bool_after = text_snapshots('{"active":false}', '{"active":true}')
        bool_step = history.record(GAME_A, "update", "sample.json", before=bool_before, after=bool_after)
        self.assertIsNotNone(bool_step)
        self.assertIn("$.active: false -> true", bool_step.summary)

    def test_sqlite_payload_unknown_and_raw_text_values_stay_hidden(self):
        before, after = row_snapshots(
            {"id": 8, "label": "row", "kind": "sample", "payload": "Private payload before"},
            {"id": 8, "label": "row", "kind": "sample", "payload": "Private payload after"},
        )
        self.assertTrue(before.changed)
        self.assertEqual(before.values, (StepValue("$.id", "number", 8),))
        self.assertEqual(after.values, (StepValue("$.id", "number", 8),))
        self.assertIn("$.payload", before.hidden_paths)
        step = StepHistory().record(GAME_A, "update", "samples", before=before, after=after)
        self.assertIsNotNone(step)
        self.assertNotIn("Private payload", repr(step))
        self.assertIn("value hidden", step.summary)

    def test_sensitive_hidden_paths_are_redacted_but_normal_sensitive_edits_keep_a_step(self):
        before, after = text_snapshots(
            '{"password":"same-length-a"}',
            '{"password":"same-length-b"}',
        )
        self.assertTrue(before.changed and after.changed)
        self.assertEqual(before.values, ())
        self.assertEqual(before.hidden_paths, ("$.[redacted]",))
        step = StepHistory().record(
            GAME_A, "edit", "credentials.json", before=before, after=after, scope="draft",
        )
        self.assertIsNotNone(step)
        self.assertIn("value hidden", step.summary)
        self.assertNotIn("password", repr(step).casefold())
        self.assertNotIn("same-length", repr(step))

        raw_hidden_before = StepSnapshot(
            "json_text", True, 1, hidden_paths=("$.PaSsWoRd", "$.privateColumn"), changed=True,
        )
        raw_hidden_after = StepSnapshot(
            "json_text", True, 1, hidden_paths=("$.PaSsWoRd", "$.privateColumn"), changed=True,
        )
        sanitized = StepHistory().record(
            GAME_A, "edit", "editor", before=raw_hidden_before, after=raw_hidden_after,
        )
        self.assertIsNotNone(sanitized)
        self.assertNotIn("password", repr(sanitized).casefold())
        self.assertNotIn("privateColumn", repr(sanitized))

    def test_record_rejects_unexpected_kinds_scopes_value_kinds_and_types(self):
        history = StepHistory()
        valid_before, valid_after = text_snapshots('{"score":1}', '{"score":2}')
        invalid_cases = (
            (StepSnapshot("unknown", True, 1, changed=True), valid_after, "saved"),
            (StepSnapshot("file", True, 1, values=(StepValue("$.score", "number", 1),), changed=True), valid_after, "saved"),
            (StepSnapshot("paths", True, 1, values=(StepValue("$.score", "number", 1),), changed=True), valid_after, "saved"),
            (valid_before, valid_after, "other"),
            (StepSnapshot("json_text", True, 1, values=(StepValue("$.score", "text", "raw"),), changed=True), valid_after, "saved"),
        )
        for before, after, scope in invalid_cases:
            self.assertIsNone(
                history.record(GAME_A, "edit", "data.json", before=before, after=after, scope=scope),
            )
        self.assertIsNone(
            history.record(GAME_A, "edit", "data.json", before=valid_before, after=valid_after, count="one"),
        )
        self.assertEqual(history.for_game(GAME_A), ())

    def test_game_close_does_not_reset_global_sequence(self):
        history = StepHistory(max_steps=4)
        before, after = text_snapshots('{"x":1}', '{"x":2}')
        first = history.record(GAME_A, "edit", "a.json", before=before, after=after)
        self.assertEqual(history.close_game(GAME_A), 1)
        second = history.record(GAME_A, "edit", "a.json", before=before, after=after)
        self.assertEqual(first.number, 1)
        self.assertEqual(second.number, 2)


    # OpenAI-Codex_WorkspaceStepsAQ: An export retains its source and hides the copy path.
    def test_export_copy_preserves_source_metadata(self):
        from shadowplayer_worker.workspace.learning_workspace_steps import exported_copy_snapshots

        before, after = exported_copy_snapshots("folder/example.json")
        self.assertEqual(before.paths, ("folder/example.json",))
        self.assertEqual(after.paths, before.paths)
        self.assertTrue(before.present and after.present)
        self.assertTrue(after.changed)
        self.assertEqual(after.hidden_paths, ("[path hidden]",))
        history = StepHistory(max_steps=2)
        step = history.record(GAME_A, "export_items", "folder/example.json",
                              before=before, after=after, count=1)
        self.assertIsNotNone(step)
        self.assertIn("Exported copy; source retained", step.summary)


if __name__ == "__main__":
    unittest.main()

# OpenAI-Codex_steps36
# Layout: OpenAI-Codex_layout_architect
