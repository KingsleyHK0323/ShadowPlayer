"""Verify synthetic Studio interchange between hosted Windows and Linux jobs.

OpenAI-Codex_exchange_compact_qa
"""

from __future__ import annotations

from dataclasses import replace
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile


SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE_ROOT / "src" / "python"))

from shadowplayer_worker.learning.video_learning import FeatureEvidence, Frame, VideoModel
from shadowplayer_worker.workspace import game_bindings as bindings
from shadowplayer_worker.workspace import game_knowledge as knowledge
from shadowplayer_worker.workspace import learning_store_v2 as store
from shadowplayer_worker.workspace import learning_workspace_store as legacy
from shadowplayer_worker.workspace import video_evidence as evidence


REPOSITORY = "KingsleyHK0323/ShadowPlayer"
WORKFLOW = "studio-exchange.yml"
PYTHON_VERSION = "3.14.11"
SCHEMA = "shadowplayer-studio-exchange/2"
MAX_FILE = 32 * 1024 * 1024
MAX_JSON = 8 * 1024 * 1024
MAX_RECEIPT = 64 * 1024
DATA_NAMES = ("bindings.json", "evidence.json", "manual.json", "model.spvideo",
              "studio-v2.sqlite3", "studio-v3.sqlite3")
DATABASE_VERSIONS = {"studio-v2.sqlite3": 2, "studio-v3.sqlite3": 3}
RECEIPT = "receipt.json"
LINUX_EXPORT = "studio_export_linux"
WINDOWS_EXCHANGE = "studio_exchange_windows"
LINUX_VERIFY = "studio_verify_linux"
SOURCE_PATHS = (
    "src/python/shadowplayer_worker/learning/video_learning.py",
    "src/python/shadowplayer_worker/privacy/linux_storage.py",
    "src/python/shadowplayer_worker/privacy/verified_storage.py",
    "src/python/shadowplayer_worker/workspace/exclusive_move.py",
    "src/python/shadowplayer_worker/workspace/game_bindings.py",
    "src/python/shadowplayer_worker/workspace/game_knowledge.py",
    "src/python/shadowplayer_worker/workspace/learning_store_v2.py",
    "src/python/shadowplayer_worker/workspace/learning_workspace.py",
    "src/python/shadowplayer_worker/workspace/learning_workspace_drop.py",
    "src/python/shadowplayer_worker/workspace/learning_workspace_store.py",
    "src/python/shadowplayer_worker/workspace/studio_repository.py",
    "src/python/shadowplayer_worker/workspace/video_evidence.py",
    "tests/python/integration/verify_studio_exchange.py",
    "tests/python/integration/test_verify_studio_exchange.py",
)
HASH_ALGORITHM = "sha256-utf8-lf-normalized-v1"
GAME = "11111111111111111111111111111111"
OTHER_GAME = "22222222222222222222222222222222"
BINDING = "00000000000000000000000000000001"


class ExchangeError(ValueError):
    """The exchange does not meet the fixed hosted contract."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ExchangeError(message)


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def canonical(value) -> bytes:
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("ascii")


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def _constant(_value):
    raise ExchangeError("non-finite JSON number")


def parse_json(data: bytes, limit: int = MAX_JSON):
    require(type(data) is bytes and 0 < len(data) <= limit, "JSON size outside bounds")
    try:
        return json.loads(data.decode("utf-8", "strict"), object_pairs_hook=_pairs,
                          parse_constant=_constant)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ExchangeError("invalid UTF-8 JSON") from error


def _local_path(path: Path) -> Path:
    path = Path(path).absolute()
    require(".." not in path.parts and not str(path).startswith(("//", "\\\\")),
            "a local path without parent traversal is required")
    return path


def _plain_directory(path: Path) -> None:
    for part in (path, *path.parents):
        info = part.lstat()
        require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                "directory contains a link or reparse point")


def read_file(path: Path, limit: int, *, allow_empty: bool = False) -> bytes:
    path = _local_path(path)
    _plain_directory(path.parent)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and not getattr(before, "st_file_attributes", 0) & 0x400
            and before.st_nlink == 1 and (0 if allow_empty else 1) <= before.st_size <= limit,
            "expected a bounded ordinary file")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        data = stream.read(limit + 1)
    after = path.lstat()
    stamp = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink)
    require(stamp(before) == stamp(opened) == stamp(after) and len(data) == before.st_size,
            "file changed while reading")
    return data


def write_new(path: Path, data: bytes) -> None:
    path = _local_path(path)
    _plain_directory(path.parent)
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    require(read_file(path, MAX_FILE) == data, "exclusive write verification failed")


def source_hashes() -> list[dict]:
    result = []
    for relative in SOURCE_PATHS:
        data = read_file(SOURCE_ROOT.joinpath(*relative.split("/")), MAX_JSON)
        try:
            text = data.decode("utf-8", "strict").replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeError as error:
            raise ExchangeError("source is not UTF-8") from error
        result.append({"path": relative, "sha256": digest(text.encode("utf-8"))})
    return result


def _tracked_source_digest() -> str:
    """Match the workflow's sorted tracked-path and LF-normalized byte framing."""
    verifier = b"tests/python/integration/verify_studio_exchange.py"
    try:
        listed = subprocess.check_output(
            ["git", "ls-files", "-z", "--", "src/python/shadowplayer_worker",
             verifier.decode("ascii")],
            cwd=SOURCE_ROOT, timeout=15, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
        ).split(b"\0")
    except (OSError, subprocess.SubprocessError) as error:
        raise ExchangeError("cannot enumerate tracked source") from error
    paths = sorted(path for path in listed if path.endswith(b".py"))
    require(verifier in paths and len(paths) >= 2 and len(paths) == len(set(paths)),
            "invalid tracked source list")
    tree = sha256()
    for raw in paths:
        require(raw == verifier or raw.startswith(b"src/python/shadowplayer_worker/"),
                "unexpected tracked source path")
        try:
            relative = raw.decode("utf-8", "strict")
        except UnicodeError as error:
            raise ExchangeError("invalid tracked source path") from error
        require("\\" not in relative and all(part not in ("", ".", "..") for part in relative.split("/")),
                "unsafe tracked source path")
        data = read_file(SOURCE_ROOT.joinpath(*relative.split("/")), MAX_JSON, allow_empty=True)
        data = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        require(b"\0" not in data, "invalid tracked source content")
        tree.update(raw + b"\0" + data + b"\0")
    return tree.hexdigest()


def verified_source_digest() -> str:
    expected = os.environ.get("STUDIO_EXCHANGE_SOURCE_SHA256", "")
    require(re.fullmatch(r"[0-9a-f]{64}", expected) is not None,
            "the workflow source digest is missing or malformed")
    require(_tracked_source_digest() == expected, "the workflow source digest differs")
    return expected


def host_identity() -> dict:
    require(os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
            "GitHub-hosted Actions is required")
    system = platform.system()
    image = os.environ.get("ImageOS", "")
    require(system in ("Linux", "Windows") and os.environ.get("RUNNER_OS") == system
            and os.environ.get("RUNNER_ARCH", "").casefold() == "x64"
            and platform.machine().casefold() in ("amd64", "x86_64", "x64")
            and image in ({"ubuntu24"} if system == "Linux" else {"win25", "win25-vs2026"}),
            "the hosted runner image or architecture is incorrect")
    version = ".".join(str(value) for value in sys.version_info[:3])
    require(platform.python_implementation() == "CPython" and version == PYTHON_VERSION,
            "the hosted Python version is incorrect")
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    run = os.environ.get("GITHUB_RUN_ID", "")
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    job = os.environ.get("GITHUB_JOB", "")
    commit = os.environ.get("GITHUB_SHA", "")
    ref = os.environ.get("GITHUB_WORKFLOW_REF", "")
    require(repository == REPOSITORY and re.fullmatch(r"[1-9][0-9]*", run) is not None
            and re.fullmatch(r"[1-9][0-9]*", attempt) is not None
            and re.fullmatch(r"[0-9a-f]{40}", commit) is not None
            and ref == f"{REPOSITORY}/.github/workflows/{WORKFLOW}@refs/heads/Source_Code"
            and os.environ.get("GITHUB_REF") == "refs/heads/Source_Code"
            and os.environ.get("GITHUB_EVENT_NAME") == "push"
            and bool(os.environ.get("GITHUB_WORKFLOW")),
            "the GitHub workflow identity is incomplete")
    require(job in ({LINUX_EXPORT, LINUX_VERIFY} if system == "Linux" else {WINDOWS_EXCHANGE}),
            "unexpected workflow job")
    try:
        result = subprocess.run(
            ["git", "-C", str(SOURCE_ROOT), "rev-parse", "HEAD"], check=True,
            capture_output=True, text=True, encoding="ascii", timeout=15,
            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ExchangeError("cannot establish checkout identity") from error
    require(result.stdout.strip() == commit, "checkout HEAD differs from GITHUB_SHA")
    verified_source_digest()
    return {"system": system, "image": image, "architecture": "x86_64",
            "runner_environment": "github-hosted", "implementation": "CPython",
            "python": version, "repository": repository, "run_id": run,
            "run_attempt": attempt, "job": job, "commit": commit}


def _video_fixture():
    scope = evidence.AuthorizedScope("scope-alpha", "clip-alpha", "authorization-alpha",
                                     0, 1000, (0, 0, 64, 64))
    book = evidence.EvidenceBook()
    book.add_scope(scope)
    features = []
    clip_hash = digest(b"synthetic clip identity, no video file")
    for index, at_ms in enumerate((100, 200), 1):
        ident = f"evidence-{index}"
        link = evidence.InputLink(BINDING, None, at_ms)
        book.add_evidence(evidence.Evidence(ident, scope.id, at_ms, at_ms + 20, (link,)))
        proposal = evidence.Proposal(f"proposal-{index}", ident, "synthetic-model", link)
        book.add_proposal(proposal)
        book.review(proposal.id, "synthetic-reviewer", "confirm", 500 + index)
        frame = Frame(at_ms, (80,) * 64, 100, 2, 0)
        features.append(FeatureEvidence(ident, scope.clip_id, clip_hash, scope.id, (), frame))
    return book, scope, tuple(features)


def document_fixtures() -> dict[str, bytes]:
    manual = knowledge.GameKnowledge(GAME)
    require(manual.set_fields((knowledge.FieldSpec("tier", "integer"),), confirmed=True),
            "manual field fixture failed")
    require(manual.create_record("card-alpha", {"name": "Synthetic card", "tier": 2},
                                 confirmed=True), "manual record fixture failed")
    control = bindings.Control("keyboard", "A")
    stroke = bindings.Stroke((control,), 100)
    binding = bindings.Binding(BINDING, "Synthetic action", (stroke,))
    profile_id = "00000000000000000000000000000002"
    profile = bindings.Profile(profile_id, "Synthetic profile", (binding,))
    game = bindings.GameBindings(GAME, (profile,), profile_id)
    other = bindings.GameBindings(OTHER_GAME)
    library = bindings.BindingLibrary((game, other))
    book, _scope, features = _video_fixture()
    return {
        "manual.json": manual.to_json().encode("utf-8"),
        "bindings.json": library.to_json().encode("utf-8"),
        "evidence.json": book.to_json().encode("utf-8"),
        "model.spvideo": VideoModel(book, features).to_bytes(),
    }


def studio_documents() -> dict[str, tuple[dict, dict]]:
    """Build two real, deterministic revisions for each manual document domain."""
    documents = document_fixtures()
    first = parse_json(documents["manual.json"])
    manual = knowledge.GameKnowledge.from_dict(first)
    require(manual.edit_record("card-alpha", {"name": "Synthetic card", "tier": 3},
                               expected_version=1, confirmed=True), "manual revision failed")
    book, _scope, features = _video_fixture()
    revised = tuple(replace(feature, frame=replace(feature.frame, change_milli=110))
                    for feature in features)
    return {
        "knowledge": (first, manual.to_dict()),
        "video": (parse_json(documents["model.spvideo"]),
                  parse_json(VideoModel(book, revised).to_bytes())),
    }


@lru_cache(maxsize=1)
def compact_documents() -> dict[str, tuple[dict, ...]]:
    """Create real knowledge edits across the v3 checkpoint boundary."""
    documents = studio_documents()
    first, _second = documents["knowledge"]
    manual = knowledge.GameKnowledge.from_dict(first)
    revisions = [first]
    for revision in range(2, 35):
        require(manual.edit_record("card-alpha", {"name": "Synthetic card", "tier": revision + 1},
                                   expected_version=revision - 1, confirmed=True),
                "synthetic knowledge edit failed")
        revisions.append(manual.to_dict())
    return {"knowledge": tuple(revisions), "video": documents["video"]}


def _scratch() -> Path:
    # Keep synthetic scratch data for inspection on the hosted runner.
    return _local_path(Path(tempfile.mkdtemp(prefix="shadowplayer-studio-qa-")))


def build_store() -> store.LearningStore:
    scratch = _scratch()
    source = scratch / "legacy.sqlite3"
    backup = scratch / "legacy-backup.sqlite3"
    destination = scratch / "migrated.sqlite3"
    document = legacy.create_database(scratch, source)
    document = legacy.insert_record(document, label="Synthetic legacy", kind="annotation",
                                    payload={"action": 0.0, "session": "legacy-session"})
    original = read_file(source, legacy.MAX_DATABASE_BYTES)
    migrated_sha = store.migrate_file(source, backup, destination, GAME)
    require(read_file(source, legacy.MAX_DATABASE_BYTES) == original
            and read_file(backup, legacy.MAX_DATABASE_BYTES) == original,
            "migration changed the original or failed to preserve its backup")
    migrated = read_file(destination, MAX_FILE)
    require(digest(migrated) == migrated_sha, "migration output digest differs")
    result = store.LearningStore.from_bytes(migrated, GAME)
    try:
        session = result.add("session", {"name": "synthetic-session"})
        observation = result.add("observation", {"frame": 1}, session_id=session)
        action = result.add("action", {"value": 0.0}, session_id=session,
                            parent_id=observation, ordinal=0)
        result.add("annotation", {"label": "neutral", "reviewed": True},
                   session_id=session, parent_id=action)
        for domain, versions in compact_documents().items():
            for revision, value in enumerate(versions, 1):
                require(result.write_document(domain, revision - 1, value, "Synthetic revision") == revision,
                        "manual document revision failed")
            history = result.document_history(domain)
            require(result.write_document(domain, revision, value, "No change") == revision
                    and result.document_history(domain) == history,
                    "unchanged document created a revision")
        _check_store(result)
        return result
    except BaseException:
        result.close()
        raise


def _check_store(database: store.LearningStore) -> None:
    require(database.game_id == GAME, "wrong game identity")
    rows = database.list_items()
    require(canonical(rows) == canonical((
        {"id": 1, "kind": "session", "session_id": None, "parent_id": None,
         "ordinal": None, "payload": {"name": "synthetic-session"}, "revision": 1, "origin": "manual"},
        {"id": 2, "kind": "observation", "session_id": 1, "parent_id": None,
         "ordinal": None, "payload": {"frame": 1}, "revision": 1, "origin": "manual"},
        {"id": 3, "kind": "action", "session_id": 1, "parent_id": 2,
         "ordinal": 0, "payload": {"value": 0.0}, "revision": 1, "origin": "manual"},
        {"id": 4, "kind": "annotation", "session_id": 1, "parent_id": 3,
         "ordinal": None, "payload": {"label": "neutral", "reviewed": True}, "revision": 1,
         "origin": "manual"},
    )), "session, action or annotation changed")
    require(len(database.list_items(session_id=1)) == 3 and not database.samples(),
            "manual records were promoted to training or session isolation failed")
    records = parse_json(database.export_records(format="json"))
    require(canonical(records) == canonical([{
        "$schema": legacy.DATABASE_RECORD_ENVELOPE, "label": "Synthetic legacy",
        "kind": "annotation", "payload": {"action": 0.0, "session": "legacy-session"},
    }]), "legacy records changed during migration")
    for domain, versions in compact_documents().items():
        revision, value = database.read_document(domain)
        history = database.document_history(domain)
        require(revision == len(versions) and canonical(value) == canonical(versions[-1])
                and len(history) == len(versions)
                and all(row["revision"] == index and canonical(row["value"]) == canonical(versions[index - 1])
                        for index, row in enumerate(history, 1)),
                "manual document or history changed")
    require(knowledge.GameKnowledge.from_dict(database.read_document("knowledge")[1]).get("card-alpha").version == 34,
            "stored knowledge could not be reloaded")
    stored_video = VideoModel.from_bytes(canonical(database.read_document("video")[1]), trusted_reviews=True)
    _book, scope, _features = _video_fixture()
    require(stored_video.predict(Frame(300, (80,) * 64, 110, 2, 0), scope, ()).status == "predicted",
            "stored video model could not be reloaded")


def _check_documents(files: dict[str, bytes]) -> None:
    expected = document_fixtures()
    for name, data in expected.items():
        require(files[name] == data, f"unexpected synthetic document: {name}")
    manual = knowledge.GameKnowledge.from_json(files["manual.json"].decode("utf-8"))
    require(manual.game_id == GAME and manual.get("card-alpha").values ==
            {"name": "Synthetic card", "tier": 2}, "manual knowledge reload differs")
    other = knowledge.GameKnowledge(OTHER_GAME)
    require(other.get("card-alpha") is None and not other.search(), "manual games are not isolated")
    library = bindings.BindingLibrary.from_json(files["bindings.json"].decode("utf-8"))
    require(len(library.games) == 2 and library.games[0].game_id == GAME
            and library.games[0].profiles[0].bindings[0].id == BINDING
            and library.games[1].game_id == OTHER_GAME and not library.games[1].profiles,
            "binding profile reload differs or games overlap")
    book = evidence.EvidenceBook.from_json(files["evidence.json"].decode("utf-8"))
    require(len(book.confirmed_truths()) == 2, "reviewed evidence was not restored")
    model = VideoModel.from_bytes(files["model.spvideo"], trusted_reviews=True)
    _fixture_book, scope, _features = _video_fixture()
    frame = Frame(300, (80,) * 64, 100, 2, 0)
    prediction = model.predict(frame, scope, ())
    require(prediction.status == "predicted" and prediction.label == (BINDING, None, None)
            and prediction.support == 2, "reviewed local model prediction changed")
    require(model.predict(Frame(300, (255,) * 64, 100, 2, 0), scope, ()).status == "unfamiliar",
            "unfamiliar synthetic frame did not abstain")
    try:
        VideoModel.from_bytes(files["model.spvideo"], trusted_reviews=False)
    except ValueError:
        pass
    else:
        raise ExchangeError("untrusted reviews were accepted")


# Exact SQL from the public Q v2 store. Keep this fixture independent of the
# current store's schema builder so a schema change cannot silently redefine v2.
_Q_SCHEMA = (
    "CREATE TABLE metadata (key TEXT PRIMARY KEY CHECK (key = 'next_id'), "
    "value INTEGER NOT NULL CHECK (value > 0)) WITHOUT ROWID",
    "CREATE TABLE records (id INTEGER PRIMARY KEY CHECK (id > 0), "
    "label TEXT NOT NULL CHECK (length(label) BETWEEN 1 AND 200), "
    "kind TEXT NOT NULL CHECK (length(kind) BETWEEN 1 AND 80), payload TEXT NOT NULL)",
    "CREATE TABLE store_info (singleton INTEGER PRIMARY KEY CHECK (singleton = 1), "
    "game_id TEXT NOT NULL)",
    "CREATE TABLE items (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, "
    "session_id INTEGER REFERENCES items(id), parent_id INTEGER REFERENCES items(id), "
    "ordinal INTEGER, payload TEXT NOT NULL, revision INTEGER NOT NULL CHECK (revision > 0), "
    "origin TEXT NOT NULL)",
    "CREATE UNIQUE INDEX action_order ON items(parent_id, ordinal) WHERE kind = 'action'",
    "CREATE TABLE samples (id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES items(id), "
    "source_revision INTEGER NOT NULL, payload TEXT NOT NULL, source_sha256 TEXT NOT NULL, "
    "reviewer TEXT NOT NULL, UNIQUE(source_id, source_revision))",
    "CREATE TABLE user_documents (domain TEXT PRIMARY KEY, revision INTEGER NOT NULL, "
    "summary TEXT NOT NULL, value TEXT NOT NULL) WITHOUT ROWID",
    "CREATE TABLE changes (seq INTEGER PRIMARY KEY, entity TEXT NOT NULL, "
    "entity_id INTEGER NOT NULL, revision INTEGER NOT NULL, before_value TEXT, "
    "after_value TEXT NOT NULL, UNIQUE(entity, entity_id, revision))",
)


def _store_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _schema_rows(db):
    return tuple(db.execute("SELECT type,name,sql FROM sqlite_master "
                            "WHERE sql IS NOT NULL ORDER BY type,name"))


def legacy_v2_bytes(database: store.LearningStore) -> bytes:
    """Build the exact Q v2 schema and expand document audit rows in memory."""
    source = sqlite3.connect(":memory:")
    target = sqlite3.connect(":memory:")
    try:
        source.deserialize(database.to_bytes())
        target.execute("PRAGMA application_id=0x53505753")
        target.execute("PRAGMA user_version=2")
        for sql in _Q_SCHEMA:
            target.execute(sql)
        require(_schema_rows(source) == _schema_rows(target), "Q schema differs from current schema")
        histories = {}
        for domain, ident in (("knowledge", 1), ("video", 2)):
            previous = None
            for row in database.document_history(domain):
                full = _store_json({"domain": domain, "revision": row["revision"],
                                    "summary": row["summary"], "value": row["value"]})
                histories[ident, row["revision"]] = previous, full
                previous = full
        for table in ("metadata", "records", "store_info", "items", "samples", "user_documents", "changes"):
            for row in source.execute(f"SELECT * FROM {table}"):
                if table == "changes" and row[1] == "document":
                    seq, entity, ident, revision, _before, _after = row
                    before, after = histories[ident, revision]
                    row = (seq, entity, ident, revision, before, after)
                placeholders = ",".join("?" for _ in row)
                target.execute(f"INSERT INTO {table} VALUES ({placeholders})", row)
        target.commit()
        return target.serialize()
    finally:
        source.close()
        target.close()


def _check_sqlite_profile(data: bytes, version: int) -> None:
    """Check the declared format, Q schema, and actual v3 checkpoint/splice evidence."""
    require(data.startswith(b"SQLite format 3\0"), "invalid SQLite signature")
    db = sqlite3.connect(":memory:")
    reference = sqlite3.connect(":memory:")
    try:
        db.deserialize(data)
        require(db.execute("PRAGMA application_id").fetchone()[0] == 0x53505753
                and db.execute("PRAGMA user_version").fetchone()[0] == version,
                "database filename and version differ")
        for sql in _Q_SCHEMA:
            reference.execute(sql)
        require(_schema_rows(db) == _schema_rows(reference)
                and db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
                and not db.execute("PRAGMA foreign_key_check").fetchall(),
                "invalid SQLite schema or integrity")
        rows = db.execute("SELECT entity_id,revision,before_value,after_value FROM changes "
                          "WHERE entity='document' ORDER BY seq").fetchall()
        require(bool(rows), "document history is missing")
        if version == 2:
            previous = {}
            for ident, revision, before, after in rows:
                value = json.loads(after)
                require(type(value) is dict and set(value) == {"domain", "revision", "summary", "value"}
                        and value["revision"] == revision and before == previous.get(ident),
                        "invalid Q document history")
                previous[ident] = after
        else:
            checkpoints = set()
            splices = 0
            for ident, revision, before, after in rows:
                value = json.loads(after)
                require(before is None and type(value) is dict
                        and value.get("format") == "shadowplayer-document-splice/1",
                        "invalid compact document history")
                if "checkpoint" in value:
                    checkpoints.add((ident, revision))
                if "splice" in value:
                    splices += 1
            require((1, 1) in checkpoints and (1, 33) in checkpoints and splices >= 2,
                    "compact checkpoint or splice evidence is missing")
    except (sqlite3.Error, json.JSONDecodeError, UnicodeError, TypeError, RecursionError) as error:
        raise ExchangeError("invalid SQLite data") from error
    finally:
        db.close()
        reference.close()


def _check_database(data: bytes, version: int) -> None:
    _check_sqlite_profile(data, version)
    database = store.LearningStore.from_bytes(data, GAME)
    try:
        require(database.to_bytes() == data, "reading changed the database")
        _check_store(database)
        for domain, revisions in compact_documents().items():
            for number in (1, 2, len(revisions)):
                if version == 3:
                    require(canonical(database.read_document_revision(domain, number))
                            == canonical(revisions[number - 1]), "historical reload differs")
    finally:
        database.close()
    try:
        wrong = store.LearningStore.from_bytes(data, OTHER_GAME)
    except ValueError:
        pass
    else:
        wrong.close()
        raise ExchangeError("another game accepted the database")
    other = store.LearningStore.create(OTHER_GAME)
    try:
        require(other.read_document("knowledge") == (0, None)
                and other.read_document("video") == (0, None)
                and not other.samples(), "another game inherited manual data")
    finally:
        other.close()


def _receipt(host: dict, files: dict[str, bytes]) -> dict:
    return {
        "schema": SCHEMA,
        "database_versions": dict(DATABASE_VERSIONS),
        "producer": host,
        "source": {"hash_algorithm": HASH_ALGORITHM, "files": source_hashes(),
                   "tree_sha256": verified_source_digest()},
        "artifacts": [{"name": name, "size_bytes": len(files[name]), "sha256": digest(files[name])}
                      for name in DATA_NAMES],
    }


def _validate_receipt(receipt, host: dict) -> None:
    require(type(receipt) is dict and set(receipt) == {"schema", "database_versions", "producer", "source", "artifacts"}
            and receipt["schema"] == SCHEMA, "invalid receipt schema")
    versions = receipt["database_versions"]
    require(type(versions) is dict and set(versions) == set(DATABASE_VERSIONS)
            and all(type(versions[name]) is int and versions[name] == version
                    for name, version in DATABASE_VERSIONS.items()), "invalid database versions")
    producer = receipt["producer"]
    require(type(producer) is dict and set(producer) == set(host), "invalid producer fields")
    expected_job = LINUX_EXPORT if host["job"] == WINDOWS_EXCHANGE else WINDOWS_EXCHANGE
    expected_system = "Linux" if expected_job == LINUX_EXPORT else "Windows"
    images = {"ubuntu24"} if expected_system == "Linux" else {"win25", "win25-vs2026"}
    require(producer["job"] == expected_job and producer["system"] == expected_system
            and producer["image"] in images, "unexpected peer job or image")
    for key in ("architecture", "runner_environment", "implementation", "python",
                "repository", "run_id", "run_attempt", "commit"):
        require(type(producer[key]) is type(host[key]) and producer[key] == host[key],
                f"peer identity differs: {key}")
    require(receipt["source"] == {"hash_algorithm": HASH_ALGORITHM, "files": source_hashes(),
                                  "tree_sha256": verified_source_digest()},
            "source hashes differ")
    entries = receipt["artifacts"]
    require(type(entries) is list and len(entries) == len(DATA_NAMES), "invalid artifact count")
    for name, entry in zip(DATA_NAMES, entries):
        require(type(entry) is dict and set(entry) == {"name", "size_bytes", "sha256"}
                and entry["name"] == name and type(entry["size_bytes"]) is int
                and 0 < entry["size_bytes"] <= (MAX_FILE if name.endswith(".sqlite3") else MAX_JSON)
                and type(entry["sha256"]) is str
                and re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]) is not None,
                "invalid artifact metadata")


def export(directory: Path) -> None:
    host = host_identity()
    require(host["job"] in (LINUX_EXPORT, WINDOWS_EXCHANGE), "this job cannot export")
    directory = _local_path(directory)
    _plain_directory(directory.parent)
    require(not os.path.lexists(directory), "export requires a new directory")
    database = build_store()
    try:
        directory.mkdir(exist_ok=False)
        legacy_data = legacy_v2_bytes(database)
        _check_database(legacy_data, 2)
        write_new(directory / "studio-v2.sqlite3", legacy_data)
        database.save_new(directory / "studio-v3.sqlite3")
    finally:
        database.close()
    for name, data in document_fixtures().items():
        write_new(directory / name, data)
    files = {name: read_file(directory / name, MAX_FILE if name.endswith(".sqlite3") else MAX_JSON)
             for name in DATA_NAMES}
    for name, version in DATABASE_VERSIONS.items():
        _check_database(files[name], version)
    _check_documents(files)
    write_new(directory / RECEIPT, canonical(_receipt(host, files)))


def verify(directory: Path) -> None:
    host = host_identity()
    require(host["job"] in (WINDOWS_EXCHANGE, LINUX_VERIFY), "this job cannot verify")
    directory = _local_path(directory)
    _plain_directory(directory)
    require({p.name for p in directory.iterdir()} == set(DATA_NAMES) | {RECEIPT},
            "artifact directory has missing or extra files")
    receipt_data = read_file(directory / RECEIPT, MAX_RECEIPT)
    receipt = parse_json(receipt_data, MAX_RECEIPT)
    _validate_receipt(receipt, host)
    files = {}
    for entry in receipt["artifacts"]:
        name = entry["name"]
        data = read_file(directory / name, MAX_FILE if name.endswith(".sqlite3") else MAX_JSON)
        require(len(data) == entry["size_bytes"] and digest(data) == entry["sha256"],
                f"artifact size or SHA-256 mismatch: {name}")
        files[name] = data
    for name, version in DATABASE_VERSIONS.items():
        _check_database(files[name], version)
    _check_documents(files)
    for name, data in files.items():
        require(read_file(directory / name, MAX_FILE if name.endswith(".sqlite3") else MAX_JSON) == data,
                "verification changed an artifact")
    require(read_file(directory / RECEIPT, MAX_RECEIPT) == receipt_data,
            "verification changed the receipt")


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if len(arguments) != 2 or arguments[0] not in ("export", "verify"):
        print("usage: verify_studio_exchange.py export <new-dir> | verify <dir>", file=sys.stderr)
        return 2
    try:
        operation = export if arguments[0] == "export" else verify
        operation(Path(arguments[1]))
    except Exception as error:
        print(f"Studio exchange {arguments[0]} failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    print(f"Studio exchange {arguments[0]} complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
