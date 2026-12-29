"""Synthetic contract tests for Studio exchange. OpenAI-Codex_exchange_compact_qa. OpenAI-Codex_StudioExchangeAC. OpenAI-Codex_DomainExchangeAE. OpenAI-Codex_ExchangeOfflineAF."""

# OpenAI-Codex_ReviewExchangeAJ
# OpenAI-Codex_TripletPipeAQ
from pathlib import Path
import os
import sqlite3
import tempfile
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from . import verify_studio_exchange as exchange


def host(system, job):
    return {
        "system": system,
        "image": "ubuntu24" if system == "Linux" else "win25-vs2026",
        "architecture": "x86_64",
        "runner_environment": "github-hosted",
        "implementation": "CPython",
        "python": "3.14.11",
        "repository": exchange.REPOSITORY,
        "run_id": "12345",
        "run_attempt": "2",
        "job": job,
        "commit": "a" * 40,
    }


class StudioExchangeTests(unittest.TestCase):
    def setUp(self):
        self.runner_temp = os.environ.get("RUNNER_TEMP")
        # Preserve synthetic fixtures for inspection; never remove user data.
        self.root = Path(tempfile.mkdtemp(prefix="shadowplayer-studio-test-")).absolute()
        self.linux = host("Linux", exchange.LINUX_EXPORT)
        self.windows = host("Windows", exchange.WINDOWS_EXCHANGE)
        self.final = host("Linux", exchange.LINUX_VERIFY)
        env = patch.dict(os.environ, {"STUDIO_EXCHANGE_SOURCE_SHA256": "c" * 64, "RUNNER_TEMP": str(self.root)})
        tracked = patch.object(exchange, "_tracked_source_digest", return_value="c" * 64)
        env.start()
        tracked.start()
        self.addCleanup(env.stop)
        self.addCleanup(tracked.stop)

    def test_hosted_identity_checks_environment_and_source_digest(self):
        environment = {
            "GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted",
            "RUNNER_OS": "Linux", "RUNNER_ARCH": "X64", "ImageOS": "ubuntu24",
            "GITHUB_REPOSITORY": exchange.REPOSITORY, "GITHUB_RUN_ID": "12345",
            "GITHUB_RUN_ATTEMPT": "2", "GITHUB_JOB": exchange.LINUX_EXPORT,
            "GITHUB_SHA": "a" * 40, "GITHUB_REF": "refs/heads/Source_Code",
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_WORKFLOW_REF": exchange.REPOSITORY + "/.github/workflows/"
                                   + exchange.WORKFLOW + "@refs/heads/Source_Code",
            "GITHUB_WORKFLOW": "Studio data exchange",
            "STUDIO_EXCHANGE_SOURCE_SHA256": "c" * 64,
        }
        with patch.dict(os.environ, environment, clear=True), \
             patch.object(exchange.platform, "system", return_value="Linux"), \
             patch.object(exchange.platform, "machine", return_value="x86_64"), \
             patch.object(exchange.platform, "python_implementation", return_value="CPython"), \
             patch.object(exchange.sys, "version_info", (3, 14, 11)), \
             patch.object(exchange.subprocess, "run", return_value=SimpleNamespace(stdout="a" * 40)):
            self.assertEqual(exchange.host_identity(), self.linux)
            for value in ("", "C" * 64, "d" * 64):
                with self.subTest(value=value), patch.dict(os.environ, {"STUDIO_EXCHANGE_SOURCE_SHA256": value}):
                    with self.assertRaises(exchange.ExchangeError):
                        exchange.host_identity()

    def test_exchange_entrypoints_reject_unverified_host(self):
        # The real identity gate must reject before any artifact access.
        first, second = self.root / "first", self.root / "second"
        with patch.dict(os.environ, {"GITHUB_ACTIONS": "false"}), \
             patch.object(exchange, "_exchange_directory", side_effect=AssertionError("unexpected access")), \
             patch.object(exchange, "build_store", side_effect=AssertionError("unexpected store")):
            for operation, args in ((exchange.export, (first,)), (exchange.verify, (first,)),
                                    (exchange.reexport, (first, second)), (exchange.roundtrip, (first, second))):
                with self.subTest(operation=operation.__name__), \
                     self.assertRaisesRegex(exchange.ExchangeError, "^GitHub-hosted Actions is required$"):
                    operation(*args)
        self.assertFalse(first.exists())
        self.assertFalse(second.exists())

    def test_tracked_digest_uses_relative_paths_and_normalizes_line_endings(self):
        source = self.root / "src/python/shadowplayer_worker/a.py"
        verifier = self.root / "tests/python/integration/verify_studio_exchange.py"
        source.parent.mkdir(parents=True)
        verifier.parent.mkdir(parents=True)
        source.write_bytes(b"value = 1\r\n")
        verifier.write_bytes(b"pass\r")
        source_name = b"src/python/shadowplayer_worker/a.py"
        verifier_name = b"tests/python/integration/verify_studio_exchange.py"
        expected = exchange.digest(source_name + b"\0value = 1\n\0"
                                   + verifier_name + b"\0pass\n\0")
        with patch.object(exchange, "SOURCE_ROOT", self.root), \
             patch.object(exchange.subprocess, "check_output",
                          return_value=verifier_name + b"\0" + source_name + b"\0"):
            # The real digest implementation is exercised with a synthetic checkout.
            self.assertEqual(StudioExchangeTests.real_tracked_digest(), expected)

    real_tracked_digest = staticmethod(exchange._tracked_source_digest)

    def test_strict_json_and_type_preservation(self):
        self.assertNotEqual(exchange.canonical(0), exchange.canonical(0.0))
        self.assertNotEqual(exchange.canonical(False), exchange.canonical(0))
        for invalid in (b'{"a":1,"a":2}', b'{"a":NaN}', b'\xff'):
            with self.subTest(invalid=invalid), self.assertRaises(exchange.ExchangeError):
                exchange.parse_json(invalid)
        with self.assertRaises(exchange.ExchangeError):
            exchange.parse_json(b"123", 2)

    def test_peer_identity_rejects_wrong_run_attempt_commit_and_job(self):
        files = {name: b"x" for name in exchange.DATA_NAMES}
        with patch.object(exchange, "source_hashes", return_value=[]):
            receipt = exchange._receipt(self.linux, files)
            exchange._validate_receipt(receipt, self.windows)
            for key, value in (("run_id", "12346"), ("run_attempt", "1"),
                               ("commit", "b" * 40), ("job", exchange.LINUX_VERIFY),
                               ("image", "self-hosted")):
                with self.subTest(key=key):
                    changed = {**receipt, "producer": {**receipt["producer"], key: value}}
                    with self.assertRaises(exchange.ExchangeError):
                        exchange._validate_receipt(changed, self.windows)
            with self.assertRaises(exchange.ExchangeError):
                exchange._validate_receipt(receipt, self.final)
            for invalid in ("d" * 64, "C" * 64, None):
                with self.subTest(tree_sha256=invalid):
                    changed = {**receipt, "source": {**receipt["source"], "tree_sha256": invalid}}
                    with self.assertRaises(exchange.ExchangeError):
                        exchange._validate_receipt(changed, self.windows)

    def test_synthetic_bidirectional_roundtrip_and_no_overwrite(self):
        first, second = self.root / "linux", self.root / "windows"
        with patch.object(exchange, "source_hashes", return_value=[]):
            with patch.object(exchange, "host_identity", return_value=self.linux):
                exchange.export(first)
                before = {p.name: p.read_bytes() for p in first.iterdir()}
                with self.assertRaises(exchange.ExchangeError):
                    exchange.export(first)
            with patch.object(exchange, "build_store", side_effect=AssertionError("fixture rebuild")), \
                 patch.object(exchange, "legacy_v2_bytes", side_effect=AssertionError("fixture migration")):
                with patch.object(exchange, "host_identity", return_value=self.windows):
                    exchange.verify(first)
                    with self.assertRaises(exchange.ExchangeError):
                        exchange.export(self.root / "old-windows-export")
                    exchange.reexport(first, second)
                    with self.assertRaises(exchange.ExchangeError):
                        exchange.reexport(first, second)
                    with self.assertRaises(exchange.ExchangeError):
                        exchange.verify(second)
                with patch.object(exchange, "host_identity", return_value=self.final):
                    exchange.roundtrip(first, second)
                    with self.assertRaises(exchange.ExchangeError):
                        exchange.verify(first)
                    with self.assertRaises(exchange.ExchangeError):
                        exchange.roundtrip(second, first)
            self.assertEqual({p.name: p.read_bytes() for p in first.iterdir()}, before)
            returned = {p.name: p.read_bytes() for p in second.iterdir()}
            self.assertEqual(set(returned), set(before))
            self.assertEqual({name: returned[name] for name in exchange.DATA_NAMES},
                             {name: before[name] for name in exchange.DATA_NAMES})
            receipt = exchange.parse_json(returned[exchange.RECEIPT])
            self.assertEqual(receipt["input_receipt_sha256"], exchange.digest(before[exchange.RECEIPT]))
            self.assertIsNone(exchange.parse_json(before[exchange.RECEIPT])["input_receipt_sha256"])
            self.assertFalse((self.root / "old-windows-export").exists())

    def test_roundtrip_rejects_wrong_parent_and_rehashed_binding(self):
        first, second = self.root / "linux", self.root / "windows"
        with patch.object(exchange, "source_hashes", return_value=[]):
            with patch.object(exchange, "host_identity", return_value=self.linux):
                exchange.export(first)
            before = {p.name: p.read_bytes() for p in first.iterdir()}
            with patch.object(exchange, "host_identity", return_value=self.windows):
                exchange.reexport(first, second)
            for key, value in (("input_receipt_sha256", "0" * 64),
                               ("input_receipt_sha256", None)):
                with self.subTest(key=key, value=value):
                    altered = self.root / ("wrong-parent" if value else "missing-parent")
                    altered.mkdir()
                    for name in exchange.DATA_NAMES:
                        exchange.write_new(altered / name, (second / name).read_bytes())
                    receipt = exchange.parse_json((second / exchange.RECEIPT).read_bytes())
                    receipt[key] = value
                    exchange.write_new(altered / exchange.RECEIPT, exchange.canonical(receipt))
                    with patch.object(exchange, "host_identity", return_value=self.final):
                        with self.assertRaises(exchange.ExchangeError):
                            exchange.roundtrip(first, altered)
            forged = self.root / "forged-binding"
            forged.mkdir()
            receipt = exchange.parse_json(before[exchange.RECEIPT])
            for name in exchange.DATA_NAMES:
                data = before[name]
                if name == "bindings.json":
                    data = data.replace(b"Synthetic sequence", b"Different sequence")
                    self.assertNotEqual(data, before[name])
                    entry = next(row for row in receipt["artifacts"] if row["name"] == name)
                    entry.update(size_bytes=len(data), sha256=exchange.digest(data))
                exchange.write_new(forged / name, data)
            exchange.write_new(forged / exchange.RECEIPT, exchange.canonical(receipt))
            with patch.object(exchange, "host_identity", return_value=self.windows), \
                 patch.object(exchange, "build_store", side_effect=AssertionError("fixture rebuild")):
                with self.assertRaises(exchange.ExchangeError):
                    exchange.reexport(forged, self.root / "rejected-output")
            self.assertFalse((self.root / "rejected-output").exists())
            self.assertEqual({p.name: p.read_bytes() for p in first.iterdir()}, before)

    def test_tampered_payload_and_rehashed_semantic_forgery_are_rejected(self):
        original = self.root / "original"
        with patch.object(exchange, "source_hashes", return_value=[]):
            with patch.object(exchange, "host_identity", return_value=self.linux):
                exchange.export(original)
            receipt = exchange.parse_json((original / exchange.RECEIPT).read_bytes())
            for rehash in (False, True):
                with self.subTest(rehash=rehash):
                    altered = self.root / ("rehash" if rehash else "tampered")
                    altered.mkdir()
                    for name in exchange.DATA_NAMES:
                        data = (original / name).read_bytes()
                        if name == "manual.json":
                            data = data.replace(b"Synthetic card", b"Different card")
                            self.assertNotEqual(data, (original / name).read_bytes())
                        exchange.write_new(altered / name, data)
                    altered_receipt = exchange.parse_json(exchange.canonical(receipt))
                    if rehash:
                        data = (altered / "manual.json").read_bytes()
                        row = next(item for item in altered_receipt["artifacts"]
                                   if item["name"] == "manual.json")
                        row.update(size_bytes=len(data), sha256=exchange.digest(data))
                    exchange.write_new(altered / exchange.RECEIPT, exchange.canonical(altered_receipt))
                    with patch.object(exchange, "host_identity", return_value=self.windows):
                        with self.assertRaises(exchange.ExchangeError):
                            exchange.verify(altered)

    # OpenAI-Codex_ReviewExchangeAJ: Exercise the app boundary without media or disk storage.
    def test_portable_review_reloads_and_reexports_without_fixture_rebuild(self):
        original = exchange._make_review()
        outer = exchange.parse_json(original)
        self.assertEqual(set(outer), {"body", "sha256"})
        self.assertEqual(outer["body"]["format"], "shadowplayer-video-v1")
        self.assertEqual(outer["body"]["game_id"], exchange.GAME)
        self.assertEqual(outer["sha256"], exchange.native_video._digest(outer["body"]))
        with patch.object(exchange, "_review_seed", side_effect=AssertionError("fixture rebuild")), \
             patch.object(exchange, "_make_review", side_effect=AssertionError("fixture export")):
            self.assertEqual(exchange._roundtrip_review(original), original)
        self.assertEqual(len(exchange.DATA_NAMES), 7)
        self.assertIn("review.spvideo", exchange.DATA_NAMES)
        self.assertEqual(len(set(exchange.DATA_NAMES) | {exchange.RECEIPT}), 8)

    # OpenAI-Codex_TripletPipeAQ: A valid re-encoded model must still preserve the reviewed link.
    def test_triplet_review_rejects_a_different_resolvable_card(self):
        book, features = exchange._triplet_fixture()
        original = exchange.VideoModel(book, features).to_bytes()
        exchange._check_triplet_model(original)
        changed = exchange.parse_json(book.to_json().encode("ascii"))
        review = next(row for row in changed["reviews"]
                      if row["proposal_id"] == "triplet-proposal-a" and row["decision"] == "correct")
        self.assertEqual(review["replacement"]["card_id"], "catalogue-z")
        review["replacement"]["card_id"] = "catalogue-a"
        altered_book = exchange.evidence.EvidenceBook.from_json(exchange.canonical(changed).decode("ascii"))
        altered = exchange.VideoModel(altered_book, features).to_bytes()
        exchange.VideoModel.from_bytes(altered, trusted_reviews=True)
        self.assertNotEqual(original, altered)
        with self.assertRaisesRegex(exchange.ExchangeError, "^triplet review differs$"):
            exchange._check_triplet_model(altered)

    def test_portable_review_requires_exact_confirmation_and_rejects_forgery(self):
        original = exchange._make_review()
        repository = exchange._ReviewRepository(exports={exchange.REVIEW_PATH: original})
        controller = exchange.native_video.NativeVideo(storage=exchange._PortableStorage())
        try:
            edits = {"transfer_path": exchange.REVIEW_PATH}
            preview = exchange._review_call(controller, repository, "reload", edits=edits)
            token = preview["confirmation"]["token"]
            denied = exchange._review_call(controller, repository, "confirm-review", value=token,
                                           edits=edits, payload={"trusted_sha256": "0" * 64})
            self.assertNotEqual(denied["status_code"], "saved")
            self.assertEqual(repository.read(exchange.GAME, "video"), (0, None))
            self.assertEqual(repository.read_import(exchange.REVIEW_PATH), original)
        finally:
            controller.close()
        for damage in ("checksum", "model", "game", "sync"):
            with self.subTest(damage=damage):
                outer = exchange.parse_json(original)
                if damage == "checksum":
                    outer["sha256"] = "0" * 64
                else:
                    if damage == "model":
                        outer["body"]["model_sha256"] = "0" * 64
                    elif damage == "game":
                        outer["body"]["game_id"] = exchange.OTHER_GAME
                    else:
                        outer["body"]["state"]["sync"][0]["target_ms"] += 1
                    outer["sha256"] = exchange.native_video._digest(outer["body"])
                forged = exchange.native_video._canonical(outer)
                with self.assertRaises(exchange.ExchangeError):
                    exchange._roundtrip_review(forged)
                self.assertEqual(exchange.digest(original), exchange.digest(repository.read_import(exchange.REVIEW_PATH)))

    def test_cross_source_replay_and_ordered_bindings(self):
        documents = exchange.document_fixtures()
        library = exchange.bindings.BindingLibrary.from_json(documents["bindings.json"].decode("utf-8"))
        self.assertEqual(library, exchange._binding_fixture())
        self.assertEqual(library.games[0].profiles[1].bindings[0].id, exchange.SEQUENCE_BINDING)
        self.assertEqual(library.games[1].profiles, ())
        model = exchange.VideoModel.from_bytes(documents["model.spvideo"], trusted_reviews=True)
        prediction = model.predict_other_sources(exchange.CROSS_TARGET)
        self.assertEqual((prediction.status, prediction.label, prediction.sources, prediction.offset_ms),
                         ("predicted", (exchange.SEQUENCE_BINDING, None, None), 2, 12))
        with self.assertRaisesRegex(ValueError, "^unknown_evidence$"):
            model.predict_other_sources("not-present")
        book, features = exchange._cross_source_fixture()
        self.assertNotIn(exchange.CROSS_TARGET, {truth.evidence_id for truth in book.confirmed_truths()})
        one_source = exchange.VideoModel(book, tuple(f for f in features if f.clip_id != "cross-clip-b"))
        replay = exchange.VideoModel.from_bytes(one_source.to_bytes(), trusted_reviews=True)
        prediction = replay.predict_other_sources(exchange.CROSS_TARGET)
        self.assertEqual((prediction.status, prediction.label, prediction.sources, prediction.offset_ms),
                         ("insufficient", None, 1, None))
        exchange._check_cross_source_model(documents["model.spvideo"])


    # OpenAI-Codex_DomainExchangeAE: Validate real domain histories and hosted file migration.
    def test_knowledge_domain_identity_and_history(self):
        database = exchange.build_store()
        try:
            revision, value = database.read_document("knowledge")
            self.assertEqual(revision, 34)
            exchange._check_knowledge(value, revision)
            with self.assertRaises(ValueError):
                exchange.app_knowledge._domain(exchange.OTHER_GAME, value)
            for damage in ("game", "binding", "outer-step", "nested-history", "typed-value"):
                with self.subTest(damage=damage):
                    bad = exchange.parse_json(exchange.canonical(value))
                    if damage == "game":
                        bad["catalogue"]["game_id"] = exchange.OTHER_GAME
                    elif damage == "binding":
                        bad["bindings"]["games"][0]["game_id"] = exchange.OTHER_GAME
                    elif damage == "outer-step":
                        bad["steps"][32]["number"] = 32
                    elif damage == "nested-history":
                        step = bad["manual"]["steps"][-1]
                        self.assertEqual((step["subject"], step["before"]["version"], step["after"]["version"]),
                                         ("card-alpha", 33, 34))
                        step["before"]["version"] += 1
                    else:
                        bad["manual"]["records"][0]["values"]["tier"] = True
                    with self.assertRaises(ValueError):
                        exchange.app_knowledge._domain(exchange.GAME, bad)
            exchange._check_knowledge(database.read_document_revision("knowledge", 33), 33)
        finally:
            database.close()

    @unittest.skipUnless(os.environ.get("GITHUB_ACTIONS") == "true"
                         and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
                         "hosted migration evidence is required")
    def test_hosted_compact_migration_preserves_complete_domain(self):
        # This is a synthetic migration, not a hosted exchange receipt. Avoid
        # platform.uname/gethostname under the workflow's offline audit hook.
        self.assertIn(sys.platform, ("linux", "win32"))
        self.assertEqual(os.environ.get("RUNNER_OS"), "Linux" if sys.platform == "linux" else "Windows")
        self.assertEqual(os.environ.get("RUNNER_ARCH"), "X64")
        self.assertTrue(self.runner_temp)
        self.assertTrue(Path(self.runner_temp).is_absolute())
        with patch.dict(os.environ, {"RUNNER_TEMP": self.runner_temp}):
            scratch = exchange._scratch()
            source, backup, destination = (scratch / name for name in
                                           ("source-v2.sqlite3", "backup-v2.sqlite3", "new-v3.sqlite3"))
            database = exchange.build_store()
            try:
                original = exchange.legacy_v2_bytes(database)
                histories = {domain: database.document_history(domain) for domain in ("knowledge", "video")}
                items, samples = database.list_items(), database.samples()
            finally:
                database.close()
            exchange._check_database(original, 2)
            exchange.write_new(source, original)
            result = exchange.store.migrate_compact_file(source, backup, destination, exchange.GAME)
            self.assertEqual(exchange.read_file(source, exchange.MAX_FILE), original)
            self.assertEqual(exchange.read_file(backup, exchange.MAX_FILE), original)
            converted = exchange.read_file(destination, exchange.MAX_FILE)
            self.assertEqual(result, exchange.digest(converted))
            exchange._check_database(converted, 3)
            restored = exchange.store.LearningStore.from_bytes(converted, exchange.GAME)
            try:
                exchange._check_store(restored)
                self.assertEqual(restored.list_items(), items)
                self.assertEqual(restored.samples(), samples)
                for domain, history in histories.items():
                    self.assertEqual(exchange.canonical(restored.document_history(domain)),
                                     exchange.canonical(history))
                    for row in history:
                        self.assertEqual(exchange.canonical(restored.read_document_revision(domain, row["revision"])),
                                         exchange.canonical(row["value"]))
                # Keep manual data unpromoted. A separate, explicitly reviewed synthetic
                # observation exercises preservation of a nonempty sample table as well.
                observation = restored.add("observation", {"frame": 2}, session_id=1, origin="observed")
                review = restored.sample_source(observation)
                restored.confirm_sample(observation, expected_revision=1, source_sha256=review["sha256"],
                                        reviewer="synthetic-reviewer", confirmed=True)
                samples = restored.samples()
                self.assertEqual(samples, ((1, observation, 1, {"frame": 2}),))
                sampled_v2 = exchange.legacy_v2_bytes(restored)
                expected_items = restored.list_items()
                expected_history = {domain: restored.document_history(domain) for domain in histories}
                source2, backup2, destination2 = (scratch / name for name in
                                                ("sampled-v2.sqlite3", "sampled-backup.sqlite3", "sampled-v3.sqlite3"))
                exchange._check_sqlite_profile(sampled_v2, 2)
                exchange.write_new(source2, sampled_v2)
                sampled_hash = exchange.store.migrate_compact_file(source2, backup2, destination2, exchange.GAME)
                self.assertEqual(exchange.read_file(source2, exchange.MAX_FILE), sampled_v2)
                self.assertEqual(exchange.read_file(backup2, exchange.MAX_FILE), sampled_v2)
                sampled_v3 = exchange.read_file(destination2, exchange.MAX_FILE)
                self.assertEqual(sampled_hash, exchange.digest(sampled_v3))
                exchange._check_sqlite_profile(sampled_v3, 3)
                sampled = exchange.store.LearningStore.from_bytes(sampled_v3, exchange.GAME)
                try:
                    self.assertEqual(sampled.list_items(), expected_items)
                    self.assertEqual(sampled.samples(), samples)
                    self.assertEqual(sampled.sample_source(observation), review)
                    for domain, history in expected_history.items():
                        self.assertEqual(exchange.canonical(sampled.document_history(domain)),
                                         exchange.canonical(history))
                    exchange._check_knowledge(sampled.read_document("knowledge")[1], 34)
                finally:
                    sampled.close()
            finally:
                restored.close()

    def test_v2_and_v3_profiles_and_historical_reload(self):
        database = exchange.build_store()
        try:
            compact = database.to_bytes()
            legacy = exchange.legacy_v2_bytes(database)
        finally:
            database.close()
        for data, version in ((legacy, 2), (compact, 3)):
            with self.subTest(version=version):
                exchange._check_database(data, version)
                with self.assertRaises(exchange.ExchangeError):
                    exchange._check_database(data, 5 - version)
                restored = exchange.store.LearningStore.from_bytes(data, exchange.GAME)
                try:
                    self.assertEqual(restored.to_bytes(), data)
                    self.assertEqual(restored.read_document("knowledge")[0], 34)
                    video_history = restored.document_history("video")
                    self.assertEqual(tuple(row["revision"] for row in video_history), (1, 2))
                    for row in video_history:
                        exchange._check_cross_source_model(exchange.canonical(row["value"]),
                                                           revised=row["revision"] == 2)
                    if version == 3:
                        expected = exchange.compact_documents()["knowledge"]
                        for revision in (1, 2, 32, 33, 34):
                            self.assertEqual(restored.read_document_revision("knowledge", revision),
                                             expected[revision - 1])
                    else:
                        # Editing the in-memory copy upgrades it without changing the v2 input.
                        first = restored.document_history("knowledge")[0]["value"]
                        self.assertEqual(restored.write_document("knowledge", 34, first, "Copy edit"), 35)
                        exchange._check_sqlite_profile(restored.to_bytes(), 3)
                        exchange._check_sqlite_profile(legacy, 2)
                finally:
                    restored.close()

    def test_database_corruption_and_relabeling_are_rejected(self):
        database = exchange.build_store()
        try:
            compact = database.to_bytes()
            legacy = exchange.legacy_v2_bytes(database)
        finally:
            database.close()
        for data, version in ((legacy, 2), (compact, 3)):
            with self.subTest(version=version, damage="truncated"):
                with self.assertRaises(ValueError):
                    exchange._check_database(data[:100], version)
            db = sqlite3.connect(":memory:")
            try:
                db.deserialize(data)
                db.execute(f"PRAGMA user_version={5 - version}")
                relabeled = db.serialize()
                with self.assertRaises(ValueError):
                    exchange._check_database(relabeled, 5 - version)
            finally:
                db.close()
        db = sqlite3.connect(":memory:")
        try:
            db.deserialize(compact)
            row = db.execute("SELECT seq,after_value FROM changes WHERE entity='document' "
                             "AND entity_id=1 AND revision=33").fetchone()
            entry = exchange.parse_json(row[1].encode("utf-8"))
            entry["sha256"] = "0" * 64
            db.execute("UPDATE changes SET after_value=? WHERE seq=?",
                       (exchange._store_json(entry), row[0]))
            db.commit()
            damaged = db.serialize()
            with self.assertRaises(ValueError):
                exchange._check_database(damaged, 3)
        finally:
            db.close()
        db = sqlite3.connect(":memory:")
        try:
            db.deserialize(legacy)
            db.execute("UPDATE changes SET before_value='{}' WHERE entity='document' "
                       "AND entity_id=1 AND revision=2")
            db.commit()
            with self.assertRaises(ValueError):
                exchange._check_database(db.serialize(), 2)
        finally:
            db.close()
        db = sqlite3.connect(":memory:")
        try:
            db.deserialize(compact)
            row = db.execute("SELECT seq,after_value FROM changes WHERE entity='document' "
                             "AND entity_id=1 AND revision=2").fetchone()
            entry = exchange.parse_json(row[1].encode("utf-8"))
            self.assertIn("splice", entry)
            entry["splice"] = [0, 0, "invalid"]
            db.execute("UPDATE changes SET after_value=? WHERE seq=?",
                       (exchange._store_json(entry), row[0]))
            db.commit()
            with self.assertRaises(ValueError):
                exchange._check_database(db.serialize(), 3)
        finally:
            db.close()

    def test_rehashed_swapped_databases_and_invalid_receipt_versions(self):
        original = self.root / "original"
        with patch.object(exchange, "source_hashes", return_value=[]):
            with patch.object(exchange, "host_identity", return_value=self.linux):
                exchange.export(original)
            receipt = exchange.parse_json((original / exchange.RECEIPT).read_bytes())
            self.assertEqual({p.name for p in original.iterdir()},
                             set(exchange.DATA_NAMES) | {exchange.RECEIPT})
            for versions in ({"studio-v2.sqlite3": 3, "studio-v3.sqlite3": 2},
                             {"studio-v2.sqlite3": True, "studio-v3.sqlite3": 3}):
                with self.subTest(versions=versions), self.assertRaises(exchange.ExchangeError):
                    exchange._validate_receipt({**receipt, "database_versions": versions}, self.windows)
            altered = self.root / "swapped"
            altered.mkdir()
            for name in exchange.DATA_NAMES:
                source = {"studio-v2.sqlite3": "studio-v3.sqlite3",
                          "studio-v3.sqlite3": "studio-v2.sqlite3"}.get(name, name)
                exchange.write_new(altered / name, (original / source).read_bytes())
            for entry in receipt["artifacts"]:
                data = (altered / entry["name"]).read_bytes()
                entry.update(size_bytes=len(data), sha256=exchange.digest(data))
            exchange.write_new(altered / exchange.RECEIPT, exchange.canonical(receipt))
            with patch.object(exchange, "host_identity", return_value=self.windows):
                with self.assertRaises(exchange.ExchangeError):
                    exchange.verify(altered)

    def test_extra_entries_and_untrusted_model_are_rejected(self):
        directory = self.root / "extra"
        with patch.object(exchange, "source_hashes", return_value=[]):
            with patch.object(exchange, "host_identity", return_value=self.linux):
                exchange.export(directory)
            exchange.write_new(directory / "unexpected.json", b"{}")
            with patch.object(exchange, "host_identity", return_value=self.windows):
                with self.assertRaises(exchange.ExchangeError):
                    exchange.verify(directory)
        documents = exchange.document_fixtures()
        with self.assertRaises(ValueError):
            exchange.VideoModel.from_bytes(documents["model.spvideo"], trusted_reviews=False)


if __name__ == "__main__":
    unittest.main()
