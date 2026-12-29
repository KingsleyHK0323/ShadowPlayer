"""Synthetic repository tests for the manual knowledge controller.

OpenAI-Codex_BindingsServiceAD
OpenAI-Codex_CatalogueImportAD

OpenAI-Codex_ChangeLanguageAC

OpenAI-Codex_KnowledgeService53
OpenAI-Codex_SourceCode03
OpenAI-Codex_KnowledgeFixR
OpenAI-Codex_StepsServiceV
OpenAI-Codex_KnowledgeFixW
"""

# OpenAI-Codex_BindingServiceAF
# OpenAI-Codex_BindingTextAF
# OpenAI-Codex_KnowledgeLocaleAI
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import native_knowledge as knowledge
from shadowplayer_worker.app.native_knowledge import LANGUAGES, KnowledgeServiceError, NativeKnowledge


_UNSPECIFIED = object()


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

    def create_game_with_knowledge(self, name, game_id, value):
        if game_id in self.names or any(n.casefold() == name.casefold() for n in self.names.values()):
            raise ValueError("conflict")
        self.names[game_id] = name
        self.write(game_id, "knowledge", 0, value, "knowledge:create-game", expected_value=None)
        return game_id

    def create_game_from_knowledge(self, name, game_id, value):
        if game_id in self.names or any(n.casefold() == name.casefold() for n in self.names.values()):
            raise ValueError("conflict")
        self.names[game_id] = name
        self.write(game_id, "knowledge", 0, value, "knowledge:restore")
        return game_id

    def read(self, game_id, domain):
        assert domain == "knowledge" and game_id in self.names
        self.reads.append(game_id)
        return copy.deepcopy(self.values.get(game_id, (0, None)))

    def write(self, game_id, domain, expected_revision, value, summary, *, expected_value=_UNSPECIFIED):
        assert domain == "knowledge" and game_id in self.names
        revision, current = self.values.get(game_id, (0, None))
        if (revision != expected_revision or
                (expected_value is not _UNSPECIFIED and knowledge._json(current) != knowledge._json(expected_value))):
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


class ChangeRepository(FakeRepository):
    """Bounded synthetic audit projection, separate from document contents."""

    def __init__(self):
        super().__init__()
        self.changes = {}
        self.change_reads = []
        self.change_error = False
        self.change_override = None

    def document_steps(self, game_id, *, before_seq=None, limit=20):
        self.change_reads.append((game_id, before_seq, limit))
        if self.change_error:
            raise OSError("private fixture detail")
        if self.change_override is not None:
            return self.change_override
        entries = [item for item in self.changes.get(game_id, [])
                   if before_seq is None or item["seq"] < before_seq]
        return {"items": copy.deepcopy(entries[:limit]), "has_more": len(entries) > limit}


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

    def test_display_schema_is_opt_in_and_does_not_translate_user_text(self):
        self.create_game("Game")
        for key, label, kind in (("custom", "Name", "text"), ("flag", "Yes", "boolean")):
            self.call("new-field")
            self.confirm(self.call("save", edits={"field-key": key, "field-label": label,
                                                  "field-kind": kind, "required": "false"}))
        self.call("section", "0")
        snapshot = self.call("new")
        self.assertNotIn("display", snapshot)
        reads, writes = list(self.repo.reads), list(self.repo.writes)
        for language in LANGUAGES:
            self.service._language = language
            display = self.service._display_schema(snapshot)
            self.assertEqual(display["fields"]["name"]["label"], "name")
            self.assertEqual(display["fields"]["custom"]["label"], "")
            self.assertEqual(display["fields"]["flag"]["label"], "")
            self.assertEqual(display["fields"]["flag"]["choices"], ["", "yes", "no"])
            self.assertEqual(display["texts"]["name"], list(knowledge._TEXT["name"]))
        self.assertEqual(self.repo.reads, reads)
        self.assertEqual(self.repo.writes, writes)
        params = {"action": "edit", "value": "", "edits": {"custom": "Name", "flag": "true"},
                  "query": "", "filter": 0, "language": "zh-TW"}
        result = self.service.handle("workspace_knowledge", dict(params, display_schema=1),
                                     repository=self.repo)
        self.assertEqual(result["display"]["fields"]["custom"]["label"], "")
        self.assertEqual(result["display"]["fields"]["flag"]["selected"], "true")
        self.assertEqual(result["display"]["fields"]["flag"]["type_label"], "boolean")
        self.assertEqual(next(f["type_label"] for f in result["fields"] if f["id"] == "flag"),
                         knowledge._t("zh-TW", "boolean"))
        self.assertEqual(next(f["type_label"] for f in snapshot["fields"] if f["id"] == "flag"), "")
        self.assertEqual(next(f["value"] for f in result["fields"] if f["id"] == "custom"), "Name")
        self.assertEqual(self.repo.writes, writes)
        for invalid in (True, 0, "1", None):
            with self.assertRaises(KnowledgeServiceError):
                self.service.handle("workspace_knowledge", dict(params, display_schema=invalid),
                                    repository=self.repo)
        self.assertIsNone(self.service._display_schema(dict(result, game_id="")))
        self.assertIsNone(self.service._display_schema(dict(result, reviewing=True)))

    def test_copy_schema_localizes_only_fixed_keys_without_extra_reads(self):
        # OpenAI-Codex_CopyServiceAK: User names and subjects never enter the copy projection.
        game = self.create_game("Private game label")
        self.create_record("Private record label", effect="Private effect")
        writes = list(self.repo.writes)
        for language in LANGUAGES:
            with self.subTest(language=language):
                params = {"action": "refresh", "value": "", "edits": {}, "query": "",
                          "filter": 0, "language": language, "display_schema": 1}
                before = len(self.repo.reads)
                legacy = self.service.handle("workspace_knowledge", params, repository=self.repo)
                legacy_reads = self.repo.reads[before:]
                self.assertNotIn("ui_copy", legacy)
                before = len(self.repo.reads)
                with patch.object(self.service, "_snapshot", wraps=self.service._snapshot) as snapshot:
                    current = self.service.handle("workspace_knowledge", dict(params, copy_schema=1),
                                                  repository=self.repo)
                snapshot.assert_called_once()
                self.assertEqual(self.repo.reads[before:], legacy_reads)
                copy_data = current.pop("ui_copy")
                self.assertEqual(current, legacy)
                self.assertEqual(copy_data["language"], language)
                index = LANGUAGES.index(language)
                self.assertEqual(copy_data["notice"][index], current["notice"])
                self.assertEqual([s["id"] for s in copy_data["steps"]],
                                 [s["id"] for s in current["steps"]])
                for item, original in zip(copy_data["steps"], current["steps"]):
                    self.assertEqual(item["title"][index], original["title"])
                    self.assertIsNone(item["detail"])
                encoded = json.dumps(copy_data, ensure_ascii=False)
                for private in (game, "Private game label", "Private record label", "Private effect"):
                    self.assertNotIn(private, encoded)
                self.assertEqual(self.repo.writes, writes)

    def test_copy_schema_changes_and_hidden_notices(self):
        self.repo = ChangeRepository()
        game = self.create_game("Private game")
        self.repo.changes[game] = [
            {"seq": 7, "domain": "video", "revision": 3, "action": "analyze"},
            {"seq": 5, "domain": "knowledge", "revision": 2, "action": "save"},
        ]
        self.call("section", "5")
        writes = list(self.repo.writes)

        def refresh():
            params = {"action": "refresh", "value": "", "edits": {}, "query": "",
                      "filter": 0, "language": self.language, "display_schema": 1, "copy_schema": 1}
            return self.service.handle("workspace_knowledge", params, repository=self.repo)

        for language in LANGUAGES:
            self.language = language
            result = refresh()
            copy_data = result["ui_copy"]
            index = LANGUAGES.index(language)
            self.assertEqual(copy_data["language"], language)
            self.assertEqual(copy_data["notice"][index], result["notice"])
            self.assertEqual(len(copy_data["steps"]), 2)
            for item, original in zip(copy_data["steps"], result["steps"]):
                self.assertEqual(item["id"], original["id"])
                self.assertEqual(item["title"][index], original["title"])
                self.assertEqual(item["detail"][index], original["detail"])
                self.assertTrue(all(len(text.encode("utf-8")) <= 1024
                                    for text in item["title"] + item["detail"]))
        self.repo.changes[game][0]["revision"] = 4
        result = refresh()
        self.assertEqual(result["ui_copy"]["notice"][4], knowledge._t("zh-CN", "stale"))
        self.repo.change_error = True
        result = refresh()
        self.assertEqual(result["ui_copy"]["notice"][4], knowledge._t("zh-CN", "failed"))
        self.assertEqual(result["notice"], result["ui_copy"]["notice"][4])
        self.assertEqual(result["ui_copy"]["steps"], [])
        self.assertEqual(result["game_id"], "")
        self.assertEqual(self.repo.writes, writes)

    def test_copy_schema_validation_and_review_do_not_write(self):
        self.create_game("Private game")
        self.call("new")
        review = self.call("save", edits={"name": "Private draft"})
        writes = list(self.repo.writes)
        params = {"action": "refresh", "value": "", "edits": {}, "query": "",
                  "filter": 0, "language": "zh-HK", "display_schema": 1}
        with patch.object(self.service, "_handle", wraps=self.service._handle) as handle:
            for invalid in (True, False, 0, 2, "1", None):
                with self.assertRaises(KnowledgeServiceError):
                    self.service.handle("workspace_knowledge", dict(params, copy_schema=invalid),
                                        repository=self.repo)
            without_display = {key: value for key, value in params.items() if key != "display_schema"}
            with self.assertRaises(KnowledgeServiceError):
                self.service.handle("workspace_knowledge", dict(without_display, copy_schema=1),
                                    repository=self.repo)
            handle.assert_not_called()
        result = self.service.handle("workspace_knowledge", dict(params, copy_schema=1), repository=self.repo)
        self.assertTrue(result["reviewing"])
        self.assertEqual(result["review_id"], review["review_id"])
        self.assertEqual(result["ui_copy"]["notice"][2], result["notice"])
        self.assertNotIn("Private draft", json.dumps(result["ui_copy"], ensure_ascii=False))
        self.assertNotIn(review["review_id"], json.dumps(result["ui_copy"], ensure_ascii=False))
        self.assertEqual(self.repo.writes, writes)
        for bad in ("", "bad\ntext", "x" * 1025, "\x7f"):
            with self.assertRaises(KnowledgeServiceError):
                knowledge._checked_copy([bad] * 5)

    def test_knowledge_transfer_paths_and_scope(self):
        game = self.create_game("Source")
        self.create_record("Name", cost="0", value="0", effect="Cost · Name", trigger="Yes")
        self.call("section", "3")
        before = copy.deepcopy(self.repo.values[game])
        writes = list(self.repo.writes)
        for language in LANGUAGES:
            self.language = language
            for suffix in (".json", ".spknowledge"):
                path = "/synthetic/knowledge" + suffix
                review = self.call("review-export", path)
                self.assertTrue(review["can_confirm"])
                lines = "\n".join(review["review_lines"])
                self.assertIn(knowledge._t(language, "scope-note"), lines)
                self.assertIn(knowledge._t(language, "manual-records"), lines)
                self.assertIn(knowledge._t(language, "binding-count"), lines)
                self.call("cancel-review")
                self.assertNotIn(path, self.repo.files)
        self.language = "en-US"
        for suffix in (".json", ".spknowledge"):
            path = "/synthetic/knowledge" + suffix
            self.confirm(self.call("review-export", path))
            original = self.repo.files[path]
            self.assertEqual(knowledge._domain(game, knowledge._parse(original.decode("utf-8"))).data(),
                             before[1])
            self.call("restore-game")
            review = self.call("save", edits={"game-name": "Copy " + suffix, "restore-path": path})
            self.assertTrue(review["can_confirm"])
            self.assertIn(knowledge._t(self.language, "scope-note"), "\n".join(review["review_lines"]))
            new_game = self.confirm(review)["game_id"]
            self.assertNotEqual(new_game, game)
            restored = knowledge._domain(new_game, self.repo.values[new_game][1])
            self.assertEqual(restored.manual.search()[0].values["cost"], 0)
            self.assertEqual(self.repo.files[path], original)
            self.call("game", game)
            self.call("section", "3")
        self.assertEqual(self.repo.values[game], before)
        self.assertEqual(self.repo.writes[:len(writes)], writes)

    def test_knowledge_export_never_replaces_existing_file(self):
        game = self.create_game("Source")
        self.create_record("Card", value="0")
        self.call("section", "3")
        path = "/synthetic/knowledge.spknowledge"
        self.repo.files[path] = b"existing synthetic file"
        before = copy.deepcopy(self.repo.values[game])
        writes = list(self.repo.writes)
        review = self.call("review-export", path)
        self.assertTrue(review["can_confirm"])
        self.call("confirm", review["review_id"])
        self.assertEqual(self.repo.files[path], b"existing synthetic file")
        self.assertEqual(self.repo.values[game], before)
        self.assertEqual(self.repo.writes, writes)

    def test_knowledge_transfer_rejects_other_types_without_reading(self):
        game = self.create_game("Source")
        self.call("section", "3")
        writes = list(self.repo.writes)
        from unittest.mock import patch
        with patch.object(self.repo, "read_import", side_effect=AssertionError("unexpected read")) as read:
            for language in LANGUAGES:
                self.language = language
                for path in ("/synthetic/data.spvideo", "/synthetic/data.jsonl",
                             "/synthetic/data.json.exe", "/synthetic/data.json:stream"):
                    for action in ("review-export", "preview-import", "preview-restore-file"):
                        result = self.call(action, path)
                        self.assertFalse(result["can_confirm"])
                    self.call("restore-game")
                    result = self.call("save", edits={"game-name": "Copy", "restore-path": path})
                    self.assertFalse(result["can_confirm"])
                    self.call("discard")
                    self.call("game", game)
                    self.call("section", "3")
            read.assert_not_called()
        self.repo.files["/synthetic/wrong.spknowledge"] = b'{"format":"shadowplayer-video/1"}'
        self.call("restore-game")
        result = self.call("save", edits={"game-name": "Copy", "restore-path": "/synthetic/wrong.spknowledge"})
        self.assertFalse(result["can_confirm"])
        self.assertEqual(self.repo.writes, writes)
        self.assertEqual(len(self.repo.names), 1)

    def test_catalogue_display_keys_preserve_user_text_and_zero(self):
        self.create_game("Source")
        self.call("section", "2")
        row = self.create_record("Name", cost="0", value="0", effect="Cost · Name", trigger="Yes")[0]
        snapshot = self.call("select", row["id"])
        reads, writes = list(self.repo.reads), list(self.repo.writes)
        for language in LANGUAGES:
            self.service._language = language
            display = self.service._display_schema(snapshot)
            projected = display["rows"][row["id"]]
            self.assertEqual(projected, {"origin": "manual", "detail_key": "record", "value": "0"})
            self.assertEqual(display["texts"]["value"], list(knowledge._TEXT["value"]))
            visible = self.service._rows()[0]
            self.assertEqual((visible["title"], visible["effect"], visible["trigger"]),
                             ("Name", "Cost · Name", "Yes"))
            self.assertIn(knowledge._t(language, "cost") + ": 0", visible["detail"])
            self.assertIn(knowledge._t(language, "value") + ": 0", visible["detail"])
            self.assertIn(knowledge._t(language, "effect") + ": Cost · Name", visible["detail"])
        self.assertEqual(self.repo.reads, reads)
        self.assertEqual(self.repo.writes, writes)
        self.call("fields")
        self.call("new-field")
        self.confirm(self.call("save", edits={"field-key": "custom", "field-label": "Name",
                                               "field-kind": "integer", "required": "false"}))
        snapshot = self.call("fields")
        display = self.service._display_schema(snapshot)
        self.assertEqual(display["rows"]["custom"]["detail_key"], "integer")
        self.assertEqual(next(r["title"] for r in snapshot["rows"] if r["id"] == "custom"), "Name")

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

    def test_active_profile_status_is_localized_and_changes_only_on_confirm(self):
        self.create_game("Game")
        self.call("section", "1")
        self.call("new-profile")
        self.confirm(self.call("save", edits={"profile-name": "First"}))
        self.call("profiles")
        first = self.call("refresh")["rows"][0]["id"]
        self.call("copy-profile", first)
        self.confirm(self.call("save", edits={"profile-name": "Second"}))
        self.call("profiles")
        profiles = {row["title"]: row["id"] for row in self.call("refresh")["rows"]}
        self.assertEqual(profiles["First"], first)
        second = profiles["Second"]
        self.assertNotEqual(first, second)
        labels = ("Active profile", "Active profile", "使用中", "已啟用", "使用中")

        def check_status(active):
            for language, label in zip(LANGUAGES, labels):
                with self.subTest(language=language, active=active):
                    self.language = language
                    rows = self.call("refresh")["rows"]
                    self.assertEqual({row["id"]: row["detail"] for row in rows},
                                     {first: label if active == first else "",
                                      second: label if active == second else ""})

        check_status(first)
        writes = list(self.repo.writes)
        review = self.call("use-profile", second)
        self.assertTrue(review["can_confirm"])
        check_status(first)
        self.call("cancel-review")
        check_status(first)
        self.assertEqual(self.repo.writes, writes)
        self.confirm(self.call("use-profile", second))
        self.call("profiles")
        check_status(second)
        self.assertEqual(len(self.repo.writes), len(writes) + 1)
        self.language = "en-US"
        history = self.call("section", "4")["steps"]
        self.assertEqual(history[0]["title"], "Select active profile")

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
        writes = list(self.repo.writes)
        target = result["rows"][0]["conflict_id"]
        located = self.call("locate", target, query="not found", filter_index=1)
        self.assertEqual((located["selected_id"], located["query"], located["filter"]),
                         (target, "", 0))
        self.assertTrue(located["editing"])
        self.assertEqual(self.repo.writes, writes)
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


    def test_changes_are_readonly_bounded_and_game_scoped(self):
        self.repo = ChangeRepository()
        game = self.create_game("Game A")
        other = self.create_game("Game B")
        self.repo.changes[game] = [
            {"seq": n, "domain": "knowledge" if n % 2 else "video",
             "revision": n, "action": "save" if n % 2 else "review"}
            for n in range(43, 0, -1)]
        self.repo.changes[other] = [
            {"seq": 100, "domain": "video", "revision": 1, "action": "add-clip"}]
        self.call("game", game)
        writes = list(self.repo.writes)
        first = self.call("section", "5")
        self.assertEqual((first["section"], first["view"], first["page"]), (5, 0, 0))
        self.assertEqual(first["game_id"], game)
        self.assertEqual([int(s["id"]) for s in first["steps"]], list(range(43, 23, -1)))
        self.assertEqual(first["steps"][0]["title"], "#43 · Knowledge")
        self.assertEqual(first["steps"][1]["detail"], "Reviewed video · Revision 42")
        self.assertTrue(first["more"])
        for key in ("rows", "fields", "review_lines"):
            self.assertEqual(first[key], [])
        for key in ("selected_id", "selected_step", "transfer_path", "review_id"):
            self.assertEqual(first[key], "")
        for key in ("editing", "dirty", "can_save", "can_delete", "reviewing", "can_confirm"):
            self.assertFalse(first[key])
        second = self.call("page", "1")
        third = self.call("page", "2")
        self.assertEqual([int(s["id"]) for s in second["steps"]], list(range(23, 3, -1)))
        self.assertEqual([int(s["id"]) for s in third["steps"]], [3, 2, 1])
        self.assertFalse(third["more"])
        self.assertEqual(self.call("page", "1")["steps"], second["steps"])
        self.assertEqual(self.call("section", "5")["steps"], first["steps"])
        self.assertEqual(self.repo.writes, writes)
        self.assertIn((game, 24, 20), self.repo.change_reads)
        self.assertIn((game, 4, 20), self.repo.change_reads)
        self.assertTrue(all(call[0] == game for call in self.repo.change_reads))
        self.assertEqual(self.call("game", other)["section"], 0)
        self.assertEqual([s["id"] for s in self.call("section", "5")["steps"]], ["100"])
        self.assertEqual(self.repo.writes, writes)

    def test_changes_reject_mutations_dirty_drafts_and_stale_cursors(self):
        self.repo = ChangeRepository()
        game = self.create_game("Game")
        self.repo.changes[game] = [
            {"seq": n, "domain": "knowledge", "revision": n, "action": "save"}
            for n in range(22, 0, -1)]
        self.call("new")
        dirty = self.call("edit", edits={"name": "Unfinished"})
        self.assertTrue(dirty["dirty"])
        self.assertEqual(self.call("section", "5")["section"], 0)
        self.assertTrue(self.call("refresh")["dirty"])
        self.call("discard")
        first = self.call("section", "5")
        writes = list(self.repo.writes)
        for action, value in (("select-step", "1"), ("review-restore", "1"),
                              ("save", ""), ("new", ""), ("select", "1"),
                              ("confirm", "1")):
            with self.subTest(action=action):
                result = self.call(action, value)
                self.assertFalse(result["reviewing"])
                self.assertFalse(result["can_save"])
                self.assertEqual(result["selected_step"], "")
                self.assertEqual(self.repo.writes, writes)
        self.repo.changes[game].insert(0, {"seq": 23, "domain": "video",
                                           "revision": 1, "action": "changed"})
        stale = self.call("page", "1")
        self.assertEqual(stale["page"], 0)
        self.assertEqual(stale["steps"][0]["id"], "23")
        self.assertEqual(stale["notice"], knowledge._t(self.language, "stale"))
        self.assertNotEqual(stale["steps"], first["steps"])
        self.assertEqual(self.call("page", "2")["steps"], [])
        self.assertEqual(self.call("section", "5")["steps"][0]["id"], "23")
        self.repo.change_error = True
        failed = self.call("page", "1")
        self.assertEqual((failed["game_id"], failed["steps"], failed["games"]), ("", [], []))
        self.assertNotIn("private", failed["notice"])
        self.assertEqual(self.repo.writes, writes)
        self.repo.change_error = False
        self.assertEqual(self.call("section", "5")["steps"][0]["id"], "23")

    def test_changes_validate_projection_and_localize_without_private_values(self):
        self.repo = ChangeRepository()
        game = self.create_game("Game")
        self.repo.changes[game] = [
            {"seq": 2, "domain": "video", "revision": 3, "action": "add-clips"},
            {"seq": 1, "domain": "knowledge", "revision": 1, "action": "create-game"}]
        for language in LANGUAGES:
            self.language = language
            result = self.call("section", "5")
            self.assertEqual([row["id"] for row in result["steps"]], ["2", "1"])
            self.assertIn(knowledge._CHANGE_LABELS["add-clips"][LANGUAGES.index(language)],
                          result["steps"][0]["detail"])
            self.assertIn(knowledge._t(language, "change-revision"), result["steps"][0]["detail"])
        valid = {"seq": 2, "domain": "video", "revision": 1, "action": "review"}
        for invalid in (dict(valid, seq=True), dict(valid, revision=0),
                        dict(valid, action="private path"), dict(valid, action="save"),
                        dict(valid, domain="knowledge"), dict(valid, extra="private")):
            with self.subTest(invalid=invalid):
                self.repo.change_override = {"items": [invalid], "has_more": False}
                result = self.call("section", "5")
                self.assertEqual(result["steps"], [])
                self.assertNotIn("private", result["notice"])
        self.repo.change_override = {"items": [valid, valid], "has_more": False}
        self.assertEqual(self.call("section", "5")["steps"], [])

    def test_changes_read_real_v2_and_v3_without_migrating_on_read(self):
        import tempfile
        from shadowplayer_worker.workspace import learning_store_v2 as store
        from shadowplayer_worker.workspace.studio_repository import StudioRepository

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo = StudioRepository(root, registered_roots=(root,))
            game = repo.create_game("Synthetic")
            db = store._connection()
            try:
                store._install(db, game)
                legacy = store.LearningStore(db, game)
                legacy.add("session", {"role": "studio-game", "name": "Synthetic"})
                encoded = store._encode({"synthetic": 1})
                db.execute("INSERT INTO user_documents VALUES (?,?,?,?)",
                           ("video", 1, "Video review", encoded))
                db.execute("INSERT INTO changes(entity,entity_id,revision,before_value,after_value) "
                           "VALUES ('document',2,1,NULL,?)",
                           (store._document_encoded("video", 1, "Video review", encoded),))
                raw = legacy.to_bytes()
            finally:
                db.close()
            # The namespace path is available only while its guard is held.
            with repo._guard():
                path = repo._path(game)
                path.write_bytes(raw)
            self.assertEqual(raw[60:64], b"\x00\x00\x00\x02")
            self.repo = repo
            self.call("game", game)
            result = self.call("section", "5")
            self.assertEqual(result["steps"][0]["detail"], "Reviewed video · Revision 1")
            self.assertEqual(repo.document_steps(game, limit=1), {
                "items": [{"seq": 2, "domain": "video", "revision": 1, "action": "review"}],
                "has_more": False})
            self.assertEqual(path.read_bytes(), raw)
            repo.write(game, "video", 1, {"synthetic": 2}, "video:add-clip")
            upgraded = path.read_bytes()
            self.assertEqual(upgraded[60:64], b"\x00\x00\x00\x03")
            result = self.call("refresh")
            self.assertEqual([row["detail"] for row in result["steps"]],
                             ["Added clip · Revision 2", "Reviewed video · Revision 1"])
            self.assertEqual([row["id"] for row in result["steps"]], ["3", "2"])
            self.assertEqual(repo.document_steps(game, before_seq=3, limit=1), {
                "items": [{"seq": 2, "domain": "video", "revision": 1, "action": "review"}],
                "has_more": False})
            self.assertEqual(path.read_bytes(), upgraded)


    def test_record_pages_locate_hidden_target_and_preserve_drafts(self):
        game = self.create_game("Paged")
        revision, value = self.repo.values[game]
        domain = knowledge._domain(game, value)
        for i in range(knowledge.MAX_ROWS + 3):
            ident = f"item{i:03}"
            domain.manual.create_record(ident, {"name": f"Item {i:03}"}, confirmed=True)
            domain.steps.append({"number": len(domain.steps) + 1, "action": "save",
                                 "section": 0, "subject": ident})
        self.repo.values[game] = (len(domain.steps), domain.data())
        self.call("refresh")
        first = self.call("page", "0")
        self.assertEqual(len(first["rows"]), knowledge.MAX_ROWS)
        self.assertTrue(first["more"])
        last = self.call("page", "1")
        self.assertEqual([r["id"] for r in last["rows"]],
                         [f"item{i:03}" for i in range(knowledge.MAX_ROWS, knowledge.MAX_ROWS + 3)])
        self.assertFalse(last["more"])
        before = copy.deepcopy(self.repo.values)
        target = f"item{knowledge.MAX_ROWS + 1:03}"
        found = self.call("locate", target, query="not found", filter_index=1)
        self.assertEqual((found["page"], found["query"], found["filter"]), (1, "", 0))
        self.assertEqual(found["selected_id"], target)
        self.assertTrue(found["editing"])
        self.call("edit", edits={"name": "Unsaved"})
        blocked = self.call("locate", "item000")
        self.assertTrue(blocked["dirty"])
        self.assertEqual(blocked["selected_id"], target)
        self.call("discard")
        rejected = self.call("locate", "missing", query="not found", filter_index=1)
        self.assertEqual((rejected["query"], rejected["filter"]), ("not found", 1))
        self.assertEqual(self.repo.values, before)
        other = self.create_game("Other")
        self.assertNotEqual(other, game)
        self.assertEqual(self.call("refresh")["rows"], [])
        self.call("game", game)
        history = self.call("section", "4")
        self.assertTrue(history["steps"])
        self.assertEqual(history["rows"], [])
        changes = self.call("section", "5")
        self.assertEqual(changes["rows"], [])

    def test_hidden_snapshot_never_exposes_rows(self):
        self.create_game("Private")
        self.create_record("Private record")
        self.call("select", self.call("refresh")["rows"][0]["id"])
        hidden = self.service._snapshot({}, hide=True)
        for key in ("rows", "fields", "steps", "review_lines"):
            self.assertEqual(hidden[key], [])
        self.assertEqual((hidden["game_id"], hidden["selected_id"]), ("", ""))
        self.assertFalse(hidden["editing"])
        self.assertFalse(hidden["can_save"])

    def backup_fixture(self):
        source_id = "a" * 32
        domain = knowledge._empty(source_id)
        domain.add_step("create-game", 0, source_id)
        field = knowledge.FieldSpec("custom", "text", False, "Custom")
        domain.manual.set_fields([field], confirmed=True)
        values = {"name": source_id, "custom": source_id, "cost": 2}
        domain.manual.create_record(source_id, values, confirmed=True)
        domain.manual.edit_record(source_id, dict(values, cost=3), expected_version=1, confirmed=True)
        domain.catalogue.create_record("card.with.dot", {"name": "Card", "value": 4}, confirmed=True)
        bindings, _ = knowledge._game_bindings(domain).create_profile(source_id)
        binding = knowledge.Binding("b" * 32, source_id,
                                    (knowledge.Stroke((knowledge.Control("keyboard", "A"),), 100),))
        bindings = bindings.edit_profile(bindings.active_profile_id, bindings=(binding,))
        knowledge._set_bindings(domain, bindings)
        domain.add_step("save", 0, source_id)
        return source_id, knowledge._json(domain.data()).encode("utf-8")

    def test_restore_game_copy_preserves_schema_owned_and_user_values(self):
        source_id, raw = self.backup_fixture()
        self.repo.files["/synthetic/backup.json"] = raw
        self.call("restore-game")
        review = self.call("save", edits={"game-name": "Independent", "restore-path": "/synthetic/backup.json"})
        self.assertTrue(review["can_confirm"])
        self.assertTrue(any(source_id in line for line in review["review_lines"]))
        self.assertEqual(self.repo.writes, [])
        result = self.confirm(review)
        new_id = result["game_id"]
        self.assertNotEqual(new_id, source_id)
        revision, data = self.repo.values[new_id]
        self.assertEqual(revision, 1)
        self.assertEqual(data["steps"], [{"number": 1, "action": "restore", "section": 0, "subject": ""}])
        restored = knowledge._domain(new_id, data)
        record = restored.manual.get(source_id)
        self.assertEqual((record.id, record.version, record.values["name"], record.values["custom"]),
                         (source_id, 2, source_id, source_id))
        self.assertEqual(restored.catalogue.get("card.with.dot").values["value"], 4)
        profile = knowledge._game_bindings(restored).profiles[0]
        self.assertEqual(profile.name, source_id)
        self.assertEqual((profile.bindings[0].id, profile.bindings[0].action), ("b" * 32, source_id))
        self.assertEqual(profile.bindings[0].strokes[0].duration_ms, 100)
        self.assertEqual(profile.bindings[0].strokes[0].controls[0].code, "A")
        self.assertEqual(len(restored.manual.steps), 4)
        self.assertEqual(self.repo.files["/synthetic/backup.json"], raw)
        self.call("confirm", review["review_id"])
        self.assertEqual(len(self.repo.writes), 1)

    def test_restore_game_cancel_stale_duplicate_and_root_change(self):
        _, raw = self.backup_fixture()
        path = "/synthetic/backup.json"
        self.repo.files[path] = raw
        self.call("restore-game")
        review = self.call("save", edits={"game-name": "Copy", "restore-path": path})
        self.assertTrue(review["can_confirm"])
        self.call("cancel-review")
        self.call("confirm", review["review_id"])
        self.assertFalse(self.repo.names)
        review = self.call("save")
        self.repo.files[path] = raw + b" "
        self.call("confirm", review["review_id"])
        self.assertFalse(self.repo.names)
        self.repo.files[path] = raw
        review = self.call("save")
        self.repo.create_game("COPY")
        self.call("confirm", review["review_id"])
        self.assertEqual(len(self.repo.names), 1)
        self.assertFalse(self.repo.writes)
        self.call("edit", edits={"game-name": "Other"})
        review = self.call("save")
        self.call("refresh", repo=FakeRepository())
        self.call("confirm", review["review_id"])
        self.assertFalse(self.repo.writes)
        self.assertEqual(self.repo.files[path], raw)
        with self.assertRaises(KnowledgeServiceError):
            self.call("refresh", filter_index=2)
        self.assertFalse(self.call("filter", "2")["reviewing"])

    def test_restore_game_real_repository_empty_root_and_bad_source(self):
        from tempfile import TemporaryDirectory
        from shadowplayer_worker.workspace.studio_repository import StudioRepository

        source_id, raw = self.backup_fixture()
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            repo = StudioRepository(root, registered_roots=(root,))
            path = str(root / "backup.json")
            repo.write_export(path, raw)
            service = NativeKnowledge()
            self.assertEqual(repo.games(), [])
            self.call("restore-game", repo=repo, service=service)
            review = self.call("save", edits={"game-name": "Restored", "restore-path": path},
                               repo=repo, service=service)
            self.assertTrue(review["can_confirm"])
            result = self.call("confirm", review["review_id"], repo=repo, service=service)
            self.assertNotEqual(result["game_id"], source_id)
            revision, data = repo.read(result["game_id"], "knowledge")
            self.assertEqual((revision, len(data["steps"])), (1, 1))
            self.assertEqual(repo.read_import(path), raw)
            self.assertEqual(len(repo.games()), 1)
            self.call("restore-game", repo=repo, service=service)
            bad = self.call("save", edits={"game-name": "Invalid", "restore-path": str(root / "missing.json")},
                            repo=repo, service=service)
            self.assertFalse(bad["reviewing"])
            self.assertEqual(len(repo.games()), 1)
            self.assertEqual(repo.read_import(path), raw)

    def test_restore_game_is_independent_of_previous_selection_and_rejects_mixed_data(self):
        old = self.create_game("Existing")
        self.create_record("Unchanged")
        old_data = copy.deepcopy(self.repo.values[old])
        source_id, raw = self.backup_fixture()
        path = "/synthetic/backup.json"
        self.repo.files[path] = raw
        self.call("restore-game")
        self.repo.reads.clear()
        review = self.call("save", edits={"game-name": "Separate", "restore-path": path})
        self.assertTrue(review["can_confirm"])
        self.assertEqual(self.repo.reads, [])
        result = self.confirm(review)
        self.assertNotIn(old, self.repo.reads)
        self.assertNotEqual(result["game_id"], old)
        self.assertNotEqual(result["game_id"], source_id)
        self.assertEqual(self.repo.values[old], old_data)
        self.call("restore-game")
        mixed = json.loads(raw)
        mixed["training"] = []
        self.repo.files[path] = json.dumps(mixed).encode()
        writes = list(self.repo.writes)
        rejected = self.call("save", edits={"game-name": "Invalid", "restore-path": path})
        self.assertFalse(rejected["reviewing"])
        self.assertEqual(self.repo.writes, writes)
        mixed = json.loads(raw)
        mixed["manual"]["game_id"] = "c" * 32
        self.repo.files[path] = json.dumps(mixed).encode()
        self.assertFalse(self.call("save")["reviewing"])
        self.assertEqual(self.repo.writes, writes)

    def test_restore_game_uncertain_write_is_not_retried(self):
        _, raw = self.backup_fixture()
        path = "/synthetic/backup.json"
        self.repo.files[path] = raw
        self.call("restore-game")
        review = self.call("save", edits={"game-name": "Copy", "restore-path": path})
        self.assertTrue(review["can_confirm"])
        self.repo.fail_after_write = True
        result = self.call("confirm", review["review_id"])
        self.assertFalse(result["can_confirm"])
        self.assertTrue(self.service._uncertain)
        self.call("confirm", review["review_id"])
        self.assertEqual(len(self.repo.writes), 1)
        self.assertEqual(self.repo.files[path], raw)

    def test_changes_language_refresh_preserves_verified_page_and_localizes(self):
        self.repo = ChangeRepository()
        game = self.create_game("Game")
        self.repo.changes[game] = [
            {"seq": n, "domain": "knowledge", "revision": n, "action": "save"}
            for n in range(43, 0, -1)]
        self.call("section", "5")
        self.call("page", "1")
        old = self.call("page", "2")
        writes = list(self.repo.writes)
        for language in LANGUAGES:
            self.language = language
            current = self.call("refresh")
            self.assertEqual((current["game_id"], current["page"], current["more"]),
                             (game, 2, False))
            self.assertEqual([s["id"] for s in current["steps"]], [s["id"] for s in old["steps"]])
            self.assertIn(knowledge._CHANGE_LABELS["save"][LANGUAGES.index(language)],
                          current["steps"][0]["detail"])
            self.assertFalse(current["dirty"] or current["reviewing"] or current["can_save"])
            self.assertEqual(self.repo.writes, writes)
        self.assertEqual(self.call("page", "1")["page"], 1)
        self.assertEqual(self.call("section", "5")["page"], 0)
        self.assertEqual(self.repo.writes, writes)

    def test_changes_refresh_restarts_on_changed_head_page_or_cursor(self):
        self.repo = ChangeRepository()
        game = self.create_game("Game")
        self.repo.changes[game] = [
            {"seq": n, "domain": "knowledge", "revision": n, "action": "save"}
            for n in range(42, 0, -1)]
        self.call("section", "5")
        self.call("page", "1")
        writes = list(self.repo.writes)
        self.repo.changes[game][0]["revision"] += 1
        self.language = "zh-HK"
        changed = self.call("refresh")
        self.assertEqual(changed["page"], 0)
        self.assertEqual(changed["notice"], knowledge._t(self.language, "stale"))
        self.call("page", "1")
        self.repo.changes[game][20]["action"] = "delete"
        self.language = "zh-TW"
        changed = self.call("refresh")
        self.assertEqual(changed["page"], 0)
        self.assertEqual(changed["notice"], knowledge._t(self.language, "stale"))
        self.call("page", "1")
        self.service._change_cursors[-1] = True
        self.language = "zh-CN"
        changed = self.call("refresh")
        self.assertEqual(changed["page"], 0)
        self.assertEqual(changed["notice"], knowledge._t(self.language, "stale"))
        self.assertEqual(self.repo.writes, writes)

    def test_changes_refresh_revocation_and_read_failure_hide_old_rows(self):
        self.repo = ChangeRepository()
        game = self.create_game("Game")
        self.repo.changes[game] = [
            {"seq": n, "domain": "video", "revision": n, "action": "review"}
            for n in range(22, 0, -1)]
        self.call("section", "5")
        self.call("page", "1")
        writes = list(self.repo.writes)
        self.repo.change_error = True
        self.language = "zh-HK"
        failed = self.call("refresh")
        self.assertEqual((failed["game_id"], failed["steps"], failed["games"]), ("", [], []))
        self.assertFalse(self.service._change_cursors)
        self.repo.change_error = False
        self.call("section", "5")
        del self.repo.names[game]
        self.language = "zh-TW"
        revoked = self.call("refresh")
        self.assertEqual((revoked["game_id"], revoked["steps"]), ("", []))
        self.assertFalse(self.service._change_cursors)
        self.assertEqual(self.repo.writes, writes)



    def test_empty_changes_refresh_is_current_but_nonzero_empty_is_stale(self):
        self.repo = ChangeRepository()
        game = self.create_game("Game")
        first = self.call("section", "5")
        writes = list(self.repo.writes)
        self.assertEqual((first["page"], first["steps"], first["more"]), (0, [], False))
        for language in LANGUAGES:
            self.language = language
            current = self.call("refresh")
            self.assertEqual((current["game_id"], current["page"], current["steps"], current["more"]),
                             (game, 0, [], False))
            self.assertEqual(current["notice"], knowledge._t(language, "ready"))
        self.repo.changes[game] = [
            {"seq": n, "domain": "knowledge", "revision": n, "action": "save"}
            for n in range(22, 0, -1)]
        current = self.call("refresh")
        self.assertEqual(current["notice"], knowledge._t(self.language, "stale"))
        self.assertEqual(self.call("page", "1")["page"], 1)
        del self.repo.changes[game][20:]
        current = self.call("refresh")
        self.assertEqual(current["page"], 0)
        self.assertEqual(current["notice"], knowledge._t(self.language, "stale"))
        self.assertEqual(len(current["steps"]), 20)
        self.assertEqual(self.repo.writes, writes)



    def test_binding_names_reject_domain_control_characters(self):
        self.create_game("Game")
        self.call("section", "1")
        self.call("new-profile")
        writes = list(self.repo.writes)
        for char in ("\t", "\n", "\r", chr(1), chr(31), chr(127)):
            with self.subTest(field="profile", code=ord(char)):
                view = self.call("edit", edits={"profile-name": "A" + char + "B"})
                self.assertFalse(view["can_save"])
                self.assertFalse(self.call("save")["reviewing"])
                self.assertEqual(self.repo.writes, writes)
        self.confirm(self.call("save", edits={"profile-name": "配置"}))
        self.call("new")
        strokes = json.dumps([{"duration_ms": 10, "controls": [
            {"source": "keyboard", "code": "A", "slot": None}]}])
        for char in ("\t", "\n", "\r", chr(1), chr(31), chr(127)):
            with self.subTest(field="action", code=ord(char)):
                view = self.call("edit", edits={"binding-action": "A" + char + "B", "strokes": strokes})
                self.assertFalse(view["can_save"])
                self.assertFalse(self.call("save")["reviewing"])
                self.assertEqual(len(self.repo.writes), len(writes) + 1)
        self.confirm(self.call("save", edits={"binding-action": "跳躍", "strokes": strokes}))

    def test_binding_snapshot_reports_all_selected_conflicts_after_step_nine(self):
        self.create_game("Game")
        empty = self.call("section", "1")
        self.assertEqual((empty["binding_profile_name"], empty["binding_conflicts"]), ("", []))
        blocked = self.call("new")
        self.assertFalse(blocked["editing"])
        self.assertEqual(blocked["notice"], knowledge._t(self.language, "choose-profile"))
        self.confirm(self._create_binding_profile_review())

        def strokes(last):
            prefix = [{"duration_ms": 10, "controls": [{"source": "keyboard", "code": "A", "slot": None}]}] * 9
            controls = [{"source": "keyboard", "code": key, "slot": None} for key in last]
            return json.dumps(prefix + [{"duration_ms": 10, "controls": controls}])

        for name, last in (("Left", "AB"), ("Center", "A"), ("Right", "AC")):
            self.call("new")
            self.confirm(self.call("save", edits={"binding-action": name, "strokes": strokes(last)}))
        rows = self.call("refresh")["rows"]
        ids = {r["title"]: r["id"] for r in rows}
        writes = list(self.repo.writes)
        selected = self.call("select", ids["Center"])
        self.assertEqual(selected["binding_profile_name"], "Default")
        self.assertEqual({(r["id"], r["title"], r["step"]) for r in selected["binding_conflicts"]},
                         {(ids["Left"], "Left", 10), (ids["Right"], "Right", 10)})
        self.assertTrue(all(r["conflict_id"] for r in selected["rows"]))
        located = self.call("locate", ids["Left"], query="hidden", filter_index=1)
        self.assertEqual(located["selected_id"], ids["Left"])
        self.assertEqual([(r["id"], r["step"]) for r in located["binding_conflicts"]],
                         [(ids["Center"], 10)])
        self.call("new")
        draft = self.call("edit", edits={"binding-action": "Draft", "strokes": strokes("B")})
        self.assertEqual(draft["binding_conflicts"], [])
        self.assertTrue(draft["dirty"])
        hidden = self.service._snapshot({}, hide=True)
        self.assertEqual((hidden["binding_profile_name"], hidden["binding_conflicts"]), ("", []))
        self.assertTrue(self.call("refresh")["dirty"])
        self.assertEqual(self.repo.writes, writes)
        self.call("discard")
        profiles = self.call("profiles")
        self.assertEqual((profiles["binding_profile_name"], profiles["binding_conflicts"]), ("", []))

    def test_binding_conflict_locate_crosses_pages_without_reusing_selection(self):
        self.create_game("Game")
        self.call("section", "1")
        self.confirm(self._create_binding_profile_review())
        candidate = self.service._domain.clone()
        game = knowledge._game_bindings(candidate)
        profile = game.profile(game.active_profile_id)
        stroke = knowledge.Stroke((knowledge.Control("keyboard", "A"),), 10)
        bindings = tuple(knowledge.Binding(f"{i + 1:032x}", f"Action {i}", (stroke,)) for i in range(102))
        knowledge._set_bindings(candidate, game.edit_profile(profile.id, bindings=bindings))
        self.service._queue_domain("edit-profile", candidate, profile.id)
        self.confirm(self.call("refresh"))
        writes = list(self.repo.writes)
        self.assertTrue(self.call("refresh")["more"])
        located = self.call("locate", bindings[-1].id, query="hidden", filter_index=1)
        self.assertEqual((located["page"], located["selected_id"], located["query"], located["filter"]),
                         (1, bindings[-1].id, "", 0))
        self.assertEqual(len(located["binding_conflicts"]), 101)
        self.assertEqual({r["id"] for r in located["binding_conflicts"]}, {b.id for b in bindings[:-1]})
        self.assertTrue(all(r["step"] == 1 for r in located["binding_conflicts"]))
        self.assertEqual(self.repo.writes, writes)


    # OpenAI-Codex_RequiredFieldAH
    def test_field_definition_conflicts_are_actionable(self):
        game = self.create_game("Game")
        rows = self.create_record("One")
        record_id = rows[0]["id"]
        self.call("new-field")
        self.confirm(self.call("save", edits={"field-key": "note", "field-label": "Note",
                                               "field-kind": "text", "required": "false"}))
        self.call("section", "0")
        self.call("select", record_id)
        self.confirm(self.call("save", edits={"note": "not a number"}))
        self.call("new-field")
        empty = self.call("refresh")
        self.assertFalse(empty["can_save"])
        writes = list(self.repo.writes)
        original = copy.deepcopy(self.repo.values[game])
        for language in LANGUAGES:
            self.language = language
            for key, code in (("name", "field-key-reserved"), ("note", "field-key-duplicate"),
                              ("bad.field", "field-key-invalid")):
                draft = self.call("edit", edits={"field-key": key, "field-label": "New",
                                                 "field-kind": "text", "required": "false"})
                self.assertFalse(draft["can_save"])
                self.assertIn(knowledge._t(language, code), draft["notice"])
                rejected = self.call("save")
                self.assertFalse(rejected["reviewing"])
                self.assertIn(knowledge._t(language, code), rejected["notice"])
                self.assertEqual(rejected["fields"], draft["fields"])
                self.assertEqual(self.repo.writes, writes)
                self.assertEqual(self.repo.values[game], original)
        self.call("discard")
        if self.call("refresh")["view"] != 1:
            self.call("fields")
        self.call("select", "note")
        for language in LANGUAGES:
            self.language = language
            draft = self.call("edit", edits={"field-kind": "integer"})
            self.assertFalse(draft["can_save"])
            self.assertIn(knowledge._t(language, "field-type-conflict"), draft["notice"])
            self.assertIn("(1)", draft["notice"])
            rejected = self.call("save")
            self.assertFalse(rejected["reviewing"])
            self.assertEqual(rejected["fields"], draft["fields"])
            self.assertEqual(self.repo.writes, writes)
            self.assertEqual(self.repo.values[game], original)
        draft = self.call("edit", edits={"field-kind": "text", "field-label": "Updated"})
        self.assertTrue(draft["can_save"])
        review = self.call("save")
        self.assertTrue(review["can_confirm"])
        self.call("cancel-review")
        self.assertEqual(self.repo.writes, writes)
        self.assertEqual(self.repo.values[game], original)
        self.confirm(self.call("save"))
        self.assertEqual(len(self.repo.writes), len(writes) + 1)
        self.assertEqual(self.repo.values[game][1]["manual"]["records"][0]["values"]["note"], "not a number")


    def test_required_field_guidance_preserves_draft_and_history(self):
        game = self.create_game("Game")
        self.create_record("One")
        self.create_record("Two")
        self.call("new-field")
        edits = {"field-key": "rating", "field-label": "Rating",
                 "field-kind": "integer", "required": "true"}
        writes = list(self.repo.writes)
        original = copy.deepcopy(self.repo.values[game])
        for language in LANGUAGES:
            self.language = language
            draft = self.call("edit", edits=edits)
            self.assertFalse(draft["can_save"])
            self.assertTrue(draft["dirty"])
            self.assertIn(knowledge._t(language, "field-required-existing"), draft["notice"])
            self.assertIn("(2)", draft["notice"])
            rejected = self.call("save")
            self.assertFalse(rejected["reviewing"])
            self.assertEqual(rejected["fields"], draft["fields"])
            self.assertEqual(self.repo.writes, writes)
            self.assertEqual(self.repo.values[game], original)
        self.call("discard")
        self.assertEqual(self.repo.values[game], original)

        self.call("new-field")
        invalid = self.call("save", edits={"field-key": "rating", "field-label": "",
                                           "field-kind": "integer", "required": "true"})
        self.assertFalse(invalid["reviewing"])
        self.assertNotIn(knowledge._t(self.language, "field-required-existing"), invalid["notice"])
        review = self.call("save", edits={"field-label": "Rating", "required": "false"})
        self.assertTrue(review["can_confirm"])
        self.call("cancel-review")
        self.assertEqual(self.repo.writes, writes)
        self.assertEqual(self.repo.values[game], original)
        self.call("discard")

    def test_required_field_category_and_zero_false_values(self):
        from unittest.mock import patch

        game = self.create_game("Game")
        self.create_record("One")
        self.create_record("Two")
        ids = {r["title"]: r["id"] for r in self.call("refresh")["rows"]}
        self.call("section", "2")
        self.create_record("Card")
        self.call("new-field")
        self.confirm(self.call("save", edits={"field-key": "rating", "field-label": "Rating",
                                               "field-kind": "integer", "required": "false"}))
        self.call("section", "0")
        for key, kind in (("rating", "integer"), ("flag", "boolean")):
            self.call("new-field")
            self.confirm(self.call("save", edits={"field-key": key, "field-label": key,
                                                   "field-kind": kind, "required": "false"}))
        for name, rating, flag in (("One", "0", "false"), ("Two", "2", "true")):
            self.call("select", ids[name])
            self.confirm(self.call("save", edits={"rating": rating, "flag": flag}))
        for key in ("rating", "flag"):
            self.call("fields")
            self.call("select", key)
            draft = self.call("edit", edits={"required": "true"})
            self.assertTrue(draft["can_save"])
            self.confirm(self.call("save"))
        manual = self.repo.values[game][1]["manual"]
        by_name = {r["values"]["name"]: r["values"] for r in manual["records"]}
        self.assertEqual(by_name["One"]["rating"], 0)
        self.assertIs(by_name["One"]["flag"], False)

        # Missing values outside the visible page and search still block creation.
        self.create_record("Three", rating="3", flag="true")
        with patch.object(knowledge, "MAX_ROWS", 1):
            self.call("search", "One", query="One")
            self.call("new-field")
            draft = self.call("edit", edits={"field-key": "new_value", "field-label": "New",
                                              "field-kind": "text", "required": "true"}, query="One")
            self.assertFalse(draft["can_save"])
            self.assertIn("(3)", draft["notice"])
            writes = list(self.repo.writes)
            self.assertFalse(self.call("save")["reviewing"])
            self.assertEqual(self.repo.writes, writes)

    def test_required_field_empty_category_and_fill_then_require(self):
        self.create_game("Empty")
        self.call("new-field")
        self.confirm(self.call("save", edits={"field-key": "ready", "field-label": "Ready",
                                               "field-kind": "boolean", "required": "true"}))
        self.call("section", "2")
        self.create_record("Card")
        self.call("new-field")
        self.confirm(self.call("save", edits={"field-key": "note", "field-label": "Note",
                                               "field-kind": "text", "required": "false"}))
        self.call("fields")
        self.call("select", "note")
        blocked = self.call("edit", edits={"required": "true"})
        self.assertFalse(blocked["can_save"])
        self.call("discard")
        self.call("section", "2")
        row = self.call("refresh")["rows"][0]
        self.call("select", row["id"])
        self.confirm(self.call("save", edits={"note": "filled"}))
        self.call("fields")
        self.call("select", "note")
        self.confirm(self.call("save", edits={"required": "true"}))

    def test_field_delete_requires_clearing_stored_values(self):
        self.create_game("Game")
        self.call("new-field")
        self.confirm(self.call("save", edits={"field-key": "rarity", "field-label": "Rarity",
                                              "field-kind": "text", "required": "true"}))
        first = self.create_record("One", rarity="rare")[0]["id"]
        second = next(r["id"] for r in self.create_record("Two", rarity="common") if r["title"] == "Two")
        self.call("fields")
        self.call("select", "rarity")
        writes = list(self.repo.writes)
        blocked = self.call("review-delete-field", "rarity")
        self.assertFalse(blocked["can_confirm"])
        self.assertIn(knowledge._t(self.language, "field-in-use"), blocked["notice"])
        self.assertIn("(2)", blocked["notice"])
        self.assertEqual(self.repo.writes, writes)
        self.confirm(self.call("save", edits={"required": "false"}))
        for record in (first, second):
            self.call("select", record)
            self.confirm(self.call("save", edits={"rarity": ""}))
        self.call("fields")
        self.call("select", "rarity")
        self.confirm(self.call("review-delete-field", "rarity"))
        self.assertNotIn("rarity", {r["id"] for r in self.call("fields")["rows"]})

    def test_catalogue_preview_versions_and_bounded_error_categories(self):
        game = self.create_game("Game")
        self.call("section", "3")
        path = "/synthetic/catalogue.json"
        batch = {"format": "shadowplayer-catalogue/1", "game_id": game,
                 "rows": [{"id": "one", "values": {"name": "First"}},
                          {"id": "two", "values": {"name": "Second"}}]}
        self.repo.files[path] = json.dumps(batch).encode("utf-8")
        self.confirm(self.call("preview-import", path))
        batch["rows"][0]["values"]["name"] = "Changed"
        batch["rows"].extend([{"id": "three", "values": {"name": "Third"}},
                              {"id": "private invalid id", "values": {"name": "secret"}},
                              {"id": "four", "values": {"unknown": "secret"}}])
        self.repo.files[path] = json.dumps(batch).encode("utf-8")
        writes = list(self.repo.writes)
        preview = self.call("preview-import", path)
        self.assertFalse(preview["can_confirm"])
        lines = preview["review_lines"]
        current = knowledge._t(self.language, "current-version")
        planned = knowledge._t(self.language, "planned-version")
        self.assertIn(f"{current}: 1 · {planned}: 2", lines[1])
        self.assertIn(f"{current}: 1 · {planned}: 1", lines[2])
        self.assertIn(f"{current}: — · {planned}: 1", lines[3])
        self.assertIn(knowledge._t(self.language, "import-id"), lines[4])
        self.assertIn(knowledge._t(self.language, "import-field"), lines[5])
        self.assertNotIn("private", "\n".join(lines))
        self.assertNotIn("secret", "\n".join(lines))
        for language in knowledge.LANGUAGES:
            self.language = language
            translated = self.call("refresh")
            self.assertEqual(translated["review_id"], preview["review_id"])
            self.assertIn(knowledge._t(language, "current-version"), translated["review_lines"][1])
            self.assertIn(knowledge._t(language, "import-id"), translated["review_lines"][4])
        self.call("confirm", preview["review_id"])
        self.assertEqual(self.repo.writes, writes)


    def test_binding_steps_edit_only_the_current_draft(self):
        self.create_game("Game")
        self.call("section", "1")
        self.confirm(self._create_binding_profile_review())
        self.call("new")
        writes = list(self.repo.writes)
        first = self.call("binding-step", "append|keyboard|A|-|100",
                          edits={"binding-action": "Jump", "strokes": ""})
        self.assertTrue(first["dirty"])
        self.call("binding-step", "join|0|keyboard|Shift|-")
        self.call("binding-step", "duration|1|250")
        self.call("binding-step", "append|controller|a|0|1")
        self.call("binding-step", "drop-key|1")
        current = self.call("edit")
        raw = next(f["value"] for f in current["fields"] if f["id"] == "strokes")
        self.assertEqual(knowledge._strokes(raw)[0].duration_ms, 250)
        self.assertEqual(knowledge._strokes(raw)[1].controls[0].slot, 0)
        for command in ("join|01|keyboard|A|-", "append|mouse|left|0|1",
                        "duration|0|0", "append|controller|a|16|1",
                        "drop-key|33", "append|keyboard|Ａ|-|1"):
            rejected = self.call("binding-step", command)
            self.assertEqual(next(f["value"] for f in rejected["fields"] if f["id"] == "strokes"), raw)
            self.assertEqual(self.repo.writes, writes)
        self.call("binding-step", "drop-step|0")
        empty = self.call("binding-step", "drop-key|0")
        self.assertEqual(next(f["value"] for f in empty["fields"] if f["id"] == "strokes"), "")
        self.assertFalse(empty["can_save"])
        self.call("binding-step", "append|mouse|left|-|15")
        review = self.call("save")
        self.assertTrue(review["reviewing"])
        blocked = self.call("binding-step", "drop-step|0", edits={"strokes": ""})
        self.assertTrue(blocked["reviewing"])
        self.assertEqual(self.repo.writes, writes)
        self.call("cancel-review")
        self.confirm(self.call("save"))
        self.assertEqual(len(self.repo.writes), len(writes) + 1)

    def _create_binding_profile_review(self):
        self.call("new-profile")
        return self.call("save", edits={"profile-name": "Default"})

    def test_binding_step_rejects_other_sections_and_stale_game(self):
        game = self.create_game("Game")
        self.call("new")
        old = self.call("edit", edits={"name": "Draft"})
        rejected = self.call("binding-step", "append|keyboard|A|-|1")
        self.assertEqual(rejected["fields"], old["fields"])
        self.call("discard")
        self.call("section", "1")
        self.confirm(self._create_binding_profile_review())
        self.call("new")
        self.call("binding-step", "append|keyboard|A|-|1", edits={"binding-action": "Jump"})
        writes = list(self.repo.writes)
        # A valid concurrent edit changes both the revision and the domain steps.
        other = NativeKnowledge()
        self.call("game", game, service=other)
        self.call("new", service=other)
        other_review = self.call("save", edits={"name": "Other"}, service=other)
        self.call("confirm", other_review["review_id"], service=other)
        writes = list(self.repo.writes)
        rejected = self.call("binding-step", "drop-step|0")
        self.assertEqual(rejected["notice"], knowledge._t(self.language, "stale"))
        raw = next(f["value"] for f in rejected["fields"] if f["id"] == "strokes")
        self.assertEqual(knowledge._strokes(raw)[0].controls[0].code, "A")
        self.assertEqual(self.repo.writes, writes)

    def test_typed_field_and_conflict_filters_are_read_only(self):
        self.create_game("Game")
        self.create_record("Alpha", cost="2")
        self.create_record("Beta", cost="3")
        writes = list(self.repo.writes)
        all_rows = self.call("search", "Alpha", query="Alpha")
        self.assertEqual([r["title"] for r in all_rows["rows"]], ["Alpha"])
        # Numeric text can also match a record ID; use the typed field filter.
        exact = self.call("search", "cost=2", query="cost=2", filter_index=1)
        self.assertEqual([r["title"] for r in exact["rows"]], ["Alpha"])
        filtered = self.call("search", "cost=3", query="cost=3", filter_index=1)
        self.assertEqual([r["title"] for r in filtered["rows"]], ["Beta"])
        for query in ("", "cost=", "unknown=3", "cost=true"):
            result = self.call("search", query, query=query, filter_index=1)
            self.assertEqual(result["rows"], [])
            self.assertEqual(result["notice"], knowledge._t(self.language, "filter-invalid"))
        for language in LANGUAGES:
            self.language = language
            label = knowledge._t(language, "cost")
            result = self.call("search", label + "=2", query=label + "=2", filter_index=1)
            self.assertEqual([r["title"] for r in result["rows"]], ["Alpha"])
        self.assertEqual(self.repo.writes, writes)



    def test_binding_step_cannot_cross_games_or_use_a_removed_game(self):
        first = self.create_game("First")
        second = self.create_game("Second")
        self.call("game", first)
        self.call("section", "1")
        self.confirm(self._create_binding_profile_review())
        self.call("new")
        draft = self.call("binding-step", "append|keyboard|A|-|1")
        raw = next(f["value"] for f in draft["fields"] if f["id"] == "strokes")
        writes = list(self.repo.writes)
        blocked = self.call("game", second)
        self.assertEqual(blocked["game_id"], first)
        self.assertEqual(blocked["notice"], knowledge._t(self.language, "dirty"))
        self.repo.names.pop(first)
        stale = self.call("binding-step", "drop-step|0")
        self.assertEqual(stale["notice"], knowledge._t(self.language, "stale"))
        self.assertEqual(stale["fields"], [])
        self.assertEqual(self.service._editor["values"]["strokes"], raw)
        self.assertEqual(self.repo.writes, writes)
        self.assertEqual(self.repo.values[second][0], 1)

    def test_binding_conflict_filter_and_hidden_view_filter(self):
        self.create_game("Game")
        self.call("section", "1")
        self.confirm(self._create_binding_profile_review())
        same = '[{"duration_ms":100,"controls":[{"source":"keyboard","code":"A","slot":null}]}]'
        different = '[{"duration_ms":100,"controls":[{"source":"keyboard","code":"B","slot":null}]}]'
        for name, strokes in (("First", same), ("Second", same), ("Third", different)):
            self.call("new")
            self.confirm(self.call("save", edits={"binding-action": name, "strokes": strokes}))
        writes = list(self.repo.writes)
        filtered = self.call("filter", "1", filter_index=1)
        self.assertEqual({r["title"] for r in filtered["rows"]}, {"First", "Second"})
        self.assertTrue(all(r["conflict_id"] for r in filtered["rows"]))
        self.call("profiles")
        rejected = self.call("filter", "1", filter_index=1)
        self.assertEqual(rejected["filter"], 0)
        self.assertEqual(rejected["notice"], knowledge._t(self.language, "invalid"))
        self.assertEqual(self.repo.writes, writes)

    def test_binding_draft_limits_and_invalid_json(self):
        raw = ""
        for _ in range(32):
            raw = knowledge._binding_draft(raw, "append|keyboard|A|-|60000")
        with self.assertRaises(ValueError):
            knowledge._binding_draft(raw, "append|keyboard|B|-|1")
        chord = ""
        for code in "ABCDEFGH":
            chord = knowledge._binding_draft(chord, "append|keyboard|A|-|1" if not chord
                                              else f"join|0|keyboard|{code}|-")
        with self.assertRaises(ValueError):
            knowledge._binding_draft(chord, "join|0|keyboard|I|-")
        for bad in ('[]', '{"duration_ms":1}', '[{"duration_ms":true,"controls":[]}]'):
            with self.subTest(raw=bad), self.assertRaises(ValueError):
                knowledge._binding_draft(bad, "append|keyboard|A|-|1")



    def test_catalogue_batch_preview_confirm_cancel_and_duplicate(self):
        game = self.create_game("Game")
        self.call("section", "3")
        path = "/synthetic/catalogue.json"
        batch = {"format": "shadowplayer-catalogue/1", "game_id": game,
                 "rows": [{"id": "card-1", "values": {"name": "Same"}},
                          {"id": "card-2", "values": {"name": "Same"}}]}
        self.repo.files[path] = json.dumps(batch).encode("utf-8")
        before = copy.deepcopy(self.repo.values[game])
        writes = list(self.repo.writes)
        preview = self.call("preview-import", path)
        self.assertTrue(preview["can_confirm"])
        self.assertIn(game, preview["review_lines"][0])
        self.assertIn("#1 · card-1", preview["review_lines"][1])
        self.assertIn("#2 · card-2", preview["review_lines"][2])
        self.assertEqual(self.repo.values[game], before)
        self.call("cancel-review")
        self.assertEqual(self.repo.writes, writes)
        result = self.confirm(self.call("preview-import", path))
        self.assertFalse(result["reviewing"])
        revision, after = self.repo.values[game]
        self.assertEqual(revision, before[0] + 1)
        self.assertEqual(len(after["steps"]), len(before[1]["steps"]) + 1)
        self.assertEqual(after["manual"], before[1]["manual"])
        self.assertEqual(after["bindings"], before[1]["bindings"])
        self.assertEqual(len(self.repo.writes), len(writes) + 1)
        duplicate = self.call("preview-import", path)
        self.assertFalse(duplicate["can_confirm"])
        self.assertIn(knowledge._t(self.language, "duplicate"), duplicate["review_lines"][1])
        self.assertEqual(len(self.repo.writes), len(writes) + 1)

    def test_catalogue_batch_rejects_mixed_errors_and_changed_sources(self):
        game = self.create_game("Game")
        self.call("section", "3")
        path = "/synthetic/catalogue.json"
        batch = {"format": "shadowplayer-catalogue/1", "game_id": game,
                 "rows": [{"id": "card-1", "values": {"name": "Card"}}]}
        writes = list(self.repo.writes)
        bad = copy.deepcopy(batch)
        bad["rows"].append({"id": "private invalid id", "values": {"name": "private value"}})
        self.repo.files[path] = json.dumps(bad).encode("utf-8")
        preview = self.call("preview-import", path)
        self.assertFalse(preview["can_confirm"])
        self.assertIn(knowledge._t(self.language, "error"), preview["review_lines"][2])
        self.assertNotIn("private", "\n".join(preview["review_lines"]))
        self.call("cancel-review")
        self.repo.files[path] = json.dumps(batch).encode("utf-8")
        preview = self.call("preview-import", path)
        self.repo.files[path] += b" "
        rejected = self.call("confirm", preview["review_id"])
        self.assertFalse(rejected["can_confirm"])
        self.assertEqual(rejected["notice"], knowledge._t(self.language, "stale"))
        self.assertEqual(self.repo.writes, writes)
        self.assertFalse(self.call("preview-restore-file", path)["can_confirm"])
        other = copy.deepcopy(batch)
        other["game_id"] = "f" * 32
        self.repo.files[path] = json.dumps(other).encode("utf-8")
        self.assertFalse(self.call("preview-import", path)["can_confirm"])
        self.assertEqual(self.repo.writes, writes)

    def test_catalogue_batch_rechecks_database_and_closed_shape(self):
        game = self.create_game("Game")
        self.call("section", "3")
        path = "/synthetic/catalogue.json"
        batch = {"format": "shadowplayer-catalogue/1", "game_id": game,
                 "rows": [{"id": "card-1", "values": {"name": "Card"}}]}
        for invalid in (dict(batch, extra=True), dict(batch, rows=[]),
                        dict(batch, rows=[batch["rows"][0]] * 501),
                        dict(batch, format="other")):
            self.repo.files[path] = json.dumps(invalid).encode("utf-8")
            self.assertFalse(self.call("preview-import", path)["can_confirm"])
        self.repo.files[path] = json.dumps(batch).encode("utf-8")
        preview = self.call("preview-import", path)
        revision, value = self.repo.values[game]
        domain = knowledge._domain(game, value)
        domain.add_step("import", 3, "")
        self.repo.write(game, "knowledge", revision, domain.data(), "knowledge:import")
        writes = list(self.repo.writes)
        rejected = self.call("confirm", preview["review_id"])
        self.assertEqual(rejected["notice"], knowledge._t(self.language, "stale"))
        self.assertEqual(self.repo.writes, writes)

    def test_controller_help_uses_one_based_slots_without_changing_data(self):
        raw = knowledge._binding_draft("", "append|controller|a|15|100")
        self.assertEqual(knowledge._strokes(raw)[0].controls[0].slot, 15)
        for language in LANGUAGES:
            help_text = knowledge._stroke_help(raw, language)
            self.assertIn("[16]", help_text)
            self.assertNotIn("[15]", help_text)
        self.assertEqual(knowledge._strokes(raw)[0].controls[0].slot, 15)



    def test_catalogue_batch_updates_only_selected_id(self):
        game = self.create_game("Game")
        self.call("section", "3")
        path = "/synthetic/catalogue.json"
        batch = {"format": "shadowplayer-catalogue/1", "game_id": game,
                 "rows": [{"id": "card-1", "values": {"name": "Old"}},
                          {"id": "card-2", "values": {"name": "Old"}}]}
        self.repo.files[path] = json.dumps(batch).encode("utf-8")
        self.confirm(self.call("preview-import", path))
        before = copy.deepcopy(self.repo.values[game])
        writes = list(self.repo.writes)
        batch["rows"][0]["values"]["name"] = "New"
        self.repo.files[path] = json.dumps(batch).encode("utf-8")
        preview = self.call("preview-import", path)
        self.assertIn(knowledge._t(self.language, "update"), preview["review_lines"][1])
        self.assertIn(knowledge._t(self.language, "duplicate"), preview["review_lines"][2])
        self.assertTrue(preview["can_confirm"])
        self.confirm(preview)
        revision, after = self.repo.values[game]
        self.assertEqual(revision, before[0] + 1)
        self.assertEqual(len(after["steps"]), len(before[1]["steps"]) + 1)
        self.assertEqual(after["manual"], before[1]["manual"])
        self.assertEqual(after["bindings"], before[1]["bindings"])
        self.assertEqual(len(self.repo.writes), len(writes) + 1)
        catalogue = knowledge._domain(game, after).catalogue
        self.assertEqual(catalogue.get("card-1").values["name"], "New")
        self.assertEqual(catalogue.get("card-2").values["name"], "Old")



    def test_game_creation_is_one_publication_and_never_retries_unknown(self):
        self.call("new-game")
        review = self.call("save", edits={"game-name": "New"})
        self.assertTrue(review["can_confirm"])
        self.repo.fail_after_write = True
        result = self.call("confirm", review["review_id"])
        self.assertTrue(self.service._uncertain)
        self.assertFalse(result["can_confirm"])
        self.assertEqual(len(self.repo.names), 1)
        self.assertEqual(len(self.repo.writes), 1)
        game = next(iter(self.repo.names))
        revision, data = self.repo.values[game]
        self.assertEqual(revision, 1)
        self.assertEqual(data["steps"], [{"number": 1, "action": "create-game", "section": 0, "subject": game}])
        self.assertEqual(self.repo.writes[0][2], "knowledge:create-game")
        self.call("confirm", review["review_id"])
        self.assertEqual(len(self.repo.writes), 1)

    def test_confirmation_rechecks_same_revision_at_write(self):
        game = self.create_game("Game")
        branch = FakeRepository()
        branch.names = copy.deepcopy(self.repo.names)
        branch.values = copy.deepcopy(self.repo.values)
        other = NativeKnowledge()
        self.call("game", game, service=other, repo=branch)
        self.call("new", service=other, repo=branch)
        branch_review = self.call("save", edits={"name": "External"}, service=other, repo=branch)
        self.call("confirm", branch_review["review_id"], service=other, repo=branch)
        self.create_record("Local")
        revision, original = self.repo.values[game]
        alternate_revision, alternate = branch.values[game]
        self.assertEqual(revision, alternate_revision)
        self.assertNotEqual(original, alternate)
        self.call("new")
        review = self.call("save", edits={"name": "Draft"})
        writes = list(self.repo.writes)
        original_write = self.repo.write
        expected_values = []

        def replace_before_write(*args, **kwargs):
            expected_values.append(copy.deepcopy(kwargs["expected_value"]))
            self.repo.values[game] = (alternate_revision, copy.deepcopy(alternate))
            return original_write(*args, **kwargs)

        self.repo.write = replace_before_write
        self.call("confirm", review["review_id"])
        self.assertEqual(expected_values, [original])
        self.assertTrue(self.service._uncertain)
        self.assertEqual(self.repo.writes, writes)
        self.assertEqual(self.repo.values[game], (alternate_revision, alternate))

    def test_selected_binding_copy_is_localized_without_changing_user_data(self):
        # OpenAI-Codex_BindingCopyAS: The saved controls, not user captions, supply all languages.
        self.create_game("Private game")
        self.call("section", "1")
        self.confirm(self._create_binding_profile_review())
        controls = [{"source": "keyboard", "code": "A", "slot": None},
                    {"source": "mouse", "code": "left", "slot": None},
                    {"source": "controller", "code": "a", "slot": 15}]
        raw = json.dumps([{"duration_ms": 10, "controls": controls}] * 9)
        name = "Keyboard Mouse Controller 原名"
        self.call("new")
        self.confirm(self.call("save", edits={"binding-action": name, "strokes": raw}))
        self.call("new")
        other = json.dumps([{"duration_ms": 20, "controls": [
            {"source": "keyboard", "code": "B", "slot": None}]}])
        rows = self.confirm(self.call("save", edits={"binding-action": "Other", "strokes": other}))["rows"]
        selected_id = next(row["id"] for row in rows if row["title"] == name)
        snapshot = self.call("select", selected_id)
        reads, writes = list(self.repo.reads), list(self.repo.writes)
        display = self.service._display_schema(snapshot)
        selected = next(row for row in snapshot["rows"] if row["id"] == selected_id)
        texts = display["rows"][selected_id]["binding_texts"]
        self.assertEqual(len(texts), 5)
        self.assertEqual(selected["detail"], selected["combination"])
        self.assertEqual(selected["detail"], texts[LANGUAGES.index(self.language)])
        self.assertEqual(selected["title"], name)
        self.assertTrue(all("binding_texts" not in row for key, row in display["rows"].items()
                            if key != selected_id))
        self.assertEqual((display["rows"][selected_id]["detail_key"],
                          display["rows"][selected_id]["value"]), ("", ""))
        for language, text in zip(LANGUAGES, texts):
            self.assertEqual(text, knowledge._stroke_summary(knowledge._strokes(raw), language))
            self.assertIn(knowledge._t(language, "key-source"), text)
            self.assertIn(knowledge._t(language, "mouse-source"), text)
            self.assertIn(knowledge._t(language, "controller-source") + "[16]", text)
            self.assertIn(knowledge._t(language, "more-strokes") + ": 1", text)
            self.assertNotIn(name, text)
            self.assertTrue(text and "\0" not in text and len(text.encode("utf-8")) <= 4096)
        self.assertEqual((self.repo.reads, self.repo.writes), (reads, writes))

        # Refreshing in each language preserves the same saved row and portable strokes.
        for language in LANGUAGES:
            self.language = language
            current = self.call("refresh")
            projection = self.service._display_schema(current)
            row = next(row for row in current["rows"] if row["id"] == selected_id)
            self.assertEqual(row["title"], name)
            self.assertEqual(row["detail"], texts[LANGUAGES.index(language)])
            self.assertEqual(row["combination"], row["detail"])
            self.assertEqual(projection["rows"][selected_id]["binding_texts"], texts)
        self.assertEqual(self.repo.writes, writes)

        stale = copy.deepcopy(current)
        next(row for row in stale["rows"] if row["id"] == selected_id)["detail"] = "unverified"
        self.assertNotIn("binding_texts", self.service._display_schema(stale)["rows"][selected_id])
        self.service._uncertain = True
        try:
            self.assertNotIn("binding_texts", self.service._display_schema(current)["rows"][selected_id])
        finally:
            self.service._uncertain = False
        self.call("edit", edits={"binding-action": "Unsaved name"})
        review = self.call("save")
        self.assertTrue(review["reviewing"])
        self.assertIsNone(self.service._display_schema(review))
        cancelled = self.call("cancel-review")
        self.assertEqual(next(row["title"] for row in cancelled["rows"] if row["id"] == selected_id), name)
        self.assertEqual(self.repo.writes, writes)



    def test_controller_binding_list_shows_one_based_slot(self):
        self.create_game("Game")
        self.call("section", "1")
        self.confirm(self._create_binding_profile_review())
        self.call("new")
        raw = knowledge._binding_draft("", "append|controller|a|0|100")
        result = self.confirm(self.call("save", edits={"binding-action": "Jump", "strokes": raw}))
        self.assertIn("[1]", result["rows"][0]["combination"])
        self.assertNotIn("[0]", result["rows"][0]["detail"])
        self.assertEqual(knowledge._strokes(raw)[0].controls[0].slot, 0)



if __name__ == "__main__":
    unittest.main()

# OpenAI-Codex_RestoreKnowledgeY
# OpenAI-Codex_GamePublishAE
# OpenAI-Codex_RequiredFieldAH
# OpenAI-Codex_BindingCopyAS
