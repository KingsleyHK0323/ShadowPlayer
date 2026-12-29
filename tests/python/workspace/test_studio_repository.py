"""Synthetic tests for the bounded studio repository."""

# OpenAI-Codex_SourceCode01

from copy import deepcopy
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.workspace import studio_repository as repo


class FakeStore:
    def __init__(self, game_id, rows=None, documents=None, changes=None):
        self.game_id = game_id
        self.rows = rows or []
        self.documents = documents or {}
        self.changes = changes or {}

    @classmethod
    def create(cls, game_id):
        return cls(game_id)

    @classmethod
    def from_bytes(cls, data, game_id):
        value = json.loads(data)
        if value["game_id"] != game_id:
            raise ValueError("identity")
        return cls(**value)

    def add(self, kind, payload):
        self.rows.append(dict(id=len(self.rows) + 1, kind=kind, payload=payload,
                              session_id=None, parent_id=None, ordinal=None, revision=1))
        return len(self.rows)

    def get(self, ident):
        return deepcopy(self.rows[ident - 1])

    def list_items(self, *, kind):
        return [deepcopy(row) for row in self.rows if row["kind"] == kind]

    def read_document(self, domain):
        revision, value = self.documents.get(domain, (0, None))
        return revision, deepcopy(value)

    def write_document(self, domain, expected_revision, value, summary):
        revision, _ = self.read_document(domain)
        if revision != expected_revision:
            raise ValueError("revision")
        revision += 1
        self.documents[domain] = (revision, deepcopy(value))
        self.changes.setdefault(domain, []).append(
            dict(revision=revision, summary=summary, value=deepcopy(value)))
        return revision

    def document_history(self, domain):
        return deepcopy(self.changes.get(domain, []))

    def to_bytes(self):
        return json.dumps(dict(game_id=self.game_id, rows=self.rows,
                               documents=self.documents, changes=self.changes),
                          sort_keys=True).encode("utf-8")

    def close(self):
        pass


class StudioInputTests(unittest.TestCase):
    def test_names_are_data_not_paths(self):
        self.assertEqual(repo._name("../display name"), "../display name")
        for name in ("", " spaced", "line\nname", "x" * 201):
            with self.subTest(name=name), self.assertRaises(repo.WorkspaceError):
                repo._name(name)

    def test_ids_and_domains_are_strict(self):
        for value in ("../game", "A" * 32, "f" * 31, True, ""):
            with self.subTest(value=value), self.assertRaises(repo.WorkspaceError):
                repo._game_id(value)
        for value in ("session", "Knowledge", "", True):
            with self.subTest(value=value), self.assertRaises(repo.WorkspaceError):
                repo._domain(value)
        self.assertEqual(repo._game_id("a" * 32), "a" * 32)


_HOSTED = (os.environ.get("GITHUB_ACTIONS") == "true"
           and os.environ.get("RUNNER_OS") in ("Windows", "Linux"))


@unittest.skipUnless(_HOSTED, "filesystem checks require the hosted test environment")
class StudioRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve(strict=True)
        self.store_patch = patch.object(repo, "LearningStore", FakeStore)
        self.store_patch.start()
        self.addCleanup(self.store_patch.stop)
        self.repo = repo.StudioRepository(self.root, registered_roots=(self.root,))

    def test_readback_rejects_equal_values_with_different_json_types(self):
        game = self.repo.create_game("Typed")
        decode = FakeStore.from_bytes
        for submitted, changed in ((1, True), (1, 1.0), (True, 1), (1.0, 1)):
            with self.subTest(submitted=submitted, changed=changed):
                def altered(data, game_id):
                    store = decode(data, game_id)
                    if "knowledge" in store.documents:
                        revision, _ = store.read_document("knowledge")
                        store.documents["knowledge"] = (revision, {"nested": [changed]})
                    return store

                with patch.object(FakeStore, "from_bytes", side_effect=altered):
                    with patch.object(self.repo, "_publish") as publish:
                        with self.assertRaises(repo.WorkspaceError):
                            self.repo.write(game, "knowledge", 0, {"nested": [submitted]}, "typed")
                        publish.assert_not_called()
                self.assertEqual(self.repo.read(game, "knowledge"), (0, None))
                self.assertEqual(self.repo.history(game, "knowledge"), [])

    def test_game_isolation_history_and_stale_write(self):
        self.assertEqual(self.repo.games(), [])
        one = self.repo.create_game("../Game one")
        two = self.repo.create_game("Game two")
        self.assertNotEqual(one, two)
        self.assertEqual(self.repo.games(), sorted(
            [dict(id=one, name="../Game one"), dict(id=two, name="Game two")],
            key=lambda game: game["id"]))
        self.assertEqual(self.repo.read(one, "knowledge"), (0, None))
        self.assertEqual(self.repo.write(one, "knowledge", 0, {"a": 1}, "first"), 1)
        self.assertEqual(self.repo.read(two, "knowledge"), (0, None))
        self.assertEqual(self.repo.read(one, "video"), (0, None))
        with self.assertRaises(repo.WorkspaceConflict):
            self.repo.write(one, "knowledge", 0, {"a": 2}, "stale")
        self.assertEqual(self.repo.history(one, "knowledge"),
                         [dict(revision=1, summary="first", value={"a": 1})])
        self.assertTrue((self.root / ".shadowplayer-studio" / one / "learning.spdb").is_file())

    def test_failed_creation_keeps_existing_games_and_pending_private(self):
        game = self.repo.create_game("Existing")
        with patch.object(repo.LearningStore, "create", side_effect=ValueError("synthetic")):
            with self.assertRaises(ValueError):
                self.repo.create_game("Failed")
        self.assertEqual(self.repo.games(), [dict(id=game, name="Existing")])
        with patch.object(repo, "write_verified_exclusive", side_effect=OSError("synthetic")):
            with self.assertRaises(OSError):
                self.repo.create_game("Failed write")
        self.assertEqual(self.repo.games(), [dict(id=game, name="Existing")])
        next_game = self.repo.create_game("Next")
        self.assertEqual({row["id"] for row in self.repo.games()}, {game, next_game})

    def test_reserved_exchange_and_invalid_formal_game_are_rejected(self):
        game = self.repo.create_game("Game")
        for path in (self.root / ".shadowplayer-studio" / game / "copy.json",
                     self.root / ".pending-example" / "copy.json",
                     self.root / ".stage-example" / "copy.json"):
            with self.subTest(path=path), self.assertRaises(repo.WorkspaceError):
                self.repo.write_export(str(path), b"{}")
        (self.root / ".shadowplayer-studio" / ("f" * 32)).mkdir()
        with self.assertRaises((OSError, repo.WorkspaceError)):
            self.repo.games()

    def test_failed_publish_does_not_add_history(self):
        game = self.repo.create_game("Game")
        self.repo.write(game, "video", 0, {"x": 1}, "first")
        with patch.object(repo.os, "replace", side_effect=OSError("synthetic")):
            with self.assertRaises(OSError):
                self.repo.write(game, "video", 1, {"x": 2}, "failed")
        self.assertEqual(self.repo.read(game, "video"), (1, {"x": 1}))
        self.assertEqual(len(self.repo.history(game, "video")), 1)

    def test_unknown_namespace_and_unregistered_root_are_rejected(self):
        with self.assertRaises(repo.WorkspaceError):
            repo.StudioRepository(self.root, registered_roots=())
        game = self.repo.create_game("Game")
        with self.assertRaises(repo.WorkspaceError):
            self.repo.read("../" + game, "video")
        (self.root / ".shadowplayer-studio" / "unknown").mkdir()
        with self.assertRaises(repo.WorkspaceError):
            self.repo.games()

    def test_exchange_is_explicit_exclusive_and_root_bound(self):
        game = self.repo.create_game("Game")
        target = self.root / "copy.json"
        self.repo.write_export(str(target), b'{"x":1}')
        self.assertEqual(self.repo.read_import(str(target)), b'{"x":1}')
        with self.assertRaises(repo.WorkspaceConflict):
            self.repo.write_export(str(target), b"other")
        self.assertEqual(target.read_bytes(), b'{"x":1}')
        for path in (self.root.parent / "outside.json", self.root / "bad.exe",
                     self.root / ".shadowplayer-studio" / game / "learning.spdb"):
            with self.subTest(path=path), self.assertRaises((repo.WorkspaceError, ValueError)):
                self.repo.read_import(str(path))
        other = self.root / "other-game-root"
        other.mkdir()
        nested = other / "data.json"
        nested.write_bytes(b"{}")
        separate = repo.StudioRepository(self.root, registered_roots=(self.root, other))
        with self.assertRaises(repo.WorkspaceError):
            separate.read_import(str(nested))

    def test_hardlink_and_changed_game_identity_are_rejected(self):
        game = self.repo.create_game("Game")
        path = self.root / ".shadowplayer-studio" / game / "learning.spdb"
        alias = self.root / "alias.json"
        try:
            os.link(path, alias)
        except OSError:
            self.skipTest("hard links are unavailable")
        with self.assertRaises(repo.WorkspaceError):
            self.repo.read(game, "video")
        with self.assertRaises(repo.WorkspaceError):
            self.repo.read_import(str(alias))


@unittest.skipUnless(_HOSTED, "Store56 integration requires the hosted test environment")
class StoreIntegrationTests(unittest.TestCase):
    def test_real_store_document_roundtrip(self):
        with TemporaryDirectory() as raw:
            root = Path(raw).resolve(strict=True)
            repository = repo.StudioRepository(root, registered_roots=(root,))
            game = repository.create_game("Synthetic game")
            self.assertEqual(repository.read(game, "knowledge"), (0, None))
            revision = repository.write(game, "knowledge", 0, {"note": "example"}, "initial")
            self.assertEqual(repository.read(game, "knowledge"), (revision, {"note": "example"}))
            self.assertEqual(repository.history(game, "knowledge")[-1]["summary"], "initial")


if __name__ == "__main__":
    unittest.main()
