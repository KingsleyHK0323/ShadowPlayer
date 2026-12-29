"""Versioned, single-game learning storage. OpenAI-Codex_Store56.
OpenAI-Codex_StepsStoreV.

Stores are edited in memory. Publish immutable snapshots with save_new; migration
never replaces the source. Legacy record envelopes remain exchangeable.
"""

import base64
from contextlib import contextmanager
import hashlib
import io
import json
import math
import os
import re
from pathlib import Path
import sqlite3
import stat
import sys
import uuid
import zipfile

APPLICATION_ID = 0x53505753
VERSION = 3
LEGACY_VERSION = 2  # The original public v2 format remains readable.
COMPACT_VERSION = VERSION
RECORD_SCHEMA = "shadowplayer-database-record/1"
MAX_BYTES = 32 * 1024 * 1024
MAX_RECORDS = 50_000
MAX_CHANGES = 200_000
MAX_VALUE = 4 * 1024 * 1024
MAX_REPLAY_BYTES = 512 * 1024 * 1024
MAX_HISTORY_BYTES = 32 * 1024 * 1024
DOCUMENT_CHECKPOINT = 32
_DOCUMENT_FORMAT = "shadowplayer-document-splice/1"
MAX_ID = (1 << 63) - 1
ORIGINS = frozenset({"manual", "observed", "external", "unknown"})
DOMAINS = {"knowledge": 1, "video": 2}

# Only exact, domain-bound summaries may become public step labels.
_KNOWLEDGE_STEP_ACTIONS = frozenset((
    "create-game", "save", "delete", "create-field", "edit-field", "delete-field",
    "new-profile", "copy-profile", "edit-profile", "use-profile", "import", "restore",
))
_VIDEO_STEP_ACTIONS = frozenset((
    "add-clip", "add-clips", "review-area", "add-mask", "remove-mask", "analyze",
    "save-annotation", "confirm-observation", "reject-observation", "save-configuration",
    "save-sync", "relink", "reload", "merge", "unlink", "clear-cache", "delete-source",
    "recover-source",
))
_DOCUMENT_STEP_ACTIONS = {
    **{("knowledge", "knowledge:" + action): action for action in _KNOWLEDGE_STEP_ACTIONS},
    **{("video", "video:" + action): action for action in _VIDEO_STEP_ACTIONS},
    ("video", "Video review"): "review",
    ("video", "Video storage reference"): "storage-reference",
    ("video", "Independent video result"): "independent-result",
}
KINDS = frozenset({"session", "observation", "action", "outcome", "annotation",
                   "model_version", "evaluation"})
_LEGACY = (
    "CREATE TABLE metadata (key TEXT PRIMARY KEY CHECK (key = 'next_id'), "
    "value INTEGER NOT NULL CHECK (value > 0)) WITHOUT ROWID",
    "CREATE TABLE records (id INTEGER PRIMARY KEY CHECK (id > 0), "
    "label TEXT NOT NULL CHECK (length(label) BETWEEN 1 AND 200), "
    "kind TEXT NOT NULL CHECK (length(kind) BETWEEN 1 AND 80), payload TEXT NOT NULL)",
)
_V2 = (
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


class StoreError(ValueError):
    """Invalid, unsupported or conflicting store operation."""


def _check(condition):
    if not condition:
        raise StoreError("invalid_store_operation")


def _integer(value, minimum=1, maximum=MAX_ID):
    _check(type(value) is int and minimum <= value <= maximum)
    return value


def _text(value, limit):
    _check(type(value) is str and value == value.strip() and 0 < len(value) <= limit
           and all(ord(c) >= 32 and ord(c) != 127 for c in value))
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise StoreError("invalid_text") from None
    return value


def _json_value(value, depth=0):
    _check(depth <= 64)
    if value is None or type(value) in (bool, int):
        return
    if type(value) is float:
        _check(math.isfinite(value))
    elif type(value) is str:
        value.encode("utf-8")
    elif type(value) is list:
        for item in value:
            _json_value(item, depth + 1)
    elif type(value) is dict:
        for key, item in value.items():
            _check(type(key) is str)
            _json_value(key, depth + 1)
            _json_value(item, depth + 1)
    else:
        raise StoreError("invalid_json")


def _same_json(left, right):
    # Canonical JSON preserves bool, integer and float distinctions in typed documents.
    return _encode(left) == _encode(right)


def _encode(value, *, limit=MAX_VALUE):
    try:
        _json_value(value)
        result = json.dumps(value, ensure_ascii=False, allow_nan=False,
                            sort_keys=True, separators=(",", ":"))
        _check(len(result.encode("utf-8")) <= limit)
        return result
    except (UnicodeError, RecursionError, OverflowError, TypeError, ValueError):
        raise StoreError("invalid_json") from None


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        _check(key not in result)
        result[key] = value
    return result


def _decode(text, *, limit=MAX_VALUE):
    try:
        value = json.loads(text, object_pairs_hook=_pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(StoreError("invalid_json")))
        _encode(value, limit=limit)
        return value
    except (ValueError, TypeError, RecursionError, UnicodeError):
        raise StoreError("invalid_json") from None


def _connection():
    db = sqlite3.connect(":memory:", isolation_level=None)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA temp_store=MEMORY")
    return db


def _schema(db):
    return tuple(db.execute(
        "SELECT type,name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name"))


def _install(db, game_id=None):
    db.execute(f"PRAGMA application_id={APPLICATION_ID}")
    for sql in _LEGACY:
        db.execute(sql)
    db.execute("INSERT INTO metadata VALUES ('next_id',1)")
    db.execute("PRAGMA user_version=1")
    if game_id is not None:
        _extend(db, game_id)


def _extend(db, game_id):
    _text(game_id, 128)
    for sql in _V2:
        db.execute(sql)
    db.execute("INSERT INTO store_info VALUES (1,?)", (game_id,))
    db.execute("PRAGMA user_version=2")


def _expected_schema(version):
    db = _connection()
    try:
        _install(db, "schema" if version == 2 else None)
        return _schema(db)
    finally:
        db.close()


def _canonical(text, *, limit=MAX_VALUE):
    _check(type(text) is str and _encode(_decode(text, limit=limit), limit=limit) == text)
    return text


def _item_value(row):
    ident, kind, session, parent, ordinal, payload, revision, origin = row
    return dict(id=ident, kind=kind, session_id=session, parent_id=parent, ordinal=ordinal,
                payload=_decode(payload), revision=revision, origin=origin)


def _item_encoded(row):
    return _encode(_item_value(row), limit=MAX_BYTES)


def _sample_encoded(row):
    ident, source, revision, payload, digest, reviewer = row
    return _encode(dict(id=ident, source_id=source, source_revision=revision,
                        payload=_decode(payload), source_sha256=digest, reviewer=reviewer),
                   limit=MAX_BYTES)


def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _game_uuid(value):
    _check(type(value) is str and re.fullmatch(r"[0-9a-f]{32}", value) is not None)
    return value


def _document_encoded(domain, revision, summary, value):
    return _encode(dict(domain=domain, revision=revision, summary=summary, value=_decode(value)),
                   limit=MAX_BYTES)


def _version(db):
    return db.execute("PRAGMA user_version").fetchone()[0]


def _splice(before, after):
    """A single Unicode-codepoint splice of canonical JSON, with bounded scanning."""
    limit = min(len(before), len(after))
    start = 0
    while start + 4096 <= limit and before[start:start + 4096] == after[start:start + 4096]:
        start += 4096
    while start < limit and before[start] == after[start]:
        start += 1
    end = 0
    remaining = limit - start
    while end + 4096 <= remaining and before[len(before) - end - 4096:len(before) - end] == after[len(after) - end - 4096:len(after) - end]:
        end += 4096
    while end < remaining and before[len(before) - end - 1] == after[len(after) - end - 1]:
        end += 1
    return [start, len(before) - start - end, after[start:len(after) - end]]


def _pack_document(domain, revision, summary, value, previous):
    """Encode one revision without duplicating the full prior document."""
    _check(type(domain) is str and domain in DOMAINS and type(value) is dict)
    _integer(revision)
    _text(summary, 200)
    value_text = _encode(value)
    full = _document_encoded(domain, revision, summary, value_text)
    entry = dict(format=_DOCUMENT_FORMAT, domain=domain, revision=revision, summary=summary,
                 base_sha256=_digest(previous) if previous is not None else None,
                 sha256=_digest(full))
    if previous is not None and (revision - 1) % DOCUMENT_CHECKPOINT:
        prior = _decode(previous, limit=MAX_BYTES)
        _check(prior["domain"] == domain and prior["revision"] == revision - 1)
        patch = _splice(_encode(prior["value"]), value_text)
        if len(_encode(patch, limit=MAX_BYTES).encode("utf-8")) < len(value_text.encode("utf-8")):
            entry["splice"] = patch
            return _encode(entry, limit=MAX_BYTES), full
    entry["checkpoint"] = value
    return _encode(entry, limit=MAX_BYTES), full


def _replay_document(encoded, previous, ident, revision):
    """Verify and replay a single bounded revision; hashes bind metadata and types."""
    entry = _decode(encoded, limit=MAX_BYTES)
    common = {"format", "domain", "revision", "summary", "base_sha256", "sha256"}
    _check(type(entry) is dict and set(entry) in (common | {"checkpoint"}, common | {"splice"}))
    domain = entry["domain"]
    _check(entry["format"] == _DOCUMENT_FORMAT and type(domain) is str
           and domain in DOMAINS and DOMAINS[domain] == ident
           and type(entry["revision"]) is int and entry["revision"] == revision)
    _text(entry["summary"], 200)
    _check(entry["base_sha256"] == (_digest(previous) if previous is not None else None))
    if previous is None:
        _check(revision == 1)
    if "checkpoint" in entry:
        value = entry["checkpoint"]
        _check(type(value) is dict)
    else:
        _check(previous is not None and (revision - 1) % DOCUMENT_CHECKPOINT != 0)
        prior = _decode(previous, limit=MAX_BYTES)
        _check(prior["domain"] == domain and prior["revision"] == revision - 1)
        source = _encode(prior["value"])
        patch = entry["splice"]
        _check(type(patch) is list and len(patch) == 3)
        start, remove, insert = patch
        _integer(start, 0, len(source))
        _integer(remove, 0, len(source) - start)
        _check(type(insert) is str and len(source) - remove + len(insert) <= MAX_VALUE
               and len(insert.encode("utf-8")) <= MAX_VALUE)
        result = source[:start] + insert + source[start + remove:]
        _canonical(result)
        value = _decode(result)
        _check(type(value) is dict)
    full = _document_encoded(domain, revision, entry["summary"], _encode(value))
    _check(type(entry["sha256"]) is str and entry["sha256"] == _digest(full))
    return full


def _upgrade_documents(db):
    """Convert only in the in-memory write transaction; v2 reads never migrate."""
    _check(_version(db) == 2)
    _validate(db, 2, db.execute("SELECT game_id FROM store_info WHERE singleton=1").fetchone()[0])
    rows = db.execute("SELECT seq,entity_id,revision,after_value FROM changes "
                      "WHERE entity='document' ORDER BY seq").fetchall()
    previous = {}
    for seq, ident, revision, full in rows:
        entry = _decode(full, limit=MAX_BYTES)
        packed, rebuilt = _pack_document(entry["domain"], revision, entry["summary"],
                                         entry["value"], previous.get(ident))
        _check(rebuilt == full)
        db.execute("UPDATE changes SET before_value=NULL,after_value=? WHERE seq=?", (packed, seq))
        previous[ident] = full
    db.execute("PRAGMA user_version=3")


def _validate(db, version, game_id=None):
    _check(version in (1, 2, COMPACT_VERSION)
           and db.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID
           and db.execute("PRAGMA user_version").fetchone()[0] == version
           and db.execute("PRAGMA encoding").fetchone()[0] == "UTF-8"
           and _schema(db) == _expected_schema(2 if version == COMPACT_VERSION else version))
    _check(db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
           and not db.execute("PRAGMA foreign_key_check").fetchall())
    meta = db.execute("SELECT key,value FROM metadata").fetchall()
    _check(len(meta) == 1 and meta[0][0] == "next_id")
    next_id = _integer(meta[0][1])
    records = db.execute("SELECT id,label,kind,payload FROM records ORDER BY id LIMIT ?",
                         (MAX_RECORDS + 1,)).fetchall()
    _check(len(records) <= MAX_RECORDS)
    for ident, label, kind, payload in records:
        _integer(ident, 1, next_id - 1)
        _text(label, 200)
        _text(kind, 80)
        _canonical(payload)
    if version == 1:
        return
    info = db.execute("SELECT singleton,game_id FROM store_info").fetchall()
    _check(len(info) == 1 and info[0][0] == 1 and _text(info[0][1], 128) == game_id)
    items = db.execute("SELECT id,kind,session_id,parent_id,ordinal,payload,revision,origin "
                       "FROM items ORDER BY id LIMIT ?", (MAX_RECORDS + 1,)).fetchall()
    _check(len(items) <= MAX_RECORDS)
    by_id = {row[0]: row for row in items}
    for row in items:
        _validate_item(row, by_id)
    changes = db.execute("SELECT seq,entity,entity_id,revision,before_value,after_value "
                         "FROM changes ORDER BY seq LIMIT ?", (MAX_CHANGES + 1,)).fetchall()
    _check(len(changes) <= MAX_CHANGES)
    latest = {}
    revisions = {}
    replay_bytes = 0
    for expected_seq, change in enumerate(changes, 1):
        seq, entity, ident, revision, before, after = change
        _check(type(seq) is int and seq == expected_seq)
        _check(entity in {"item", "record", "sample", "document"})
        _integer(ident)
        _integer(revision)
        _canonical(after, limit=MAX_BYTES)
        prior = latest.get((entity, ident))
        if version == COMPACT_VERSION and entity == "document":
            _check(before is None and revision == (prior[0] + 1 if prior else 1))
            after = _replay_document(after, prior[1] if prior else None, ident, revision)
            replay_bytes += len(after.encode("utf-8"))
            _check(replay_bytes <= MAX_REPLAY_BYTES)
        else:
            _check((prior is None and revision == 1 and before is None)
                   or (prior is not None and revision == prior[0] + 1 and before == prior[1]))
        if entity == "document":
            value = _decode(after, limit=MAX_BYTES)
            _check(type(value) is dict and set(value) == {"domain", "revision", "summary", "value"}
                   and type(value["domain"]) is str and value["domain"] in DOMAINS
                   and DOMAINS[value["domain"]] == ident
                   and value["revision"] == revision and type(value["value"]) is dict)
            _integer(value["revision"])
            _text(value["summary"], 200)
        elif entity in {"record", "sample"}:
            _check(revision == 1)
        if entity == "item":
            value = _decode(after, limit=MAX_BYTES)
            _check(type(value) is dict and set(value) ==
                   {"id", "kind", "session_id", "parent_id", "ordinal", "payload", "revision", "origin"}
                   and value["id"] == ident and value["revision"] == revision)
            _integer(value["id"])
            _integer(value["revision"])
            row = by_id.get(ident)
            _check(row is not None)
            expected = dict(id=row[0], kind=row[1], session_id=row[2], parent_id=row[3],
                            ordinal=row[4], origin=row[7])
            _check(all(type(value[k]) is type(v) and value[k] == v for k, v in expected.items()))
        latest[entity, ident] = revision, after
        if entity == "item":
            revisions[entity, ident, revision] = after
    for row in items:
        _check(latest.get(("item", row[0])) == (row[6], _item_encoded(row)))
    record_by_id = {row[0]: row for row in records}
    for (entity, ident), (revision, payload) in latest.items():
        if entity == "item":
            _check(ident in by_id)
        elif entity == "record":
            row = record_by_id.get(ident)
            _check(row is not None and revision == 1 and payload == _encode(
                {"$schema": RECORD_SCHEMA, "label": row[1], "kind": row[2],
                 "payload": _decode(row[3])}, limit=MAX_BYTES))
    samples = db.execute("SELECT id,source_id,source_revision,payload,source_sha256,reviewer "
                         "FROM samples ORDER BY id LIMIT ?", (MAX_RECORDS + 1,)).fetchall()
    _check(len(samples) <= MAX_RECORDS)
    for sample in samples:
        ident, source, revision, payload, digest, reviewer = sample
        _integer(ident)
        _integer(source)
        _integer(revision)
        row = by_id.get(source)
        historical = revisions.get(("item", source, revision))
        _check(row is not None and row[1] in {"observation", "action"} and row[7] == "observed"
               and 1 <= revision <= row[6] and historical is not None and _digest(historical) == digest)
        _check(_encode(_decode(historical, limit=MAX_BYTES)["payload"]) == _canonical(payload))
        _text(reviewer, 200)
        _check(latest.get(("sample", ident)) == (1, _sample_encoded(sample)))
    _check(all(("record", ident) in latest for ident in record_by_id))
    sample_ids = {row[0] for row in samples}
    _check(all(ident in sample_ids for entity, ident in latest if entity == "sample"))
    documents = db.execute("SELECT domain,revision,summary,value FROM user_documents").fetchall()
    _check(len(documents) <= len(DOMAINS))
    present = set()
    for domain, revision, summary, value in documents:
        _check(domain in DOMAINS and re.fullmatch(r"[0-9a-f]{32}", game_id) is not None)
        _integer(revision)
        _text(summary, 200)
        _check(type(_decode(_canonical(value))) is dict)
        ident = DOMAINS[domain]
        present.add(ident)
        _check(latest.get(("document", ident)) ==
               (revision, _document_encoded(domain, revision, summary, value)))
    _check(all(ident in present for entity, ident in latest if entity == "document"))


def _validate_item(row, by_id):
    ident, kind, session, parent, ordinal, payload, revision, origin = row
    _integer(ident)
    _integer(revision)
    _check(kind in KINDS and origin in ORIGINS)
    _canonical(payload)
    if kind == "action":
        _integer(ordinal, 0, MAX_RECORDS - 1)
    else:
        _check(ordinal is None)
    if kind in {"session", "model_version"}:
        _check(session is None and parent is None)
    elif kind == "evaluation":
        _check(session is None and parent in by_id and by_id[parent][1] == "model_version")
    else:
        _check(session in by_id and by_id[session][1] == "session")
        if kind in {"observation", "outcome"}:
            _check(parent is None)
        else:
            _check(parent in by_id and by_id[parent][2] == session)
            allowed = {"observation"} if kind == "action" else {"observation", "action", "outcome"}
            _check(by_id[parent][1] in allowed)


def _load_bytes(data):
    _check(type(data) is bytes and 100 <= len(data) <= MAX_BYTES
           and data.startswith(b"SQLite format 3\x00") and data[18:20] == b"\x01\x01")
    db = _connection()
    try:
        db.deserialize(data)
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        page_count = db.execute("PRAGMA page_count").fetchone()[0]
        _check(page_size * page_count == len(data))
        return db
    except (AttributeError, sqlite3.Error, ValueError):
        db.close()
        raise StoreError("invalid_database") from None


def _safe_path(path):
    from shadowplayer_worker.workspace.learning_workspace import _reject_internal, _reject_sensitive_relative
    from shadowplayer_worker.workspace.learning_workspace_drop import ensure_local_drop_path

    try:
        ensure_local_drop_path(path, platform="win32" if os.name == "nt" else "linux")
        path = Path(path)
        _check(path.is_absolute() and ".." not in path.parts
               and not str(path).startswith(("//", "\\\\")))
        _reject_internal(path)
        _reject_sensitive_relative(path)
        _check(not any(path.name.casefold().endswith(s) for s in ("-wal", "-shm", "-journal")))
        for parent in path.parents:
            info = parent.lstat()
            _check(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400)
        for suffix in ("-wal", "-shm", "-journal"):
            _check(not os.path.lexists(str(path) + suffix))
        return path
    except (ValueError, TypeError, OSError):
        raise StoreError("invalid_storage_path") from None


def _file_bytes(path):
    path = _safe_path(path)
    try:
        before = path.lstat()
        _check(stat.S_ISREG(before.st_mode) and not getattr(before, "st_file_attributes", 0) & 0x400
               and before.st_nlink == 1 and before.st_ino != 0 and before.st_size <= MAX_BYTES)
        stamp = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_nlink)
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            opened = os.fstat(stream.fileno())
            _check(stat.S_ISREG(opened.st_mode) and stamp(before) == stamp(opened))
            data = stream.read(MAX_BYTES + 1)
        after = path.lstat()
        _check(stamp(before) == stamp(after) and len(data) == before.st_size)
        return data
    except OSError:
        raise StoreError("storage_read_failed") from None


def _write_new(path, data):
    from shadowplayer_worker.privacy.verified_storage import write_verified_exclusive

    path = _safe_path(path)
    if os.path.lexists(path):
        raise FileExistsError("destination_exists")
    try:
        write_verified_exclusive(path, data)
        _check(_file_bytes(path) == data)
    except OSError:
        raise OSError("storage_write_failed") from None


class LearningStore:
    """A validated single-game SQLite session. No operation implicitly trains."""

    def __init__(self, db, game_id):
        self._db = db
        self.game_id = _text(game_id, 128)

    @classmethod
    def create_manual(cls, game_id=None):
        """Create a portable game identity for new manual documents."""
        return cls.create(_game_uuid(uuid.uuid4().hex if game_id is None else game_id))

    @classmethod
    def create(cls, game_id):
        _text(game_id, 128)
        db = _connection()
        try:
            _install(db, game_id)
            db.execute("PRAGMA user_version=3")
            _validate(db, COMPACT_VERSION, game_id)
            return cls(db, game_id)
        except Exception:
            db.close()
            raise

    @classmethod
    def from_bytes(cls, data, game_id):
        _text(game_id, 128)
        db = _load_bytes(data)
        try:
            _validate(db, _version(db), game_id)
            _check(_version(db) in (2, COMPACT_VERSION))
            return cls(db, game_id)
        except (ValueError, TypeError, OverflowError, RecursionError, sqlite3.Error):
            db.close()
            raise StoreError("invalid_database") from None

    @classmethod
    def open_file(cls, path, game_id):
        return cls.from_bytes(_file_bytes(path), game_id)

    def close(self):
        self._db.close()

    def to_bytes(self):
        _validate(self._db, _version(self._db), self.game_id)
        data = self._db.serialize()
        _check(len(data) <= MAX_BYTES)
        return data

    def save_new(self, path):
        _write_new(path, self.to_bytes())

    @contextmanager
    def transaction(self):
        """Group operations; nested API calls use savepoints."""
        db = self._db
        nested = db.in_transaction
        db.execute("SAVEPOINT learning_op" if nested else "BEGIN IMMEDIATE")
        try:
            yield
            _check(db.execute("PRAGMA page_count").fetchone()[0]
                   * db.execute("PRAGMA page_size").fetchone()[0] <= MAX_BYTES)
            if not nested:
                _validate(db, _version(db), self.game_id)
            db.execute("RELEASE learning_op" if nested else "COMMIT")
        except BaseException as error:
            if nested:
                db.execute("ROLLBACK TO learning_op")
                db.execute("RELEASE learning_op")
            else:
                db.execute("ROLLBACK")
            if isinstance(error, sqlite3.Error):
                raise StoreError("transaction_failed") from None
            raise

    def _audit(self, entity, ident, revision, before, after):
        self._db.execute("INSERT INTO changes(entity,entity_id,revision,before_value,after_value) "
                         "VALUES (?,?,?,?,?)", (entity, ident, revision, before, after))

    def _item(self, ident):
        _integer(ident)
        return self._db.execute("SELECT id,kind,session_id,parent_id,ordinal,payload,revision,origin "
                                "FROM items WHERE id=?", (ident,)).fetchone()

    def add(self, kind, payload, *, session_id=None, parent_id=None, ordinal=None, origin="manual"):
        """Add a typed item. Imported and manual items are never training evidence."""
        _check(kind in KINDS and origin in ORIGINS)
        encoded = _encode(payload)
        with self.transaction():
            ident = self._db.execute(
                "INSERT INTO items(kind,session_id,parent_id,ordinal,payload,revision,origin) "
                "VALUES (?,?,?,?,?,1,?)", (kind, session_id, parent_id, ordinal, encoded, origin)).lastrowid
            self._audit("item", ident, 1, None, _item_encoded(self._item(ident)))
        return ident

    def get(self, ident):
        row = self._item(ident)
        _check(row is not None)
        return _item_value(row)

    def list_items(self, *, kind=None, session_id=None):
        """Return bounded typed item views, optionally scoped to one session."""
        _check(kind is None or kind in KINDS)
        if session_id is not None:
            _integer(session_id)
            _check(self.get(session_id)["kind"] == "session")
        rows = self._db.execute(
            "SELECT id,kind,session_id,parent_id,ordinal,payload,revision,origin FROM items "
            "WHERE (? IS NULL OR kind=?) AND (? IS NULL OR session_id=?) ORDER BY id LIMIT ?",
            (kind, kind, session_id, session_id, MAX_RECORDS))
        return tuple(_item_value(row) for row in rows)

    def update(self, ident, payload, *, expected_revision):
        _integer(ident)
        _integer(expected_revision)
        encoded = _encode(payload)
        with self.transaction():
            row = self._item(ident)
            _check(row is not None and row[6] == expected_revision)
            if row[5] == encoded:
                return False
            _integer(expected_revision + 1)
            self._db.execute("UPDATE items SET payload=?,revision=? WHERE id=?",
                             (encoded, expected_revision + 1, ident))
            self._audit("item", ident, expected_revision + 1,
                        _item_encoded(row), _item_encoded(self._item(ident)))
        return True

    def sample_source(self, ident):
        """Return the exact revision and digest to display for human review."""
        row = self._item(ident)
        _check(row is not None and row[1] in {"observation", "action"} and row[7] == "observed")
        return {"source": _item_value(row), "sha256": _digest(_item_encoded(row))}

    def confirm_sample(self, ident, *, expected_revision, source_sha256=None, reviewer=None, confirmed=False):
        """Promote only an explicitly reviewed, bound observation or action revision."""
        _check(confirmed is True)
        _integer(ident)
        _integer(expected_revision)
        _text(reviewer, 200)
        with self.transaction():
            row = self._item(ident)
            _check(row is not None and row[1] in {"observation", "action"} and row[7] == "observed"
                   and row[6] == expected_revision and type(source_sha256) is str
                   and source_sha256 == _digest(_item_encoded(row)))
            sample = self._db.execute(
                "INSERT INTO samples(source_id,source_revision,payload,source_sha256,reviewer) "
                "VALUES (?,?,?,?,?)", (ident, expected_revision, row[5], source_sha256, reviewer)).lastrowid
            self._audit("sample", sample, 1, None,
                        _sample_encoded((sample, ident, expected_revision, row[5], source_sha256, reviewer)))
        return sample

    def samples(self):
        return tuple((ident, source, revision, _decode(payload))
                     for ident, source, revision, payload in self._db.execute(
                         "SELECT id,source_id,source_revision,payload FROM samples ORDER BY id"))

    def read_document(self, domain):
        _check(type(domain) is str and domain in DOMAINS)
        row = self._db.execute("SELECT revision,value FROM user_documents WHERE domain=?", (domain,)).fetchone()
        return (row[0], _decode(row[1])) if row else (0, None)

    def write_document(self, domain, expected_revision, value, summary):
        """Store a manual document separately from records and training samples."""
        _game_uuid(self.game_id)
        _check(type(domain) is str and domain in DOMAINS and type(value) is dict)
        _integer(expected_revision, 0)
        _text(summary, 200)
        encoded = _encode(value)
        with self.transaction():
            row = self._db.execute("SELECT revision,summary,value FROM user_documents WHERE domain=?",
                                   (domain,)).fetchone()
            revision = row[0] if row else 0
            _check(revision == expected_revision)
            if row and _same_json(_decode(row[2]), value):
                return revision
            _integer(revision + 1)
            before = _document_encoded(domain, *row) if row else None
            if _version(self._db) == 2:
                _upgrade_documents(self._db)
            revision += 1
            self._db.execute("INSERT INTO user_documents(domain,revision,summary,value) VALUES (?,?,?,?) "
                             "ON CONFLICT(domain) DO UPDATE SET revision=excluded.revision, "
                             "summary=excluded.summary,value=excluded.value", (domain, revision, summary, encoded))
            packed, _ = _pack_document(domain, revision, summary, value, before)
            self._audit("document", DOMAINS[domain], revision, None, packed)
        return revision

    def _expanded_documents(self, domain):
        _check(type(domain) is str and domain in DOMAINS)
        previous = None
        work = 0
        for revision, encoded in self._db.execute(
                "SELECT revision,after_value FROM changes WHERE entity='document' AND entity_id=? ORDER BY revision",
                (DOMAINS[domain],)):
            if _version(self._db) == COMPACT_VERSION:
                encoded = _replay_document(encoded, previous, DOMAINS[domain], revision)
            work += len(encoded.encode("utf-8"))
            _check(work <= MAX_REPLAY_BYTES)
            previous = encoded
            yield revision, encoded

    def read_document_revision(self, domain, revision):
        """Read one historical value without materializing the entire history."""
        _integer(revision)
        for number, encoded in self._expanded_documents(domain):
            if number == revision:
                return _decode(encoded, limit=MAX_BYTES)["value"]
        raise StoreError("unknown_revision")

    def document_steps(self, *, before_seq: int | None = None, limit: int = 20) -> dict:
        """Project bounded document audit metadata without replaying document values."""
        _integer(limit, 1, 50)
        if before_seq is not None:
            _integer(before_seq)
        # Both v2 envelopes and v3 compact entries keep the summary at the top level.
        # SQLite extracts only that field. No document value or path leaves this method.
        sql = ("SELECT seq,entity_id,revision,json_extract(after_value,'$.summary') "
               "FROM changes WHERE entity='document' AND entity_id IN (1,2)")
        args = ()
        if before_seq is not None:
            sql += " AND seq < ?"
            args = (before_seq,)
        sql += " ORDER BY seq DESC LIMIT ?"
        try:
            cursor = self._db.execute(sql, (*args, limit + 1))
            try:
                items = []
                has_more = False
                previous = before_seq
                for seq, ident, revision, summary in cursor:
                    _integer(seq)
                    _integer(ident, 1, 2)
                    _integer(revision)
                    _text(summary, 200)
                    _check(previous is None or seq < previous)
                    previous = seq
                    if len(items) == limit:
                        has_more = True
                        break
                    domain = ("knowledge", "video")[ident - 1]
                    action = _DOCUMENT_STEP_ACTIONS.get((domain, summary), "changed")
                    items.append(dict(seq=seq, domain=domain, revision=revision, action=action))
                return dict(items=items, has_more=has_more)
            finally:
                cursor.close()
        except sqlite3.Error:
            raise StoreError("invalid_document_steps") from None

    def document_history(self, domain):
        result = []
        size = 0
        for _, encoded in self._expanded_documents(domain):
            size += len(encoded.encode("utf-8"))
            _check(size <= MAX_HISTORY_BYTES)
            value = _decode(encoded, limit=MAX_BYTES)
            result.append(dict(revision=value["revision"], summary=value["summary"], value=value["value"]))
        return result

    def history(self):
        rows = self._db.execute(
            "SELECT seq,entity,entity_id,revision,before_value,after_value FROM changes ORDER BY seq")
        if _version(self._db) == 2:
            return tuple(rows)
        previous, result, size, work = {}, [], 0, 0
        for seq, entity, ident, revision, before, after in rows:
            if entity == "document":
                before = previous.get(ident)
                after = _replay_document(after, before, ident, revision)
                previous[ident] = after
                work += len(after.encode("utf-8"))
                _check(work <= MAX_REPLAY_BYTES)
            size += len((before or "").encode("utf-8")) + len(after.encode("utf-8"))
            _check(size <= MAX_HISTORY_BYTES)
            result.append((seq, entity, ident, revision, before, after))
        return tuple(result)

    def import_records(self, data, *, format):
        """Import legacy records without promoting any to training samples."""
        values = _read_records(data, format)
        with self.transaction():
            next_id = self._db.execute("SELECT value FROM metadata WHERE key='next_id'").fetchone()[0]
            _check(next_id + len(values) <= MAX_ID)
            for offset, (label, kind, payload) in enumerate(values):
                ident = next_id + offset
                encoded = _encode(payload)
                self._db.execute("INSERT INTO records VALUES (?,?,?,?)", (ident, label, kind, encoded))
                self._audit("record", ident, 1, None, _encode(
                    {"$schema": RECORD_SCHEMA, "label": label, "kind": kind, "payload": payload}))
            self._db.execute("UPDATE metadata SET value=? WHERE key='next_id'", (next_id + len(values),))
        return len(values)

    def export_records(self, *, format):
        values = [{"$schema": RECORD_SCHEMA, "label": label, "kind": kind, "payload": _decode(payload)}
                  for label, kind, payload in self._db.execute(
                      "SELECT label,kind,payload FROM records ORDER BY id")]
        return _write_records(values, format)

    def export_zip(self):
        """Export the complete versioned store in one fixed ZIP member."""
        return _zip_member("learning.sqlite3", self.to_bytes())

    @classmethod
    def from_zip(cls, data, game_id):
        name, payload = _unzip_member(data, {"learning.sqlite3"}, MAX_BYTES)
        return cls.from_bytes(payload, game_id)


def _read_records(data, format):
    _check(type(data) is bytes and len(data) <= MAX_BYTES and format in {"json", "jsonl"})
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError:
        raise StoreError("invalid_json") from None
    if format == "json":
        value = _decode(text, limit=MAX_BYTES)
        values = value if type(value) is list else [value]
    else:
        values = []
        # Universal newline handling recognizes CR/LF without splitting Unicode string values.
        for line in io.StringIO(text, newline=None):
            if line.strip(" \t\r\n"):
                _check(len(values) < MAX_RECORDS)
                values.append(_decode(line))
    _check(len(values) <= MAX_RECORDS)
    result = []
    for index, value in enumerate(values, 1):
        if type(value) is dict and set(value) == {"$schema", "label", "kind", "payload"} \
                and value["$schema"] == RECORD_SCHEMA:
            label, kind, payload = value["label"], value["kind"], value["payload"]
        else:
            label, kind, payload = f"Imported record {index}", format, value
        result.append((_text(label, 200), _text(kind, 80), payload))
    return result


def _write_records(values, format):
    _check(format in {"json", "jsonl"})
    if format == "json":
        data = _encode(values, limit=MAX_BYTES).encode("utf-8")
    else:
        data = "".join(_encode(value) + "\n" for value in values).encode("utf-8")
    _check(len(data) <= MAX_BYTES)
    return data


def _zip_member(name, data):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr(name, data)
    return output.getvalue()


def _unzip_member(data, names, limit):
    _check(type(data) is bytes and len(data) <= MAX_BYTES + 65536)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            _check(len(entries) == 1)
            entry = entries[0]
            mode = entry.external_attr >> 16
            _check(entry.filename in names and not entry.is_dir() and not entry.flag_bits & 1
                   and not stat.S_ISLNK(mode) and 0 <= entry.file_size <= limit
                   and entry.compress_type in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})
            with archive.open(entry) as stream:
                payload = stream.read(limit + 1)
            _check(len(payload) == entry.file_size)
            return entry.filename, payload
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, NotImplementedError):
        raise StoreError("invalid_archive") from None


def import_record_zip(store, data):
    """Accept only a single named JSON/JSONL record exchange member."""
    name, payload = _unzip_member(data, {"records.json", "records.jsonl"}, MAX_BYTES)
    return store.import_records(payload, format=name.rsplit(".", 1)[1])


def export_record_zip(store, *, format):
    _check(format in {"json", "jsonl"})
    return _zip_member("records." + format, store.export_records(format=format))


def import_learning_zip(store, data):
    """Archive a validated existing learning project without promoting its samples."""
    _check(type(data) is bytes and 0 < len(data) <= 2 * 1024 * 1024)
    from shadowplayer_worker.learning.learning_package import load_learning_project_bytes

    try:
        load_learning_project_bytes(data)
    except (ValueError, OSError, TypeError):
        raise StoreError("invalid_learning_archive") from None
    return store.add("session", {
        "$schema": "shadowplayer-learning-archive/1",
        "sha256": hashlib.sha256(data).hexdigest(),
        "archive_base64": base64.b64encode(data).decode("ascii"),
    })


def export_learning_zip(store, session_id):
    """Return the verified original archive from its immutable first revision."""
    _integer(session_id)
    _check(store.get(session_id)["kind"] == "session")
    row = store._db.execute(
        "SELECT after_value FROM changes WHERE entity='item' AND entity_id=? AND revision=1",
        (session_id,)).fetchone()
    _check(row is not None)
    envelope = _decode(row[0], limit=MAX_BYTES)
    _check(type(envelope) is dict and "payload" in envelope)
    value = envelope["payload"]
    _check(type(value) is dict and set(value) == {"$schema", "sha256", "archive_base64"}
           and value["$schema"] == "shadowplayer-learning-archive/1"
           and type(value["archive_base64"]) is str
           and len(value["archive_base64"]) <= 2796204)
    try:
        data = base64.b64decode(value["archive_base64"], validate=True)
    except (ValueError, UnicodeError):
        raise StoreError("invalid_learning_archive") from None
    _check(0 < len(data) <= 2 * 1024 * 1024 and hashlib.sha256(data).hexdigest() == value["sha256"])
    from shadowplayer_worker.learning.learning_package import load_learning_project_bytes

    try:
        load_learning_project_bytes(data)
    except (ValueError, OSError, TypeError):
        raise StoreError("invalid_learning_archive") from None
    return data


def migrate_file(source, backup, destination, game_id):
    """Verify and back up v1, then write a separate v2 file. Never overwrite."""
    _text(game_id, 128)
    source, backup, destination = map(Path, (source, backup, destination))
    _check(len({str(p) for p in (source, backup, destination)}) == 3)
    original = _file_bytes(source)
    db = _load_bytes(original)
    try:
        _validate(db, 1)
        _write_new(backup, original)
        _check(_file_bytes(source) == original)
        db.execute("BEGIN IMMEDIATE")
        try:
            _extend(db, game_id)
            for ident, label, kind, payload in db.execute("SELECT id,label,kind,payload FROM records ORDER BY id").fetchall():
                envelope = {"$schema": RECORD_SCHEMA, "label": label, "kind": kind, "payload": _decode(payload)}
                db.execute("INSERT INTO changes(entity,entity_id,revision,before_value,after_value) "
                           "VALUES ('record',?,1,NULL,?)", (ident, _encode(envelope)))
            _validate(db, 2, game_id)
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        migrated = db.serialize()
        _check(len(migrated) <= MAX_BYTES and _file_bytes(source) == original)
        verified = LearningStore.from_bytes(migrated, game_id)
        verified.close()
        _write_new(destination, migrated)
        return hashlib.sha256(migrated).hexdigest()
    finally:
        db.close()

def migrate_compact_file(source, backup, destination, game_id):
    """Copy a verified v2 store to a new v3 file, retaining the exact original."""
    _text(game_id, 128)
    source, backup, destination = map(Path, (source, backup, destination))
    _check(len({str(p) for p in (source, backup, destination)}) == 3)
    original = _file_bytes(source)
    db = _load_bytes(original)
    try:
        _validate(db, 2, game_id)
        _write_new(backup, original)
        _check(_file_bytes(source) == original and _file_bytes(backup) == original)
        db.execute("BEGIN IMMEDIATE")
        try:
            _upgrade_documents(db)
            _validate(db, COMPACT_VERSION, game_id)
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        converted = db.serialize()
        _check(len(converted) <= MAX_BYTES)
        verified = LearningStore.from_bytes(converted, game_id)
        verified.close()
        _check(_file_bytes(source) == original)
        _write_new(destination, converted)
        return hashlib.sha256(converted).hexdigest()
    finally:
        db.close()


def discover_game_id(data: bytes) -> str:
    """Return a portable identity only after validating the complete v2/v3 snapshot."""
    db = _load_bytes(data)
    try:
        row = db.execute("SELECT game_id FROM store_info WHERE singleton=1").fetchone()
        _check(row is not None)
        game_id = _game_uuid(row[0])
        _check(_version(db) in (2, COMPACT_VERSION))
        _validate(db, _version(db), game_id)
        return game_id
    except (ValueError, sqlite3.Error):
        raise StoreError("invalid_database") from None
    finally:
        db.close()


# OpenAI-Codex_Store56
# OpenAI-Codex_StoreCompact56
