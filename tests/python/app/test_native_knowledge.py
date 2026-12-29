"""Synthetic repository tests for the manual knowledge controller.

OpenAI-Codex_KnowledgeService53
OpenAI-Codex_SourceCode03
OpenAI-Codex_KnowledgeFixR
"""

import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import native_knowledge as knowledge
from shadowplayer_worker.app.native_knowledge import LANGUAGES, KnowledgeServiceError, NativeKnowledge


class FakeRepository:
    def __init__(self):
        self.names = {}
        self.values = {}
        self.histories = {}
        self.files = {}
        self.reads = []
        self.writes = []
        self.counter = 0
        self.fail_after_write = False

    def games(self):
        return [{"id": key, "name": name} for key, name in self.names.items()]

    def create_game(self, name):
        self.counter += 1
        key = f"{self.counter:032x}"
        self.names[key] = name
        return key

    def read(self, game_id, domain):
        assert domain == "knowledge" and game_id in self.names
        self.reads.append(game_id)
        return copy.deepcopy(self.values.get(game_id, (0, None)))

    def write(self, game_id, domain, expected_revision, value, summary):
        assert domain == "knowledge" and game_id in self.names
        revision, _ = self.values.get(game_id, (0, None))
        if revision != expected_revision:
            raise ValueError("conflict")
        revision += 1
        self.values[game_id] = (revision, copy.deepcopy(value))
        self.histories.setdefault(game_id, []).append(
            {"revision": revision, "summary": summary, "value": copy.deepcopy(value)})
        self.writes.append((game_id, revision, summary))
        if self.fail_after_write:
            raise OSError("private detail")
        return revision

    def history(self, game_id, domain):
        assert domain == "knowledge" and game_id in self.names
        return copy.deepcopy(self.histories.get(game_id, []))

    def read_import(self, path):
        return self.files[path]

    def write_export(self, path, data):
        if path in self.files:
            raise FileExistsError("private detail")
        self.files[path] = bytes(data)


class NativeKnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.repo = FakeRepository()
        self.service = NativeKnowledge()
        self.language = "en-US"

    def call(self, action, value="", edits=None, *, service=None, repo=None, query="", filter_index=0):
        return (service or self.service).handle(
            "workspace_knowledge",
            {"action": action, "value": value, "edits": edits or {}, "query": query,
             "filter": filter_index, "language": self.language},
            repository=repo or self.repo)

    def confirm(self, snapshot):
        self.assertTrue(snapshot["reviewing"])
        self.assertTrue(snapshot["can_confirm"])
        return self.call("confirm", snapshot["review_id"])

    def create_game(self, name):
        self.call("new-game")
        review = self.call("save", edits={"game-name": name})
        return self.confirm(review)["game_id"]

    def create_record(self, name, **values):
        self.call("new")
        edits = {"name": name, **values}
        review = self.call("save", edits=edits)
        return self.confirm(review)["rows"]

    def test_creation_navigation_and_game_isolation(self):
        initial = self.call("refresh")
        self.assertEqual(initial["game_id"], "")
        self.assertEqual(self.repo.reads, [])
        a = self.create_game("Game A")
        self.create_record("Card A", cost="2")
        b = self.create_game("Game B")
        self.assertNotEqual(a, b)
        self.assertEqual(self.call("refresh")["rows"], [])
        self.repo.reads.clear()
        result = self.call("game", a)
        self.assertEqual(self.repo.reads, [a])
        self.assertEqual(result["rows"][0]["title"], "Card A")
        self.assertEqual(self.call("game", b)["rows"], [])
        self.assertEqual(len(self.repo.writes), 3)

    def test_edit_cancel_noop_and_single_step(self):
        game = self.create_game("Game")
        row = self.create_record("Card", cost="2")[0]
        before = len(self.repo.writes)
        self.call("select", row["id"])
        review = self.call("save", edits={"name": "Changed"})
        self.assertEqual(len(self.repo.writes), before)
        cancelled = self.call("cancel-review")
        self.assertTrue(cancelled["dirty"])
        self.assertEqual(len(self.repo.writes), before)
        self.call("discard")
        self.call("select", row["id"])
        self.assertFalse(self.call("save")["reviewing"])
        review = self.call("save", edits={"name": "Changed"})
        self.confirm(review)
        self.assertEqual(len(self.repo.writes), before + 1)
        revision, data = self.repo.values[game]
        self.assertEqual(revision, len(data["steps"]))
        self.assertEqual(data["manual"]["records"][0]["version"], 2)

    def test_stale_confirmation_and_changed_draft_do_not_write(self):
        game = self.create_game("Game")
        self.call("new")
        review = self.call("save", edits={"name": "Draft"})
        other = NativeKnowledge()
        self.call("game", game, service=other)
        self.call("new", service=other)
        other_review = self.call("save", edits={"name": "Other"}, service=other)
        other.handle("workspace_knowledge",
                     {"action": "confirm", "value": other_review["review_id"], "edits": {},
                      "query": "", "filter": 0, "language": self.language}, repository=self.repo)
        count = len(self.repo.writes)
        stale = self.call("confirm", review["review_id"])
        self.assertFalse(stale["reviewing"])
        self.assertEqual(len(self.repo.writes), count)
        self.call("discard")
        self.call("refresh")
        self.call("new")
        review = self.call("save", edits={"name": "First"})
        self.call("confirm", review["review_id"], edits={"name": "Changed after review"})
        self.assertEqual(len(self.repo.writes), count)

    def test_custom_fields_catalogue_and_delete_review(self):
        self.create_game("Game")
        self.assertEqual(self.call("new-field")["view"], 1)
        review = self.call("save", edits={"field-key": "rarity", "field-label": "Rarity",
                                          "field-kind": "text", "required": "false"})
        self.confirm(review)
        self.call("new")
        review = self.call("save", edits={"name": "Card", "rarity": "rare"})
        row = self.confirm(review)["rows"][0]
        self.call("select", row["id"])
        review = self.call("review-delete", row["id"])
        count = len(self.repo.writes)
        self.call("cancel-review")
        self.assertEqual(len(self.repo.writes), count)
        self.confirm(self.call("review-delete", row["id"]))
        self.assertEqual(self.call("refresh")["rows"], [])
        self.call("section", "2")
        self.create_record("Catalogue card", effect="Effect", trigger="On draw")
        self.assertEqual(self.call("refresh")["rows"][0]["title"], "Catalogue card")

    def test_profiles_copy_and_conflicts(self):
        self.create_game("Game")
        self.call("section", "1")
        self.call("new-profile")
        result = self.confirm(self.call("save", edits={"profile-name": "Default"}))
        self.call("new")
        strokes = '[{"duration_ms":100,"controls":[{"source":"keyboard","code":"A","slot":null}]}]'
        self.confirm(self.call("save", edits={"binding-action": "First", "strokes": strokes}))
        self.call("new")
        result = self.confirm(self.call("save", edits={"binding-action": "Second", "strokes": strokes}))
        self.assertEqual(len(result["rows"]), 2)
        self.assertTrue(all(row["conflict_id"] for row in result["rows"]))
        self.assertEqual(self.call("profiles")["view"], 2)
        profile = self.call("refresh")["rows"][0]["id"]
        self.call("copy-profile", profile)
        self.confirm(self.call("save", edits={"profile-name": "Copy"}))
        self.call("profiles")
        self.assertEqual(len(self.call("refresh")["rows"]), 2)

    def test_export_import_and_history_restore(self):
        game = self.create_game("Game")
        self.create_record("Original")
        self.confirm(self.call("review-export", "/synthetic/export.json"))
        saved = self.repo.files["/synthetic/export.json"]
        self.assertEqual(json.loads(saved)["game_id"], game)
        self.call("new")
        self.confirm(self.call("save", edits={"name": "Later"}))
        self.call("section", "4")
        self.call("select-step", "2")
        self.confirm(self.call("review-restore", "2"))
        self.call("section", "0")
        self.assertEqual([r["title"] for r in self.call("refresh")["rows"]], ["Original"])
        review = self.call("preview-import", "/synthetic/export.json")
        self.assertTrue(review["reviewing"])
        self.assertFalse(review["can_confirm"])
        self.call("cancel-review")
        self.assertEqual(self.repo.files["/synthetic/export.json"], saved)

    def test_import_source_change_and_cross_game_rejected(self):
        game = self.create_game("Game")
        self.create_record("Original")
        self.confirm(self.call("review-export", "/synthetic/export.json"))
        row = self.call("refresh")["rows"][0]
        self.call("select", row["id"])
        self.confirm(self.call("save", edits={"name": "Changed"}))
        review = self.call("preview-import", "/synthetic/export.json")
        self.assertTrue(review["can_confirm"])
        self.repo.files["/synthetic/export.json"] = b"{}"
        count = len(self.repo.writes)
        self.call("confirm", review["review_id"])
        self.assertEqual(len(self.repo.writes), count)
        self.repo.files["/synthetic/export.json"] = json.dumps({"game_id": game}).encode()
        self.assertFalse(self.call("preview-import", "/synthetic/export.json")["reviewing"])
        other = self.create_game("Other")
        self.assertNotEqual(other, game)
        self.repo.files["/synthetic/export.json"] = json.dumps(self.repo.values[game][1]).encode()
        self.assertFalse(self.call("preview-import", "/synthetic/export.json")["reviewing"])

    def test_unknown_write_is_not_retried_and_draft_is_retained(self):
        game = self.create_game("Game")
        self.call("new")
        review = self.call("save", edits={"name": "Card"})
        self.repo.fail_after_write = True
        result = self.call("confirm", review["review_id"])
        count = len(self.repo.writes)
        self.assertTrue(result["dirty"])
        self.assertFalse(result["can_save"])
        self.assertNotIn("private detail", result["notice"])
        self.call("refresh")
        self.assertEqual(len(self.repo.writes), count)
        self.repo.fail_after_write = False
        result = self.call("discard")
        self.assertEqual(result["game_id"], game)
        self.assertEqual(result["rows"][0]["title"], "Card")

    def test_root_change_hides_old_data_and_languages_are_exact(self):
        self.create_game("Private")
        self.call("new")
        self.call("edit", edits={"name": "Draft"})
        other = FakeRepository()
        hidden = self.call("refresh", repo=other)
        self.assertEqual(hidden["games"], [])
        self.assertEqual(hidden["rows"], [])
        self.assertEqual(hidden["game_id"], "")
        self.assertEqual(hidden["view"], 0)
        self.assertEqual(other.reads, [])
        self.call("discard")
        self.assertEqual(self.call("refresh", repo=other)["games"], [])
        for language in LANGUAGES:
            self.language = language
            self.assertTrue(self.call("refresh", repo=other)["notice"])
        self.language = "zh"
        with self.assertRaises(KnowledgeServiceError):
            self.call("refresh", repo=other)

    def test_invalid_fields_and_requests_never_write(self):
        self.create_game("Game")
        count = len(self.repo.writes)
        self.call("new")
        result = self.call("save", edits={"name": "Card", "cost": "NaN"})
        self.assertFalse(result["can_save"])
        self.assertFalse(result["reviewing"])
        self.assertEqual(len(self.repo.writes), count)
        self.call("discard")
        with self.assertRaises(KnowledgeServiceError):
            self.call("refresh", filter_index=True)
        with self.assertRaises(KnowledgeServiceError):
            self.service.handle("other", {}, repository=self.repo)
        self.assertEqual(len(self.repo.writes), count)


    def test_action_review_and_import_labels_in_every_language(self):
        review_kinds = knowledge._ACTIONS | {"export"}
        line_keys = ("new", "update", "duplicate", "error", "skipped", "conflict", "unchanged")
        expected_unknown = ("Unknown item", "Unknown item", "未知項目", "未知項目", "未知项")
        expected_fields = (
            ("Create field", "Edit field", "Delete field", "Copy profile", "Edit profile"),
            ("Create field", "Edit field", "Delete field", "Copy profile", "Edit profile"),
            ("建立欄位", "編輯欄位", "刪除欄位", "複製配置", "編輯配置"),
            ("建立欄位", "編輯欄位", "刪除欄位", "複製配置", "編輯配置"),
            ("创建字段", "编辑字段", "删除字段", "复制配置", "编辑配置"),
        )
        field_keys = ("create-field", "edit-field", "delete-field", "copy-profile", "edit-profile")
        for index, language in enumerate(LANGUAGES):
            for key in review_kinds | set(line_keys) | {"unknown"}:
                with self.subTest(language=language, key=key):
                    self.assertIn(key, knowledge._TEXT)
                    self.assertEqual(len(knowledge._TEXT[key]), len(LANGUAGES))
                    self.assertTrue(knowledge._t(language, key))
            self.assertEqual(tuple(knowledge._t(language, key) for key in field_keys),
                             expected_fields[index])
            self.assertEqual(knowledge._t(language, "private-unrecognized-key"), expected_unknown[index])
            for kind in review_kinds:
                with self.subTest(language=language, kind=kind):
                    service = NativeKnowledge()
                    service._language = language
                    service._queue(kind, lines=tuple((key, "") for key in line_keys))
                    snapshot = service._snapshot({})
                    self.assertEqual(snapshot["review_title"], knowledge._t(language, kind))
                    self.assertEqual(snapshot["review_lines"],
                                     [knowledge._t(language, key) for key in line_keys])


    def test_portable_record_ids_import_edit_and_isolate_games(self):
        first = self.create_game("First")
        source = knowledge._domain(first, copy.deepcopy(self.repo.values[first][1]))
        manual_id, card_id = "Manual.v1_2-ABC", "Card.v1-2"
        source.manual.create_record(manual_id, {"name": "Manual"}, confirmed=True)
        source.catalogue.create_record(card_id, {"name": "Card"}, confirmed=True)
        bindings, profile_id = knowledge._game_bindings(source).create_profile("Keys")
        binding = knowledge.Binding.create("Jump", knowledge._strokes(
            '[{"duration_ms":100,"controls":[{"source":"keyboard","code":"A","slot":null}]}]'))
        bindings = bindings.edit_profile(profile_id, bindings=(binding,))
        knowledge._set_bindings(source, bindings)
        source.add_step("import", 0, "")
        path = "/synthetic/portable.json"
        self.repo.files[path] = knowledge._json(source.data()).encode("utf-8")
        review = self.call("preview-import", path)
        self.assertTrue(review["can_confirm"])
        self.confirm(review)
        for section, item_id, title in (("0", manual_id, "Manual"), ("2", card_id, "Card")):
            self.call("section", section)
            row = self.call("refresh")["rows"][0]
            self.assertEqual((row["id"], row["title"]), (item_id, title))
            self.call("select", item_id)
            self.confirm(self.call("save", edits={"name": title + " edited"}))
            row = self.call("refresh")["rows"][0]
            self.assertEqual((row["id"], row["title"], row["version"]),
                             (item_id, title + " edited", "2"))
        self.call("section", "1")
        row = self.call("refresh")["rows"][0]
        self.assertEqual(row["id"], binding.id)
        self.call("select", binding.id)
        self.confirm(self.call("save", edits={"binding-action": "Jump edited"}))
        self.call("profiles")
        self.assertEqual(self.call("refresh")["rows"][0]["id"], profile_id)
        self.call("profiles")
        self.confirm(self.call("review-export", "/synthetic/roundtrip.json"))
        exported = json.loads(self.repo.files["/synthetic/roundtrip.json"])
        restored = knowledge._domain(first, exported)
        self.assertEqual(restored.manual.get(manual_id).values["name"], "Manual edited")
        self.assertEqual(restored.catalogue.get(card_id).values["name"], "Card edited")
        self.assertEqual(knowledge._game_bindings(restored).profile(profile_id).bindings[0].action,
                         "Jump edited")

        count = len(self.repo.writes)
        for domain_name in ("manual", "catalogue", "binding"):
            with self.subTest(invalid_import=domain_name):
                bad = copy.deepcopy(exported)
                if domain_name == "binding":
                    bad["bindings"]["games"][0]["profiles"][0]["bindings"][0]["id"] = "binding.v1"
                else:
                    bad[domain_name]["records"][0]["id"] = "../bad"
                bad_path = "/synthetic/invalid.json"
                self.repo.files[bad_path] = knowledge._json(bad).encode("utf-8")
                self.assertFalse(self.call("preview-import", bad_path)["can_confirm"])
                self.assertEqual(len(self.repo.writes), count)
                self.assertEqual(self.repo.files[bad_path], knowledge._json(bad).encode("utf-8"))

        second = self.create_game("Second")
        self.call("section", "0")
        self.assertEqual(self.call("refresh")["rows"], [])
        self.assertFalse(self.call("preview-import", path)["can_confirm"])
        self.call("game", first)
        self.assertEqual(self.call("refresh")["rows"][0]["id"], manual_id)
        self.assertNotEqual(first, second)
        self.assertEqual(knowledge._domain(first, self.repo.values[first][1]).manual.get(manual_id)
                         .values["name"], "Manual edited")

    def test_engine_maps_rejected_knowledge_envelope_without_writing(self):
        from shadowplayer_worker.app import native_engine

        game = self.create_game("Game")
        before = copy.deepcopy((self.repo.names, self.repo.values, self.repo.histories, self.repo.writes))
        service, repo = self.service, self.repo

        class KnowledgeDelegate:
            def handle(self, op, params):
                return service.handle(op, params, repository=repo)

            def close(self):
                pass

        engine = native_engine._Engine()
        engine._delegates["workspace_"] = KnowledgeDelegate()
        params = {"action": "select", "value": "a\0b", "edits": {}, "query": "",
                  "filter": 0, "language": self.language}
        try:
            with self.assertRaises(native_engine.EngineError) as error:
                engine.handle("workspace_knowledge", params)
            self.assertEqual(error.exception.code, "delegate_error")
            params["value"] = "../card"
            result = engine.handle("workspace_knowledge", params)
            self.assertEqual(result["notice"], knowledge._t(self.language, "invalid"))
            self.assertEqual(result["game_id"], game)
            self.assertFalse(result["can_confirm"])
            self.assertEqual((self.repo.names, self.repo.values, self.repo.histories, self.repo.writes), before)
        finally:
            self.assertTrue(engine.close())

    def test_identifier_domains_reject_invalid_values_without_writes(self):
        game = self.create_game("Game")
        count = len(self.repo.writes)
        before = copy.deepcopy((self.repo.names, self.repo.values, self.repo.histories))
        selected = self.call("refresh")["selected_id"]

        # Valid wire strings can still be invalid identifiers. These reach
        # dispatch and return the localized, controlled invalid notice.
        for invalid in ("../card", ".card", "card/name", "card\\\\name", "é", "a" * 65):
            with self.subTest(record=invalid):
                with self.assertRaisesRegex(KnowledgeServiceError, "^invalid$"):
                    knowledge._record_id(invalid)
                result = self.call("select", invalid)
                self.assertEqual(result["notice"], knowledge._t(self.language, "invalid"))
                self.assertFalse(result["can_confirm"])
                self.assertEqual(result["game_id"], game)
                self.assertEqual(result["selected_id"], selected)
                self.assertEqual(len(self.repo.writes), count)
                self.assertEqual((self.repo.names, self.repo.values, self.repo.histories), before)
        self.assertEqual(knowledge._record_id("A" + "x" * 63), "A" + "x" * 63)
        for invalid in ("card.v1", "A" * 32, "a" * 31, "../" + "a" * 32):
            with self.subTest(uuid=invalid):
                for validate in (knowledge._game_id, knowledge._binding_id):
                    with self.assertRaisesRegex(KnowledgeServiceError, "^invalid$"):
                        validate(invalid)
                result = self.call("game", invalid)
                self.assertEqual(result["notice"], knowledge._t(self.language, "invalid"))
                self.assertFalse(result["can_confirm"])
                self.assertEqual(result["game_id"], game)
                self.assertEqual(len(self.repo.writes), count)
                self.assertEqual((self.repo.names, self.repo.values, self.repo.histories), before)

        with self.assertRaisesRegex(KnowledgeServiceError, "^invalid$"):
            knowledge._record_id("a\0b")

        # Invalid envelopes fail before dispatch or repository access.
        for invalid in ("a\0b", "\ud800", "a" * 4097, None, True):
            with self.subTest(envelope=repr(invalid)):
                reads = list(self.repo.reads)
                with self.assertRaisesRegex(KnowledgeServiceError, "^invalid$"):
                    self.call("select", invalid)
                self.assertEqual(self.repo.reads, reads)
                self.assertEqual(len(self.repo.writes), count)
                self.assertEqual((self.repo.names, self.repo.values, self.repo.histories), before)
        self.call("new-field")
        invalid_field = self.call("save", edits={"field-key": "bad.field", "field-label": "Field",
                                                "field-kind": "text", "required": "false"})
        self.assertFalse(invalid_field["can_confirm"])
        self.assertEqual(len(self.repo.writes), count)
        self.call("discard")
        data = copy.deepcopy(self.repo.values[game][1])
        data["steps"][0]["subject"] = "card.v1"
        with self.assertRaises(ValueError):
            knowledge._domain(game, data)
        self.assertFalse(knowledge._step_subject("save", 1, "binding.v1"))
        self.assertTrue(knowledge._step_subject("save", 0, "card.v1"))
        self.assertFalse(knowledge._step_subject("create-field", 0, "bad.field"))
        self.assertFalse(knowledge._step_subject("save", 2, "../card"))
        self.assertEqual(len(self.repo.writes), count)


if __name__ == "__main__":
    unittest.main()
