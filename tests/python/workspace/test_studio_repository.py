"""Synthetic tests for the bounded studio repository."""

# OpenAI-Codex_SourceCode01
# OpenAI-Codex_StepsStoreV
# OpenAI-Codex_SequenceFixW
# OpenAI-Codex_RestoreAtomicY
# OpenAI-Codex_GamePublishAE

from copy import deepcopy
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.workspace import learning_store_v2 as store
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
        revision, previous = self.read_document(domain)
        if revision != expected_revision:
            raise ValueError("revision")
        if revision and repo._same_json(previous, value):
            return revision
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



def _restored_knowledge(game_id):
    from shadowplayer_worker.workspace.game_knowledge import GameKnowledge
    from shadowplayer_worker.workspace.game_bindings import BindingLibrary, GameBindings

    manual = GameKnowledge(game_id)
    manual.create_record("card-1", {"name": "Personal " + "a" * 32, "cost": 1.0}, confirmed=True)
    manual.edit_record("card-1", {"name": "Personal " + "a" * 32, "cost": 2.0},
                       expected_version=1, confirmed=True)
    return {"schema": "shadowplayer-knowledge-domain/1", "game_id": game_id,
            "manual": manual.to_dict(), "catalogue": GameKnowledge(game_id).to_dict(),
            "bindings": json.loads(BindingLibrary((GameBindings(game_id),)).to_json()),
            "steps": [{"number": 1, "action": "restore", "section": 0, "subject": ""}]}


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
        self.version_patch = patch.object(repo, "_store_version", return_value=3)
        self.version_patch.start()
        self.addCleanup(self.version_patch.stop)
        self.repo = repo.StudioRepository(self.root, registered_roots=(self.root,))


    def test_document_steps_are_scoped_to_the_verified_game(self):
        # Use the real store so the projection and game identity are checked together.
        self.store_patch.stop()
        self.version_patch.stop()
        first = self.repo.create_game("First")
        second = self.repo.create_game("Second")
        self.repo.write(first, "knowledge", 0, {"private": "first"}, "Unknown /private/first")
        self.repo.write(second, "video", 0, {"private": "second"}, "Video review")
        self.repo.write(first, "video", 0, {"private": "third"}, "Video storage reference")
        empty = self.repo.create_game("Empty")
        # Game creation occupies seq=1; cursors retain the actual audit sequence.
        self.assertEqual(self.repo.document_steps(first, limit=1), {
            "items": [{"seq": 3, "domain": "video", "revision": 1,
                       "action": "storage-reference"}], "has_more": True})
        self.assertEqual(self.repo.document_steps(first, before_seq=3), {
            "items": [{"seq": 2, "domain": "knowledge", "revision": 1,
                       "action": "changed"}], "has_more": False})
        self.assertEqual(self.repo.document_steps(first, before_seq=2), {
            "items": [], "has_more": False})
        self.assertEqual(self.repo.document_steps(second), {
            "items": [{"seq": 2, "domain": "video", "revision": 1,
                       "action": "review"}], "has_more": False})
        self.assertEqual(self.repo.document_steps(empty), {"items": [], "has_more": False})
        with self.assertRaises(repo.WorkspaceError):
            self.repo.document_steps("../other")
        for value in (True, 0, 51, "2"):
            with self.subTest(limit=value), self.assertRaises(ValueError):
                self.repo.document_steps(first, limit=value)
        with self.assertRaises(ValueError):
            self.repo.document_steps(first, before_seq=store.MAX_ID + 1)
        self.assertNotIn("/private", repr(self.repo.document_steps(first)))
        # Only an identical, already validated byte image may avoid full validation.
        with patch.object(store.LearningStore, "from_bytes", wraps=store.LearningStore.from_bytes) as validate:
            self.repo.document_steps(first)
            self.repo.document_steps(first, before_seq=2)
            self.assertEqual(validate.call_count, 0)
            self.repo.write(first, "knowledge", 1, {"private": "changed"}, "knowledge:save")
            validate.reset_mock()
            self.assertEqual(self.repo.document_steps(first)["items"][0]["action"], "save")
            self.assertEqual(validate.call_count, 1)

    def test_retention_is_bounded_and_legacy_files_are_untouched(self):
        game = self.repo.create_game("Retention")
        directory = self.root / ".shadowplayer-studio" / game
        legacy = directory / (".backup-" + "a" * 32 + ".spdb")
        unknown = directory / ".recovery-v1-unknown.spdb"
        legacy.write_bytes(b"legacy evidence")
        unknown.write_bytes(b"unrecognized")
        for revision in range(50):
            self.assertEqual(self.repo.write(game, "video", revision,
                                             {"sample": revision}, "change"), revision + 1)
        self.assertEqual(legacy.read_bytes(), b"legacy evidence")
        self.assertEqual(unknown.read_bytes(), b"unrecognized")
        copies = [p for p in directory.iterdir() if repo._RECOVERY_NAME.fullmatch(p.name)]
        self.assertEqual(len(copies), 2)
        self.assertFalse(any(p.name.startswith(".retire-v1-") for p in directory.iterdir()))
        reopened = repo.StudioRepository(self.root, registered_roots=(self.root,))
        self.assertEqual(reopened.read(game, "video"), (50, {"sample": 49}))
        with patch.object(reopened, "_publish") as publish:
            self.assertEqual(reopened.write(game, "video", 50, {"sample": 49}, "same"), 50)
            publish.assert_not_called()
        with self.assertRaises(repo.WorkspaceConflict):
            reopened.write(game, "video", 49, {"sample": 50}, "stale")
        self.assertEqual(len(reopened.history(game, "video")), 50)

    def test_unknown_receipt_and_replaced_copy_are_never_removed(self):
        game = self.repo.create_game("Unknown")
        directory = self.root / ".shadowplayer-studio" / game
        receipt = directory / repo._RECEIPT
        receipt.write_bytes(b"unrelated")
        with self.assertRaises(repo.WorkspaceConflict):
            self.repo.write(game, "knowledge", 0, {"a": 1}, "first")
        self.assertEqual(receipt.read_bytes(), b"unrelated")
        self.assertEqual(self.repo.read(game, "knowledge"), (0, None))
        other = self.repo.create_game("Replacement")
        directory = self.root / ".shadowplayer-studio" / other
        self.repo.write(other, "knowledge", 0, {"a": 1}, "first")
        record = json.loads((directory / repo._RECEIPT).read_bytes())
        copy = directory / record["current"]["name"]
        replacement = directory / "unrelated.tmp"
        replacement.write_bytes(b"foreign")
        os.replace(replacement, copy)
        with self.assertRaises(repo.WorkspaceConflict):
            self.repo.write(other, "knowledge", 1, {"a": 2}, "second")
        self.assertEqual(copy.read_bytes(), b"foreign")
        self.assertEqual(self.repo.read(other, "knowledge"), (1, {"a": 1}))


    def test_failed_readback_restores_original_and_preserves_receipt(self):
        game = self.repo.create_game("Readback")
        directory = self.root / ".shadowplayer-studio" / game
        target = directory / "learning.spdb"
        self.repo.write(game, "video", 0, {"x": 1}, "first")
        original = target.read_bytes()
        replace, read = os.replace, repo._read_file
        published = False
        failed = False

        def observe_replace(source, destination):
            nonlocal published
            result = replace(source, destination)
            if Path(destination) == target:
                published = True
            return result

        def fail_readback(path):
            nonlocal failed
            if path == target and published and not failed:
                failed = True
                raise repo.WorkspaceConflict("synthetic readback failure")
            return read(path)

        with patch.object(repo.os, "replace", side_effect=observe_replace):
            with patch.object(repo, "_read_file", side_effect=fail_readback):
                with self.assertRaisesRegex(repo.WorkspaceConflict, "original was restored"):
                    self.repo.write(game, "video", 1, {"x": 2}, "failed")
        self.assertTrue(failed)
        self.assertEqual(target.read_bytes(), original)
        receipt = json.loads((directory / repo._RECEIPT).read_bytes())
        self.assertEqual(receipt["state"], "prepared")
        self.assertEqual((directory / receipt["current"]["name"]).read_bytes(), original)
        reopened = repo.StudioRepository(self.root, registered_roots=(self.root,))
        self.assertEqual(reopened.read(game, "video"), (1, {"x": 1}))
        with self.assertRaises(repo.WorkspaceConflict):
            reopened.write(game, "video", 1, {"x": 3}, "retry")

    def test_interrupted_publication_keeps_evidence_and_blocks_retry(self):
        game = self.repo.create_game("Interrupted")
        directory = self.root / ".shadowplayer-studio" / game
        target = directory / "learning.spdb"
        self.repo.write(game, "video", 0, {"x": 1}, "first")
        original = target.read_bytes()
        replace = os.replace

        def fail_target(source, destination):
            if Path(destination) == target:
                raise OSError("synthetic publication failure")
            return replace(source, destination)

        with patch.object(repo.os, "replace", side_effect=fail_target):
            with self.assertRaises(OSError):
                self.repo.write(game, "video", 1, {"x": 2}, "failed")
        self.assertEqual(target.read_bytes(), original)
        receipt = json.loads((directory / repo._RECEIPT).read_bytes())
        self.assertEqual(receipt["state"], "prepared")
        self.assertEqual((directory / receipt["current"]["name"]).read_bytes(), original)
        reopened = repo.StudioRepository(self.root, registered_roots=(self.root,))
        self.assertEqual(reopened.read(game, "video"), (1, {"x": 1}))
        with self.assertRaises(repo.WorkspaceConflict):
            reopened.write(game, "video", 1, {"x": 3}, "retry")
        self.assertEqual(target.read_bytes(), original)

    def test_receipt_commit_failure_reports_published_state(self):
        game = self.repo.create_game("Commit failure")
        directory = self.root / ".shadowplayer-studio" / game
        receipt = directory / repo._RECEIPT
        replace = os.replace

        def fail_commit(source, destination):
            if Path(destination) == receipt and receipt.exists():
                raise OSError("synthetic receipt failure")
            return replace(source, destination)

        with patch.object(repo.os, "replace", side_effect=fail_commit):
            with self.assertRaisesRegex(repo.WorkspaceConflict, "Store published"):
                self.repo.write(game, "knowledge", 0, {"a": 1}, "first")
        self.assertEqual(self.repo.read(game, "knowledge"), (1, {"a": 1}))
        self.assertEqual(json.loads(receipt.read_bytes())["state"], "prepared")
        with self.assertRaises(repo.WorkspaceConflict):
            self.repo.write(game, "knowledge", 1, {"a": 2}, "retry")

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

    def test_windows_path_and_handle_times_are_compared_by_source(self):
        from types import SimpleNamespace
        common = dict(st_dev=1, st_ino=2, st_size=3, st_mtime_ns=4, st_nlink=1, st_birthtime_ns=5)
        path_stat = SimpleNamespace(**common, st_ctime_ns=5)
        handle_stat = SimpleNamespace(**common, st_ctime_ns=9)
        self.assertEqual(repo._cross_stamp(path_stat, windows=True),
                         repo._cross_stamp(handle_stat, windows=True))
        self.assertNotEqual(repo._cross_stamp(path_stat, windows=False),
                            repo._cross_stamp(handle_stat, windows=False))
        changed = SimpleNamespace(**{**common, "st_birthtime_ns": 6}, st_ctime_ns=9)
        self.assertNotEqual(repo._cross_stamp(path_stat, windows=True),
                            repo._cross_stamp(changed, windows=True))

    def test_read_file_checks_handle_changes_and_path_replacement(self):
        from types import SimpleNamespace
        target = self.root / "identity.json"
        target.write_bytes(b"abc")
        identity = target.stat()
        real_fstat = os.fstat
        fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns", "st_nlink", "st_mode")

        def exercise(change):
            calls = 0

            def fstat(fd):
                nonlocal calls
                raw = real_fstat(fd)
                if (raw.st_dev, raw.st_ino) != (identity.st_dev, identity.st_ino):
                    return raw
                calls += 1
                values = {name: getattr(raw, name) for name in fields}
                values["st_ctime_ns"] += 1000 + (calls if change else 0)
                return SimpleNamespace(**values)

            def cross(info):
                return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink)

            with patch.object(repo.os, "fstat", side_effect=fstat), patch.object(repo, "_cross_stamp", side_effect=cross):
                return repo._read_file(target)

        self.assertEqual(exercise(False)[0], b"abc")
        with self.assertRaises(repo.WorkspaceConflict):
            exercise(True)
        replacement = self.root / "replacement.json"
        replacement.write_bytes(b"abc")
        components = repo._components
        calls = 0

        def swap(path):
            nonlocal calls
            calls += 1
            if calls == 2:
                os.replace(replacement, target)
            return components(path)

        with patch.object(repo, "_components", side_effect=swap):
            with self.assertRaises(repo.WorkspaceConflict):
                repo._read_file(target)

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

    def test_atomic_create_checks_name_and_accepts_only_empty_initial_knowledge(self):
        from shadowplayer_worker.workspace.game_bindings import BindingLibrary, GameBindings
        from shadowplayer_worker.workspace.game_knowledge import GameKnowledge

        game = "123e4567e89b42d3a456426614174000"
        value = {"schema": "shadowplayer-knowledge-domain/1", "game_id": game,
                 "manual": GameKnowledge(game).to_dict(), "catalogue": GameKnowledge(game).to_dict(),
                 "bindings": json.loads(BindingLibrary((GameBindings(game),)).to_json()),
                 "steps": [{"number": 1, "action": "create-game", "section": 0, "subject": game}]}
        invalid = deepcopy(value)
        invalid["manual"]["records"].append({"id": "not-empty"})
        with self.assertRaises(repo.WorkspaceError):
            self.repo.create_game_with_knowledge("Invalid", game, invalid)
        with self.assertRaises(repo.WorkspaceError):
            self.repo.create_game_from_knowledge("Not a restore", game, value)
        failed_id = "123e4567e89b42d3a456426614174001"
        failed_value = json.loads(json.dumps(value).replace(game, failed_id))
        with patch.object(repo, "write_verified_exclusive", side_effect=OSError("synthetic")):
            with self.assertRaises(OSError):
                self.repo.create_game_with_knowledge("Game", failed_id, failed_value)
        self.assertEqual(self.repo.games(), [])
        self.assertEqual(self.repo.create_game_with_knowledge("Game", game, value), game)
        self.assertEqual(self.repo.read(game, "knowledge"), (1, value))
        self.assertEqual(self.repo.history(game, "knowledge"),
                         [dict(revision=1, summary="knowledge:create-game", value=value)])
        with self.assertRaises(repo.WorkspaceConflict):
            self.repo.create_game("gAME")
        duplicate_id = "123e4567e89b42d3a456426614174002"
        duplicate = json.loads(json.dumps(value).replace(game, duplicate_id))
        with self.assertRaises(repo.WorkspaceConflict):
            self.repo.create_game_with_knowledge("gAME", duplicate_id, duplicate)
        self.assertEqual(self.repo.games(), [dict(id=game, name="Game")])

    def test_expected_value_is_checked_under_write_guard_even_for_same_revision(self):
        game = self.repo.create_game("Game")
        with self.assertRaises(repo.WorkspaceConflict):
            self.repo.write(game, "knowledge", 0, {"v": 1}, "bad", expected_value={})
        self.assertEqual(self.repo.read(game, "knowledge"), (0, None))
        self.assertEqual(self.repo.write(game, "knowledge", 0, {"v": [True]}, "first",
                                         expected_value=None), 1)
        with self.assertRaises(repo.WorkspaceConflict):
            self.repo.write(game, "knowledge", 1, {"v": [2]}, "bad", expected_value={"v": [1]})
        self.assertEqual(self.repo.read(game, "knowledge"), (1, {"v": [True]}))
        self.assertEqual(len(self.repo.history(game, "knowledge")), 1)
        self.assertEqual(self.repo.write(game, "knowledge", 1, {"v": [2]}, "next",
                                         expected_value={"v": [True]}), 2)
        # Existing video callers may omit the optional comparison.
        self.assertEqual(self.repo.write(game, "video", 0, {"v": 1}, "video"), 1)

    def test_same_name_in_distinct_roots_is_allowed(self):
        peer_temp = TemporaryDirectory()
        self.addCleanup(peer_temp.cleanup)
        peer = Path(peer_temp.name).resolve(strict=True)
        registered = repo.StudioRepository(self.root, registered_roots=(self.root, peer))
        first = registered.create_game("Game")
        other = repo.StudioRepository(peer, registered_roots=(self.root, peer))
        second = other.create_game("game")
        self.assertNotEqual(first, second)
        self.assertEqual(registered.games(), [dict(id=first, name="Game")])
        self.assertEqual(other.games(), [dict(id=second, name="game")])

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


    def test_restore_publishes_one_verified_game_without_source_history(self):
        game = "123e4567e89b42d3a456426614174000"
        value = _restored_knowledge(game)
        original = deepcopy(value)
        self.assertEqual(self.repo.create_game_from_knowledge("Restored", game, value), game)
        self.assertEqual(value, original)
        self.assertEqual(self.repo.games(), [{"id": game, "name": "Restored"}])
        self.assertEqual(self.repo.read(game, "knowledge"), (1, original))
        self.assertEqual(self.repo.read(game, "video"), (0, None))
        self.assertEqual(self.repo.history(game, "knowledge"),
                         [dict(revision=1, summary="knowledge:restore", value=original)])

    def test_restore_rejects_duplicate_names_ids_and_unregistered_roots(self):
        first = self.repo.create_game("Existing")
        fresh = "123e4567e89b42d3a456426614174000"
        with self.assertRaises(repo.WorkspaceConflict):
            self.repo.create_game_from_knowledge("eXISTING", fresh, _restored_knowledge(fresh))
        with self.assertRaises(repo.WorkspaceConflict):
            self.repo.create_game_from_knowledge("Other", first, _restored_knowledge(first))
        peer_temp = TemporaryDirectory()
        self.addCleanup(peer_temp.cleanup)
        peer = Path(peer_temp.name).resolve(strict=True)
        other = repo.StudioRepository(peer, registered_roots=(peer,))
        peer_game = other.create_game("Peer")
        registered = repo.StudioRepository(self.root, registered_roots=(self.root, peer))
        with self.assertRaises(repo.WorkspaceConflict):
            registered.create_game_from_knowledge("Other", peer_game, _restored_knowledge(peer_game))
        with self.assertRaises(repo.WorkspaceError):
            repo.StudioRepository(self.root, registered_roots=(self.root, self.root / "child")).create_game_from_knowledge(
                "Other", fresh, _restored_knowledge(fresh))
        self.assertEqual(self.repo.games(), [{"id": first, "name": "Existing"}])
        self.assertEqual(other.games(), [{"id": peer_game, "name": "Peer"}])

    def test_restore_rejects_existing_duplicate_ids_across_registered_roots(self):
        import shutil

        existing = self.repo.create_game("Existing")
        peer_temp = TemporaryDirectory()
        self.addCleanup(peer_temp.cleanup)
        peer = Path(peer_temp.name).resolve(strict=True)
        (peer / repo._NAMESPACE).mkdir()
        shutil.copytree(self.root / repo._NAMESPACE / existing, peer / repo._NAMESPACE / existing)
        registered = repo.StudioRepository(self.root, registered_roots=(self.root, peer))
        game = "123e4567e89b42d3a456426614174000"
        with self.assertRaises(repo.WorkspaceConflict):
            registered.create_game_from_knowledge("New", game, _restored_knowledge(game))
        self.assertFalse((self.root / repo._NAMESPACE / game).exists())

    def test_restore_rejects_invalid_envelopes_before_publication(self):
        game = "123e4567e89b42d3a456426614174000"
        valid = _restored_knowledge(game)
        variants = []
        for section in ("manual", "catalogue"):
            bad = deepcopy(valid)
            bad[section]["game_id"] = "a" * 32
            variants.append(bad)
        bad = deepcopy(valid)
        bad["bindings"]["games"][0]["game_id"] = "a" * 32
        variants.append(bad)
        for step in ({"number": True, "action": "restore", "section": 0, "subject": ""},
                     {"number": 1, "action": "restore", "section": 0.0, "subject": ""},
                     {"number": 1, "action": "import", "section": 0, "subject": ""}):
            bad = deepcopy(valid)
            bad["steps"] = [step]
            variants.append(bad)
        bad = deepcopy(valid)
        bad["steps"].append(deepcopy(bad["steps"][0]))
        variants.append(bad)
        bad = deepcopy(valid)
        bad["manual"]["records"][0]["values"]["cost"] = float("nan")
        variants.append(bad)
        for bad in variants:
            with self.subTest(bad=bad["steps"]), self.assertRaises(repo.WorkspaceError):
                self.repo.create_game_from_knowledge("Invalid", game, bad)
        with self.assertRaises(repo.WorkspaceError):
            self.repo.create_game_from_knowledge("Invalid", "a" * 32, valid)
        self.assertEqual(self.repo.games(), [])

    def test_restore_failure_and_typed_readback_never_publish_partial_game(self):
        existing = self.repo.create_game("Existing")
        game = "123e4567e89b42d3a456426614174000"
        value = _restored_knowledge(game)
        decode = FakeStore.from_bytes

        def altered(data, ident):
            result = decode(data, ident)
            if ident == game:
                result.documents["knowledge"][1]["manual"]["records"][0]["values"]["cost"] = 2
            return result

        with patch.object(FakeStore, "from_bytes", side_effect=altered):
            with self.assertRaises(repo.WorkspaceConflict):
                self.repo.create_game_from_knowledge("Bad readback", game, value)
        self.assertEqual(self.repo.games(), [{"id": existing, "name": "Existing"}])
        self.assertFalse((self.root / repo._NAMESPACE / game).exists())
        second = "223e4567e89b42d3a456426614174000"
        with patch.object(self.repo, "_publish_game", side_effect=repo.WorkspaceConflict("synthetic")):
            with self.assertRaises(repo.WorkspaceConflict):
                self.repo.create_game_from_knowledge("Failed", second, _restored_knowledge(second))
        self.assertEqual(self.repo.games(), [{"id": existing, "name": "Existing"}])
        self.assertFalse((self.root / repo._NAMESPACE / second).exists())

    def test_restore_rechecks_registered_peer_before_publication(self):
        peer_temp = TemporaryDirectory()
        self.addCleanup(peer_temp.cleanup)
        peer = Path(peer_temp.name).resolve(strict=True)
        registered = repo.StudioRepository(self.root, registered_roots=(self.root, peer))
        game = "123e4567e89b42d3a456426614174000"
        write = repo.write_verified_exclusive

        def change_peer(path, data):
            write(path, data)
            (peer / repo._NAMESPACE).mkdir()

        with patch.object(repo, "write_verified_exclusive", side_effect=change_peer):
            with self.assertRaises(repo.WorkspaceConflict):
                registered.create_game_from_knowledge("Changed", game, _restored_knowledge(game))
        self.assertEqual(self.repo.games(), [])
        self.assertFalse((self.root / repo._NAMESPACE / game).exists())


    # OpenAI-Codex_RestoreTestsZ: An uninitialized peer must be locked before publication.
    # OpenAI-Codex_RestoreTestsZ: Generated IDs must not collide with any registered root.
    def test_blank_creation_rejects_a_peer_game_id(self):
        peer_temp = TemporaryDirectory()
        self.addCleanup(peer_temp.cleanup)
        peer = Path(peer_temp.name).resolve(strict=True)
        peer_repo = repo.StudioRepository(peer, registered_roots=(peer,))
        existing = peer_repo.create_game("Peer")
        registered = repo.StudioRepository(self.root, registered_roots=(self.root, peer))
        with patch.object(repo.uuid, "uuid4", return_value=repo.uuid.UUID(hex=existing)):
            with self.assertRaises(repo.WorkspaceConflict):
                registered.create_game("Collision")
        self.assertEqual(registered.games(), [])
        self.assertEqual(peer_repo.games(), [{"id": existing, "name": "Peer"}])

    def test_creation_rejects_a_locked_uninitialized_registered_root(self):
        import threading

        peer_temp = TemporaryDirectory()
        self.addCleanup(peer_temp.cleanup)
        peer = Path(peer_temp.name).resolve(strict=True)
        registered = repo.StudioRepository(self.root, registered_roots=(self.root, peer))
        peer_repo = repo.StudioRepository(peer, registered_roots=(peer,))
        ready, release = threading.Event(), threading.Event()
        errors = []

        def hold_peer():
            try:
                with repo._root_lock(peer, repo._directory_id(peer)):
                    ready.set()
                    if not release.wait(15):
                        errors.append("timeout")
            except Exception as error:
                errors.append(error)
                ready.set()

        thread = threading.Thread(target=hold_peer, daemon=True)
        thread.start()
        try:
            self.assertTrue(ready.wait(10))
            self.assertEqual(errors, [])
            game = "123e4567e89b42d3a456426614174000"
            with self.assertRaises(repo.WorkspaceConflict):
                registered.create_game("Blocked")
            with self.assertRaises(repo.WorkspaceConflict):
                registered.create_game_from_knowledge("Blocked", game, _restored_knowledge(game))
            with self.assertRaises(repo.WorkspaceConflict):
                peer_repo.create_game("Blocked peer")
            self.assertFalse((self.root / repo._NAMESPACE).exists())
            self.assertFalse((peer / repo._NAMESPACE).exists())
        finally:
            release.set()
            thread.join(10)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        created = registered.create_game("After release")
        self.assertEqual(registered.create_game_from_knowledge(
            "Restored", game, _restored_knowledge(game)), game)
        self.assertEqual({row["id"] for row in registered.games()}, {created, game})
        self.assertFalse((peer / repo._NAMESPACE).exists())

    def test_creation_holds_peer_lock_through_publication(self):
        import threading

        peer_temp = TemporaryDirectory()
        self.addCleanup(peer_temp.cleanup)
        peer = Path(peer_temp.name).resolve(strict=True)
        registered = repo.StudioRepository(self.root, registered_roots=(self.root, peer))
        publish = registered._publish_game

        def probe_peer():
            result = []

            def probe():
                try:
                    with repo._root_lock(peer, repo._directory_id(peer)):
                        result.append("acquired")
                except repo.WorkspaceConflict:
                    result.append("blocked")
                except Exception as error:
                    result.append(error)

            thread = threading.Thread(target=probe, daemon=True)
            thread.start()
            thread.join(10)
            self.assertFalse(thread.is_alive())
            self.assertEqual(result, ["blocked"])

        def guarded_publish(*args):
            probe_peer()
            result = publish(*args)
            probe_peer()
            return result

        with patch.object(registered, "_publish_game", side_effect=guarded_publish):
            first = registered.create_game("Created")
            game = "123e4567e89b42d3a456426614174000"
            self.assertEqual(registered.create_game_from_knowledge(
                "Restored", game, _restored_knowledge(game)), game)
        self.assertEqual({row["id"] for row in registered.games()}, {first, game})
        self.assertFalse((peer / repo._NAMESPACE).exists())

# OpenAI-Codex_RestoreTestsZ: Keep all filesystem integration checks hosted-only.
@unittest.skipUnless(_HOSTED, "Store56 integration requires the hosted test environment")
class StoreIntegrationTests(unittest.TestCase):
    def test_restored_game_has_only_session_and_knowledge_audit(self):
        import sqlite3

        with TemporaryDirectory() as raw:
            root = Path(raw).resolve(strict=True)
            repository = repo.StudioRepository(root, registered_roots=(root,))
            game = "123e4567e89b42d3a456426614174000"
            value = _restored_knowledge(game)
            self.assertEqual(repository.create_game_from_knowledge("Restored", game, value), game)
            self.assertEqual(repository.read(game, "knowledge"), (1, value))
            db = sqlite3.connect(":memory:")
            try:
                db.deserialize((root / repo._NAMESPACE / game / "learning.spdb").read_bytes())
                self.assertEqual(db.execute(
                    "SELECT seq,entity,entity_id,revision FROM changes ORDER BY seq").fetchall(),
                    [(1, "item", 1, 1), (2, "document", 1, 1)])
                self.assertEqual(db.execute("SELECT count(*) FROM samples").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT kind FROM items ORDER BY id").fetchall(), [("session",)])
            finally:
                db.close()

    def test_real_store_document_roundtrip(self):
        with TemporaryDirectory() as raw:
            root = Path(raw).resolve(strict=True)
            repository = repo.StudioRepository(root, registered_roots=(root,))
            game = repository.create_game("Synthetic game")
            self.assertEqual(repository.read(game, "knowledge"), (0, None))
            revision = repository.write(game, "knowledge", 0, {"note": "example"}, "initial")
            self.assertEqual(repository.read(game, "knowledge"), (revision, {"note": "example"}))
            self.assertEqual(repository.history(game, "knowledge")[-1]["summary"], "initial")



    def test_v2_upgrade_retains_independent_original_without_rotation(self):
        import sqlite3

        with TemporaryDirectory() as raw:
            root = Path(raw).resolve(strict=True)
            repository = repo.StudioRepository(root, registered_roots=(root,))
            game = repository.create_game("Legacy")
            directory = root / ".shadowplayer-studio" / game
            target = directory / "learning.spdb"
            db = sqlite3.connect(":memory:")
            try:
                db.deserialize(target.read_bytes())
                db.execute("PRAGMA user_version=2")
                original = db.serialize()
            finally:
                db.close()
            check = repo.LearningStore.from_bytes(original, game)
            check.close()
            target.write_bytes(original)
            self.assertEqual(repository.read(game, "knowledge"), (0, None))
            self.assertFalse((directory / repo._RECEIPT).exists())
            repository.write(game, "knowledge", 0, {"value": 1}, "upgrade")
            receipt = json.loads((directory / repo._RECEIPT).read_bytes())
            legacy = directory / receipt["v2"]["name"]
            self.assertEqual(legacy.read_bytes(), original)
            self.assertEqual(repo._store_version(target.read_bytes()), 3)
            with patch.object(repository, "_publish") as publish:
                self.assertEqual(repository.write(game, "knowledge", 1,
                                                  {"value": 1}, "unchanged"), 1)
                publish.assert_not_called()
            for revision in range(1, 5):
                repository.write(game, "knowledge", revision, {"value": revision + 1}, "change")
            self.assertEqual(legacy.read_bytes(), original)
            reopened = repo.StudioRepository(root, registered_roots=(root,))
            self.assertEqual(reopened.read(game, "knowledge"), (5, {"value": 5}))
            self.assertEqual(len([p for p in directory.iterdir()
                                  if repo._V2_NAME.fullmatch(p.name)]), 1)

if __name__ == "__main__":
    unittest.main()
