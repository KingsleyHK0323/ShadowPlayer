"""Synthetic tests for the in-memory manual game knowledge contract.

OpenAI-Codex_Knowledge53
"""

import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.workspace.game_knowledge import (
    FieldSpec,
    GameKnowledge,
    KnowledgeError,
    KnowledgeLibrary,
    MAX_BATCH,
)


class GameKnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.game = GameKnowledge("game-a")

    def assert_error(self, code, callback, *args, **kwargs):
        with self.assertRaises(KnowledgeError) as caught:
            callback(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_games_are_independent_and_selection_does_not_edit(self):
        library = KnowledgeLibrary()
        self.assertFalse(library.create_game("a"))
        self.assertEqual(library.game_ids, ())
        self.assertTrue(library.create_game("a", confirmed=True))
        self.assertTrue(library.create_game("b", confirmed=True))
        a = library.select("a")
        a.set_fields([FieldSpec("rarity", "text", True, "Rarity")], confirmed=True)
        a.create_record("same-id", {"name": "Same", "rarity": "rare"}, confirmed=True)
        b = library.select("b")
        self.assertIsNone(b.get("same-id"))
        self.assertEqual(b.fields, ())
        b.create_record("same-id", {"name": "Same", "cost": 2}, confirmed=True)
        self.assertEqual(library.select("a").get("same-id").values["rarity"], "rare")
        self.assertEqual(len(a.steps), 3)
        self.assertEqual(len(b.steps), 2)
        self.assert_error("unknown_game", library.select, "missing")
        self.assertIs(library.current, a)
        self.assert_error("duplicate_game", library.create_game, "a", confirmed=True)

    def test_fields_validate_without_partial_changes(self):
        self.assertTrue(self.game.set_fields([FieldSpec("tag", "text")], confirmed=True))
        self.assertEqual(self.game.fields[0].label, "")
        self.assertTrue(self.game.set_fields([], confirmed=True))
        fields = [FieldSpec("level", "integer", True, "Level"),
                  FieldSpec("rare", "boolean", False, "Rare"),
                  FieldSpec("ratio", "number", False, "Ratio")]
        self.assertTrue(self.game.set_fields(fields, confirmed=True))
        before = self.game.to_json()
        for values in ({"name": "Card"}, {"name": "Card", "level": True},
                       {"name": "Card", "level": 1, "rare": 1},
                       {"name": "Card", "level": 1, "ratio": float("nan")},
                       {"name": "", "level": 1}, {"name": "Card", "level": 1, "extra": 0}):
            with self.subTest(values=values), self.assertRaises(KnowledgeError):
                self.game.create_record("card", values, confirmed=True)
            self.assertEqual(self.game.to_json(), before)
        self.assertTrue(self.game.create_record(
            "card", {"name": "Card", "level": 1, "rare": False, "ratio": 0.5}, confirmed=True))
        before = self.game.to_json()
        self.assert_error("unknown_field", self.game.set_fields, [], confirmed=True)
        self.assertEqual(self.game.to_json(), before)
        self.assert_error("duplicate_field", self.game.set_fields, [fields[0], fields[0]], confirmed=True)
        self.assert_error("invalid_field", self.game.set_fields,
                          [FieldSpec("name", "text", False, "Name")], confirmed=True)

    def test_cancel_noop_versions_and_deletion(self):
        original = self.game.to_json()
        self.assertFalse(self.game.create_record("a", {"name": "Same"}))
        self.assertEqual(self.game.to_json(), original)
        self.assertTrue(self.game.create_record("a", {"name": "Same"}, confirmed=True))
        self.assertTrue(self.game.create_record("b", {"name": "Same"}, confirmed=True))
        self.assertFalse(self.game.edit_record("a", {"name": "Same"}, expected_version=1, confirmed=True))
        self.assertFalse(self.game.edit_record("a", {"name": "Other"}, expected_version=1))
        self.assertTrue(self.game.edit_record("a", {"name": "Other"}, expected_version=1, confirmed=True))
        self.assert_error("stale_record", self.game.delete_record, "a", expected_version=1, confirmed=True)
        self.assertFalse(self.game.delete_record("a", expected_version=2))
        self.assertTrue(self.game.delete_record("a", expected_version=2, confirmed=True))
        self.assertIsNone(self.game.get("a"))
        self.assertEqual(self.game.get("a", include_deleted=True).version, 3)
        self.assert_error("duplicate_id", self.game.create_record, "a", {"name": "New"}, confirmed=True)
        self.assertTrue(self.game.restore_record("a", expected_version=3, confirmed=True))
        self.assertEqual(self.game.get("a").version, 4)
        history = self.game.record_history("a")
        self.assertEqual([s.action for s in history],
                         ["create_record", "edit_record", "delete_record", "restore_record"])
        self.assertEqual([s.number for s in self.game.steps], list(range(1, 7)))
        self.assertEqual(history[1].before["values"]["name"], "Same")
        self.assertEqual(history[1].after["values"]["name"], "Other")

    def test_search_filters_and_detached_values(self):
        self.game.set_fields([FieldSpec("tag", "text", False, "Tag")], confirmed=True)
        self.game.create_record("b", {"name": "Straße", "tag": "rare", "cost": 1}, confirmed=True)
        self.game.create_record("a", {"name": "Other", "tag": "common", "cost": 1.0}, confirmed=True)
        self.assertEqual([r.id for r in self.game.search("STRASSE")], ["b"])
        self.assertEqual([r.id for r in self.game.search(filters={"cost": 1})], ["b"])
        self.assertEqual([r.id for r in self.game.search(filters={"tag": "common"})], ["a"])
        self.assert_error("unknown_field", self.game.search, filters={"missing": 1})
        values = self.game.get("b").values
        values["name"] = "Changed outside"
        archive = self.game.to_dict()
        archive["records"].clear()
        self.assertEqual(self.game.get("b").values["name"], "Straße")
        self.assertEqual(len(self.game.search()), 2)

    def test_batch_preview_atomic_stale_and_one_step(self):
        self.game.create_record("a", {"name": "A"}, confirmed=True)
        rows = [{"id": "a", "values": {"name": "A"}},
                {"id": "b", "values": {"name": "B"}},
                {"id": "a2", "values": {"name": "A"}},
                {"id": "a", "values": {"name": "Different"}}]
        plan = self.game.preview_import(rows)
        self.assertEqual([item.status for item in plan.items], ["duplicate", "new", "new", "error"])
        before = self.game.to_json()
        self.assert_error("invalid_plan", self.game.apply_import, plan, confirmed=True)
        self.assertEqual(self.game.to_json(), before)
        plan = self.game.preview_import([{"id": "a", "values": {"name": "Updated"}},
                                         {"id": "b", "values": {"name": "B"}}])
        self.assertEqual([item.status for item in plan.items], ["update", "new"])
        self.assertFalse(self.game.apply_import(plan))
        self.assertTrue(self.game.apply_import(plan, confirmed=True))
        self.assertEqual(self.game.steps[-1].action, "import_records")
        self.assertEqual(len(self.game.steps), 3)
        self.assertEqual(self.game.get("a").version, 2)
        self.assertEqual(self.game.get("b").version, 1)
        self.assert_error("stale_plan", self.game.apply_import, plan, confirmed=True)
        duplicate = self.game.preview_import([{"id": "b", "values": {"name": "B"}}])
        self.assertFalse(self.game.apply_import(duplicate, confirmed=True))
        self.assertEqual(len(self.game.steps), 3)
        self.assert_error("batch_limit", self.game.preview_import, [{}] * (MAX_BATCH + 1))

    def test_invalid_batch_never_partially_applies(self):
        plan = self.game.preview_import([{"id": "good", "values": {"name": "Good"}},
                                         {"id": "bad", "values": {"name": 42}}])
        self.assertFalse(plan.valid)
        self.assertEqual(plan.items[1].code, "invalid_text")
        before = self.game.to_json()
        self.assert_error("invalid_plan", self.game.apply_import, plan, confirmed=True)
        self.assertEqual(self.game.to_json(), before)
        self.assertIsNone(self.game.get("good"))

    def test_archive_roundtrip_and_audit_validation(self):
        self.game.set_fields([FieldSpec("level", "integer", False, "Level")], confirmed=True)
        self.game.create_record("x", {"name": "Card", "level": 2}, confirmed=True)
        self.game.edit_record("x", {"name": "Card", "level": 3}, expected_version=1, confirmed=True)
        self.game.apply_import(self.game.preview_import([
            {"id": "y", "values": {"name": "Card", "level": 4}}]), confirmed=True)
        self.game.delete_record("x", expected_version=2, confirmed=True)
        raw = self.game.to_json()
        restored = GameKnowledge.from_json(raw)
        self.assertEqual(restored.to_json(), raw)
        self.assertEqual(restored.get("x", include_deleted=True).version, 3)
        for mutate in (
            lambda a: a["records"][0].update(version=99),
            lambda a: a["steps"][1].update(number=True),
            lambda a: a["steps"][2].update(before={"wrong": 1}),
            lambda a: a["steps"][2].update(action=[]),
            lambda a: a.update(extra="unexpected"),
        ):
            archive = copy.deepcopy(self.game.to_dict())
            mutate(archive)
            with self.subTest(archive=archive), self.assertRaises(KnowledgeError):
                GameKnowledge.from_dict(archive)
        with self.assertRaises(KnowledgeError):
            GameKnowledge.from_json('{"schema":"x","schema":"y"}')
        with self.assertRaises(KnowledgeError):
            GameKnowledge.from_json('{"value":NaN}')

    def test_restore_preview_staleness_history_and_roundtrip(self):
        library = KnowledgeLibrary()
        library.create_game("a", confirmed=True)
        current = library.select("a")
        current.create_record("x", {"name": "Original"}, confirmed=True)
        current.create_record("z", {"name": "Removed"}, confirmed=True)
        incoming = GameKnowledge("a")
        incoming.create_record("x", {"name": "Restored"}, confirmed=True)
        incoming.create_record("y", {"name": "New"}, confirmed=True)
        plan = library.preview_restore(incoming.to_json())
        before = current.to_json()
        self.assertFalse(library.restore(plan))
        self.assertEqual(current.to_json(), before)
        self.assertTrue(library.restore(plan, confirmed=True))
        self.assertIs(library.current, current)
        self.assertEqual(current.steps[-1].action, "restore_archive")
        self.assertEqual(current.get("x").version, 2)
        self.assertIsNone(current.get("z"))
        self.assertTrue(current.get("z", include_deleted=True).deleted)
        self.assertEqual(len(current.record_history("x")), 2)
        self.assertEqual(GameKnowledge.from_json(current.to_json()).to_json(), current.to_json())
        self.assert_error("stale_plan", library.restore, plan, confirmed=True)
        new_game = GameKnowledge("b")
        new_game.create_record("x", {"name": "Independent"}, confirmed=True)
        self.assertTrue(library.restore(library.preview_restore(new_game.to_dict()), confirmed=True))
        self.assertIs(library.current, current)
        self.assertEqual(library.select("b").to_json(), new_game.to_json())

    def test_strict_types_ids_and_no_mutation_on_failure(self):
        before = self.game.to_json()
        for bad in ("", "../other", "a/b", "a\0b", True, 42):
            with self.subTest(bad=bad), self.assertRaises(KnowledgeError):
                self.game.create_record(bad, {"name": "Card"}, confirmed=True)
        self.assert_error("invalid_confirmation", self.game.create_record,
                          "id", {"name": "Card"}, confirmed=1)
        self.assert_error("invalid_text", self.game.create_record,
                          "id", {"name": "\ud800"}, confirmed=True)
        self.assertEqual(self.game.to_json(), before)
        self.game.create_record("id", {"name": "Card"}, confirmed=True)
        self.assert_error("invalid_version", self.game.edit_record,
                          "id", {"name": "Card"}, expected_version=True, confirmed=True)
        self.assertEqual(json.loads(self.game.to_json())["records"][0]["version"], 1)


if __name__ == "__main__":
    unittest.main()
