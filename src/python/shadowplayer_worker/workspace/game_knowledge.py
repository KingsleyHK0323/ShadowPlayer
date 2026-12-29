"""In-memory, per-game manual knowledge. No training samples or filesystem access.

OpenAI-Codex_Knowledge53
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import re


SCHEMA = "shadowplayer-game-knowledge/1"
MAX_ARCHIVE_BYTES = 8 * 1024 * 1024
MAX_FIELDS = 64
MAX_RECORDS = 10_000
MAX_STEPS = 20_000
MAX_BATCH = 500
MAX_TEXT = 4096
MAX_NUMBER = 1_000_000_000_000
MAX_VERSION = (1 << 63) - 1
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", re.ASCII)
_KEY = re.compile(r"[a-z][a-z0-9_]{0,47}", re.ASCII)
_KINDS = {"text", "integer", "number", "boolean"}


class KnowledgeError(ValueError):
    """A bounded error code suitable for presentation without private values."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _require(condition, code="invalid_data"):
    if not condition:
        raise KnowledgeError(code)


def _text(value, limit, *, nonempty=False):
    _require(type(value) is str and len(value) <= limit, "invalid_text")
    try:
        value.encode("utf-8", "strict")
    except UnicodeError:
        raise KnowledgeError("invalid_text") from None
    _require("\0" not in value and (not nonempty or bool(value.strip())), "invalid_text")
    return value


def _id(value):
    _require(type(value) is str and _ID.fullmatch(value) is not None, "invalid_id")
    return value


def _confirmed(value):
    _require(type(value) is bool, "invalid_confirmation")
    return value


def _json_tree(value):
    # Reject coercions such as tuple-to-array and integer object keys.
    todo = [(value, 0)]
    count = 0
    while todo:
        item, depth = todo.pop()
        count += 1
        _require(depth <= 16 and count <= 1_000_000, "invalid_json")
        if item is None or type(item) is bool:
            continue
        if type(item) is str:
            _text(item, MAX_ARCHIVE_BYTES)
        elif type(item) is int:
            _require(item.bit_length() <= 64, "invalid_json")
        elif type(item) is float:
            _require(math.isfinite(item), "invalid_json")
        elif type(item) is list:
            todo.extend((child, depth + 1) for child in item)
        elif type(item) is dict:
            for key, child in item.items():
                _text(key, MAX_TEXT)
                todo.append((child, depth + 1))
        else:
            raise KnowledgeError("invalid_json")


def _dump(value):
    _json_tree(value)
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False,
                             sort_keys=True, separators=(",", ":"))
        _require(len(encoded.encode("utf-8")) <= MAX_ARCHIVE_BYTES, "archive_limit")
        return encoded
    except KnowledgeError:
        raise
    except (TypeError, ValueError, UnicodeError, RecursionError):
        raise KnowledgeError("invalid_json") from None


def _load(text):
    _text(text, MAX_ARCHIVE_BYTES)
    _require(len(text.encode("utf-8")) <= MAX_ARCHIVE_BYTES, "archive_limit")

    def unique(pairs):
        result = {}
        for key, value in pairs:
            _require(key not in result, "duplicate_key")
            result[key] = value
        return result

    def invalid_constant(_value):
        raise KnowledgeError("invalid_json")

    try:
        value = json.loads(text, object_pairs_hook=unique, parse_constant=invalid_constant)
        _json_tree(value)
        return value
    except KnowledgeError:
        raise
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise KnowledgeError("invalid_json") from None


def _keys(value, keys):
    _require(type(value) is dict and set(value) == set(keys), "invalid_shape")


@dataclass(frozen=True)
class FieldSpec:
    """A blank label falls back to the key in a caller's presentation."""

    key: str
    kind: str
    required: bool = False
    label: str = ""

    def to_dict(self):
        return {"key": self.key, "kind": self.kind, "required": self.required, "label": self.label}


_BASE = (
    FieldSpec("name", "text", True, "Name"),
    FieldSpec("cost", "number", False, "Cost"),
    FieldSpec("value", "number", False, "Value"),
    FieldSpec("effect", "text", False, "Effect"),
    FieldSpec("trigger", "text", False, "Trigger"),
)
_BASE_KEYS = frozenset(field.key for field in _BASE)


def _field(field):
    _require(type(field) is FieldSpec, "invalid_field")
    _require(type(field.key) is str and _KEY.fullmatch(field.key) is not None
             and field.key not in _BASE_KEYS, "invalid_field")
    _require(type(field.kind) is str and field.kind in _KINDS
             and type(field.required) is bool, "invalid_field")
    _text(field.label, 80)
    return field


def _fields(fields):
    _require(type(fields) in (tuple, list) and len(fields) <= MAX_FIELDS, "field_limit")
    result = tuple(_field(field) for field in fields)
    _require(len({field.key for field in result}) == len(result), "duplicate_field")
    return result


def _field_from_dict(value):
    _keys(value, ("key", "kind", "required", "label"))
    return _field(FieldSpec(value["key"], value["kind"], value["required"], value["label"]))


def _value(field, value):
    if value is None:
        _require(not field.required, "required_field")
        return None
    if field.kind == "text":
        return _text(value, MAX_TEXT if field.key != "name" else 200, nonempty=field.required)
    if field.kind == "boolean":
        _require(type(value) is bool, "invalid_type")
    elif field.kind == "integer":
        _require(type(value) is int and abs(value) <= MAX_NUMBER, "invalid_type")
    elif field.kind == "number":
        _require(type(value) in (int, float) and abs(value) <= MAX_NUMBER
                 and math.isfinite(value), "invalid_type")
    return value


def _values(values, fields):
    _require(type(values) is dict, "invalid_values")
    specs = {field.key: field for field in _BASE + fields}
    _require(all(type(key) is str and key in specs for key in values), "unknown_field")
    for key, field in specs.items():
        if field.required:
            _require(key in values, "required_field")
    return tuple((key, _value(specs[key], values[key])) for key in sorted(values))


@dataclass(frozen=True)
class KnowledgeRecord:
    id: str
    version: int
    entries: tuple
    deleted: bool = False

    @property
    def values(self):
        return dict(self.entries)

    def to_dict(self):
        return {"id": self.id, "version": self.version, "values": self.values, "deleted": self.deleted}


@dataclass(frozen=True)
class KnowledgeStep:
    number: int
    action: str
    subject: str
    before_json: str
    after_json: str

    @property
    def before(self):
        return _load(self.before_json)

    @property
    def after(self):
        return _load(self.after_json)

    def to_dict(self):
        return {"number": self.number, "action": self.action, "subject": self.subject,
                "before": self.before, "after": self.after}


@dataclass(frozen=True)
class ImportItem:
    index: int
    id: str | None
    status: str
    code: str = ""


@dataclass(frozen=True)
class ImportPlan:
    game_id: str
    base_sha256: str
    rows_json: str
    items: tuple[ImportItem, ...]

    @property
    def valid(self):
        return all(item.status != "error" for item in self.items)


@dataclass(frozen=True)
class RestorePlan:
    game_id: str
    previous_sha256: str | None
    archive_json: str


def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class GameKnowledge:
    """One manual database. Mutators require explicit confirmation and are atomic."""

    def __init__(self, game_id: str):
        self._game_id = _id(game_id)
        self._fields = ()
        self._records = {}
        self._steps = (KnowledgeStep(1, "create_game", game_id, "null", _dump(game_id)),)

    @property
    def game_id(self):
        return self._game_id

    @property
    def fields(self):
        return self._fields

    @property
    def all_fields(self):
        return _BASE + self._fields

    @property
    def steps(self):
        return self._steps

    def _archive(self, fields, records, steps):
        return {"schema": SCHEMA, "game_id": self.game_id,
                "fields": [field.to_dict() for field in fields],
                "records": [records[key].to_dict() for key in sorted(records)],
                "steps": [step.to_dict() for step in steps]}

    def to_dict(self):
        """Return a detached JSON-compatible archive of this game only."""
        return self._archive(self._fields, self._records, self._steps)

    def to_json(self):
        return _dump(self.to_dict())

    def fingerprint(self):
        return _digest(self.to_json())

    def _commit(self, action, subject, before, after, fields, records):
        _require(len(self._steps) < MAX_STEPS, "step_limit")
        _require(len(records) <= MAX_RECORDS, "record_limit")
        step = KnowledgeStep(len(self._steps) + 1, action, subject, _dump(before), _dump(after))
        steps = self._steps + (step,)
        # Verify the complete prospective archive before changing any state.
        _dump(self._archive(fields, records, steps))
        self._fields, self._records, self._steps = fields, records, steps
        return True

    def set_fields(self, fields, *, confirmed=False):
        fields = _fields(fields)
        if not _confirmed(confirmed) or fields == self._fields:
            return False
        for record in self._records.values():
            if not record.deleted:
                _values(record.values, fields)
        return self._commit("set_fields", self.game_id,
                            [field.to_dict() for field in self._fields],
                            [field.to_dict() for field in fields], fields, self._records.copy())

    def get(self, record_id, *, include_deleted=False):
        _id(record_id)
        _require(type(include_deleted) is bool, "invalid_data")
        record = self._records.get(record_id)
        if record is None or (record.deleted and not include_deleted):
            return None
        return record

    def create_record(self, record_id, values, *, confirmed=False):
        record_id = _id(record_id)
        entries = _values(values, self._fields)
        if not _confirmed(confirmed):
            return False
        _require(record_id not in self._records, "duplicate_id")
        record = KnowledgeRecord(record_id, 1, entries)
        records = self._records.copy()
        records[record_id] = record
        return self._commit("create_record", record_id, None, record.to_dict(), self._fields, records)

    def _current(self, record_id, expected_version, *, deleted=False):
        _id(record_id)
        _require(type(expected_version) is int and 1 <= expected_version <= MAX_VERSION, "invalid_version")
        record = self._records.get(record_id)
        _require(record is not None and record.deleted is deleted
                 and record.version == expected_version, "stale_record")
        _require(record.version < MAX_VERSION, "version_limit")
        return record

    def edit_record(self, record_id, values, *, expected_version, confirmed=False):
        old = self._current(record_id, expected_version)
        entries = _values(values, self._fields)
        if not _confirmed(confirmed) or _dump(dict(entries)) == _dump(old.values):
            return False
        new = KnowledgeRecord(old.id, old.version + 1, entries)
        records = self._records.copy()
        records[old.id] = new
        return self._commit("edit_record", old.id, old.to_dict(), new.to_dict(), self._fields, records)

    def delete_record(self, record_id, *, expected_version, confirmed=False):
        old = self._current(record_id, expected_version)
        if not _confirmed(confirmed):
            return False
        new = KnowledgeRecord(old.id, old.version + 1, old.entries, True)
        records = self._records.copy()
        records[old.id] = new
        return self._commit("delete_record", old.id, old.to_dict(), new.to_dict(), self._fields, records)

    def restore_record(self, record_id, *, expected_version, confirmed=False):
        old = self._current(record_id, expected_version, deleted=True)
        entries = _values(old.values, self._fields)
        if not _confirmed(confirmed):
            return False
        new = KnowledgeRecord(old.id, old.version + 1, entries)
        records = self._records.copy()
        records[old.id] = new
        return self._commit("restore_record", old.id, old.to_dict(), new.to_dict(), self._fields, records)

    def _restore_state(self, fields, rows, source_sha256):
        fields = _fields(fields)
        _require(type(source_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", source_sha256),
                 "invalid_digest")
        _require(type(rows) is list and len(rows) <= MAX_RECORDS, "record_limit")
        records = {}
        for row in rows:
            _keys(row, ("id", "version", "values", "deleted"))
            record_id = _id(row["id"])
            version, deleted, values = row["version"], row["deleted"], row["values"]
            _require(record_id not in records and type(version) is int
                     and 1 <= version <= MAX_VERSION and type(deleted) is bool, "invalid_record")
            if deleted:
                _require(type(values) is dict and len(values) <= MAX_FIELDS + len(_BASE),
                         "invalid_values")
                _text(values.get("name"), 200, nonempty=True)
                for key, value in values.items():
                    _require(type(key) is str and _KEY.fullmatch(key), "invalid_field")
                    _require(value is None or type(value) in (str, bool, int, float), "invalid_type")
                    if type(value) is str:
                        _text(value, MAX_TEXT)
                    elif type(value) in (int, float):
                        _require(abs(value) <= MAX_NUMBER and math.isfinite(value), "invalid_type")
                entries = tuple(sorted(values.items()))
            else:
                entries = _values(values, fields)
            old = self._records.get(record_id)
            if old is not None:
                same = old.deleted == deleted and _dump(old.values) == _dump(dict(entries))
                _require(version == old.version + (0 if same else 1), "invalid_version")
            records[record_id] = KnowledgeRecord(record_id, version, entries, deleted)
        _require(set(self._records).issubset(records), "invalid_record")
        if fields == self._fields and records == self._records:
            return False
        before = {"fields": [field.to_dict() for field in self._fields],
                  "records": [self._records[key].to_dict() for key in sorted(self._records)]}
        after = {"fields": [field.to_dict() for field in fields],
                 "records": [records[key].to_dict() for key in sorted(records)],
                 "source_sha256": source_sha256}
        return self._commit("restore_archive", self.game_id, before, after, fields, records)

    def _restore_from(self, source):
        _require(type(source) is GameKnowledge and source.game_id == self.game_id, "invalid_plan")
        fields = source.fields
        records = {}
        for key in sorted(set(self._records) | set(source._records)):
            old, incoming = self._records.get(key), source._records.get(key)
            if incoming is None:
                if old.deleted:
                    records[key] = old
                else:
                    _require(old.version < MAX_VERSION, "version_limit")
                    records[key] = KnowledgeRecord(key, old.version + 1, old.entries, True)
            elif old is None:
                records[key] = incoming
            elif old.deleted == incoming.deleted and _dump(old.values) == _dump(incoming.values):
                records[key] = old
            else:
                _require(old.version < MAX_VERSION, "version_limit")
                records[key] = KnowledgeRecord(key, old.version + 1, incoming.entries, incoming.deleted)
        return self._restore_state(fields, [records[key].to_dict() for key in sorted(records)],
                                   source.fingerprint())

    def search(self, query="", *, filters=None, include_deleted=False):
        query = _text(query, MAX_TEXT).casefold()
        _require(type(include_deleted) is bool, "invalid_data")
        if filters is None:
            filters = {}
        _require(type(filters) is dict, "invalid_values")
        specs = {field.key: field for field in self.all_fields}
        _require(all(type(key) is str and key in specs for key in filters), "unknown_field")
        wanted = {key: _dump(_value(specs[key], value)) for key, value in filters.items()}
        result = []
        for record in self._records.values():
            if record.deleted and not include_deleted:
                continue
            values = record.values
            if any(key not in values or _dump(values[key]) != value for key, value in wanted.items()):
                continue
            if query and not any(query in value.casefold() for value in values.values()
                                 if type(value) is str):
                continue
            result.append(record)
        return tuple(sorted(result, key=lambda record: (record.values["name"].casefold(), record.id)))

    def record_history(self, record_id):
        record_id = _id(record_id)
        result = []
        for step in self._steps:
            if step.action in {"create_record", "edit_record", "delete_record", "restore_record"}:
                if step.subject == record_id:
                    result.append(step)
            elif step.action == "import_records":
                if any(row["id"] == record_id for row in step.after):
                    result.append(step)
            elif step.action == "restore_archive":
                before = {row["id"]: row for row in step.before["records"]}
                after = {row["id"]: row for row in step.after["records"]}
                if record_id in after and before.get(record_id) != after[record_id]:
                    result.append(step)
        return tuple(result)

    def preview_import(self, rows):
        """Classify a bounded batch without changing the database."""
        _require(type(rows) is list and len(rows) <= MAX_BATCH, "batch_limit")
        rows_json = _dump(rows)
        seen = set()
        items = []
        for index, row in enumerate(rows):
            record_id = None
            try:
                _keys(row, ("id", "values"))
                record_id = _id(row["id"])
                _require(record_id not in seen, "duplicate_batch_id")
                seen.add(record_id)
                entries = _values(row["values"], self._fields)
                current = self._records.get(record_id)
                _require(current is None or not current.deleted, "deleted_record")
                status = ("new" if current is None else
                          "duplicate" if _dump(dict(entries)) == _dump(current.values) else "update")
                items.append(ImportItem(index, record_id, status))
            except KnowledgeError as error:
                items.append(ImportItem(index, record_id, "error", error.code))
        return ImportPlan(self.game_id, self.fingerprint(), rows_json, tuple(items))

    def apply_import(self, plan, *, confirmed=False):
        if not _confirmed(confirmed):
            return False
        _require(type(plan) is ImportPlan and plan.game_id == self.game_id
                 and plan.base_sha256 == self.fingerprint(), "stale_plan")
        rows = _load(plan.rows_json)
        current_plan = self.preview_import(rows)
        _require(current_plan == plan and current_plan.valid, "invalid_plan")
        records = self._records.copy()
        before, after = [], []
        for item in current_plan.items:
            if item.status == "duplicate":
                continue
            row = rows[item.index]
            old = records.get(item.id)
            version = 1 if old is None else old.version + 1
            _require(version <= MAX_VERSION, "version_limit")
            new = KnowledgeRecord(item.id, version, _values(row["values"], self._fields))
            records[item.id] = new
            before.append(None if old is None else old.to_dict())
            after.append(new.to_dict())
        if not after:
            return False
        return self._commit("import_records", self.game_id, before, after, self._fields, records)

    @classmethod
    def from_json(cls, text):
        return cls.from_dict(_load(text))

    @classmethod
    def from_dict(cls, archive):
        # Replay the complete audit trail and compare every field with the archive.
        canonical = _dump(archive)
        _keys(archive, ("schema", "game_id", "fields", "records", "steps"))
        _require(archive["schema"] == SCHEMA, "unsupported_schema")
        steps = archive["steps"]
        _require(type(steps) is list and 1 <= len(steps) <= MAX_STEPS, "invalid_steps")
        _require(type(archive["fields"]) is list and len(archive["fields"]) <= MAX_FIELDS
                 and type(archive["records"]) is list and len(archive["records"]) <= MAX_RECORDS,
                 "invalid_shape")
        game = cls(archive["game_id"])
        _require(_dump(steps[0]) == _dump(game.steps[0].to_dict()), "invalid_steps")
        for step in steps[1:]:
            _keys(step, ("number", "action", "subject", "before", "after"))
            _require(type(step["number"]) is int and step["number"] == len(game.steps) + 1,
                     "invalid_steps")
            action, subject, after = step["action"], step["subject"], step["after"]
            _require(type(action) is str and type(subject) is str, "invalid_steps")
            if action == "set_fields":
                _require(type(after) is list and len(after) <= MAX_FIELDS, "invalid_fields")
                changed = game.set_fields([_field_from_dict(field) for field in after], confirmed=True)
            elif action in {"create_record", "edit_record", "delete_record", "restore_record"}:
                _keys(after, ("id", "version", "values", "deleted"))
                _require(subject == after["id"], "invalid_steps")
                if action == "create_record":
                    changed = game.create_record(subject, after["values"], confirmed=True)
                else:
                    current = game.get(subject, include_deleted=True)
                    _require(current is not None, "invalid_steps")
                    if action == "edit_record":
                        changed = game.edit_record(subject, after["values"],
                                                   expected_version=current.version, confirmed=True)
                    elif action == "delete_record":
                        changed = game.delete_record(subject, expected_version=current.version, confirmed=True)
                    else:
                        changed = game.restore_record(subject, expected_version=current.version, confirmed=True)
            elif action == "restore_archive":
                _keys(after, ("fields", "records", "source_sha256"))
                _require(type(after["fields"]) is list and type(after["records"]) is list,
                         "invalid_steps")
                changed = game._restore_state(
                    [_field_from_dict(field) for field in after["fields"]],
                    after["records"], after["source_sha256"])
            elif action == "import_records":
                _require(type(after) is list and 0 < len(after) <= MAX_BATCH, "invalid_steps")
                rows = []
                for record in after:
                    _keys(record, ("id", "version", "values", "deleted"))
                    rows.append({"id": record["id"], "values": record["values"]})
                changed = game.apply_import(game.preview_import(rows), confirmed=True)
            else:
                raise KnowledgeError("invalid_steps")
            _require(changed and _dump(game.steps[-1].to_dict()) == _dump(step), "invalid_steps")
        _require(game.to_json() == canonical, "archive_mismatch")
        return game


class KnowledgeLibrary:
    """Explicit selection of independent games. Persistence belongs to the caller."""

    def __init__(self):
        self._games = {}
        self._selected = None

    @property
    def game_ids(self):
        return tuple(sorted(self._games))

    @property
    def current(self):
        return self._games.get(self._selected)

    def create_game(self, game_id, *, confirmed=False):
        game_id = _id(game_id)
        if not _confirmed(confirmed):
            return False
        _require(game_id not in self._games, "duplicate_game")
        _require(len(self._games) < 256, "game_limit")
        self._games[game_id] = GameKnowledge(game_id)
        return True

    def select(self, game_id):
        game_id = _id(game_id)
        _require(game_id in self._games, "unknown_game")
        self._selected = game_id
        return self._games[game_id]

    def preview_restore(self, archive):
        game = GameKnowledge.from_json(archive) if type(archive) is str else GameKnowledge.from_dict(archive)
        old = self._games.get(game.game_id)
        return RestorePlan(game.game_id, old.fingerprint() if old else None, game.to_json())

    def restore(self, plan, *, confirmed=False):
        if not _confirmed(confirmed):
            return False
        _require(type(plan) is RestorePlan, "invalid_plan")
        old = self._games.get(plan.game_id)
        _require((old.fingerprint() if old else None) == plan.previous_sha256, "stale_plan")
        game = GameKnowledge.from_json(plan.archive_json)
        _require(game.game_id == plan.game_id, "invalid_plan")
        if old is not None and old.fingerprint() == game.fingerprint():
            return False
        _require(old is not None or len(self._games) < 256, "game_limit")
        if old is not None:
            # Keep the local audit trail and record the restore as one change.
            return old._restore_from(game)
        # Opening a new game preserves the archive's original history and versions.
        self._games[game.game_id] = game
        return True
