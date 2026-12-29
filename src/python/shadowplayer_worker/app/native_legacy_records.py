"""Explicit, single-use export of validated legacy records.

Open only a host-authorized workspace root. The host must revoke on every
unrelated action or page/root/session change and supply a fresh opaque context
object for each authorization. No registry or training state is changed.

OpenAI-Codex_LegacyRecords56
OpenAI-Codex_AssessmentServiceAD
OpenAI-Codex_InventoryDataAI
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat

from shadowplayer_worker.workspace import learning_store_v2 as store
from shadowplayer_worker.workspace import learning_workspace as workspace

_TICKET = re.compile(r"[0-9a-f]{32}", re.ASCII)
_MAX_REQUEST = 16 * 1024
_PREVIEW_CHARS = 160


def _require(condition):
    if not condition:
        raise ValueError("legacy_records_invalid")


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result)
        result[key] = value
    return result


def _stamp(info):
    _require(type(info.st_dev) is int and info.st_dev >= 0
             and type(info.st_ino) is int and info.st_ino > 0
             and not getattr(info, "st_file_attributes", 0) & 0x400)
    return info.st_dev, info.st_ino


def _directory(path):
    info = path.lstat()
    _require(stat.S_ISDIR(info.st_mode) and path.resolve(strict=True) == path)
    return _stamp(info)


def _file_stamp(path):
    info = path.lstat()
    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
             and 0 < info.st_size <= store.MAX_BYTES)
    return (*_stamp(info), info.st_size, info.st_mtime_ns, info.st_nlink)


def _path(root, raw, suffix, *, missing):
    _require(type(raw) is str and 0 < len(raw) <= 4096 and "\0" not in raw
             and not raw.startswith(("//", "\\\\")))
    path = Path(raw)
    _require(path.is_absolute() and ".." not in path.parts and path.suffix.casefold() == suffix)
    relative = path.relative_to(root)
    _require(bool(relative.parts) and all(workspace._validate_name(p) == p for p in relative.parts))
    workspace._reject_internal(relative)
    workspace._reject_sensitive_relative(relative)
    _require(workspace.resolve_in_root(root, relative, allow_missing=missing) == path)
    _require(store._safe_path(path) == path)
    return path


def _request(root, value):
    _require(type(value) is str and len(value.encode("utf-8")) <= _MAX_REQUEST)
    data = json.loads(value, object_pairs_hook=_pairs)
    _require(type(data) is dict and set(data) == {"source", "destination"}
             and type(data["destination"]) is str)
    source = _path(root, data["source"], ".sqlite3", missing=False)
    destination = (_path(root, data["destination"], ".jsonl", missing=True)
                   if data["destination"] else None)
    if destination is not None:
        _require(not os.path.lexists(destination))
    return source, destination


def _location(root, source, destination, check_root, *, published=False):
    _require(isinstance(root, Path) and root.is_absolute() and check_root() == root)
    root_id = _directory(root)
    _require(_path(root, str(source), ".sqlite3", missing=False) == source)
    if destination is not None:
        _require(_path(root, str(destination), ".jsonl", missing=True) == destination)
        if not published:
            _require(not os.path.lexists(destination))
    parents = []
    for path in (source, destination):
        if path is None:
            continue
        current = root
        chain = [root_id]
        for part in path.parent.relative_to(root).parts:
            current = current / part
            chain.append(_directory(current))
        parents.append(tuple(chain))
    return root_id, tuple(parents), _file_stamp(source)


def _summary(label, kind):
    # Expose the record label and kind only, never its payload.
    text = f"{kind}: {label}"
    return "".join(char if char.isprintable() else " " for char in text)[:_PREVIEW_CHARS].strip()


def _assessment_id(value):
    _require(type(value) is int and 0 < value <= (1 << 63) - 1)
    return value


def _display_version(value):
    if type(value) is str and re.fullmatch(r"[vV]?[0-9]{1,8}(?:\.[0-9]{1,8}){0,3}", value, re.ASCII):
        return value
    return None


def _display_score(value):
    if type(value) in (int, float) and -1e12 <= value <= 1e12:
        return value
    return None


def _assessments(db):
    # The caller has already validated this same in-memory LearningStore.
    totals = {}
    for kind in ("model_version", "evaluation"):
        count = db.execute("SELECT count(*) FROM items WHERE kind=?", (kind,)).fetchone()[0]
        _require(type(count) is int and 0 <= count <= 50000)
        totals[kind] = count
    _require(not totals["evaluation"] or totals["model_version"] > 0)
    models, evaluations, seen = [], [], set()
    for kind, result in (("model_version", models), ("evaluation", evaluations)):
        rows = db.execute(
            "SELECT id, revision, parent_id, payload FROM items WHERE kind=? ORDER BY id DESC LIMIT 8",
            (kind,)).fetchall()
        _require(len(rows) == min(totals[kind], 8))
        previous = None
        for ident, revision, parent, encoded in rows:
            ident, revision = _assessment_id(ident), _assessment_id(revision)
            _require(ident not in seen and (previous is None or ident < previous))
            seen.add(ident)
            previous = ident
            payload = store._decode(encoded)
            if type(payload) is not dict:
                payload = {}
            if kind == "model_version":
                result.append({"id": ident, "revision": revision,
                               "version": _display_version(payload.get("version"))})
            else:
                parent = _assessment_id(parent)
                _require(db.execute("SELECT kind FROM items WHERE id=?", (parent,)).fetchone()
                         == ("model_version",))
                result.append({"id": ident, "revision": revision, "model_id": parent,
                               "score": _display_score(payload.get("score"))})
    return {"models_total": totals["model_version"], "evaluations_total": totals["evaluation"],
            "recent_models": models, "recent_evaluations": evaluations}


def _inventory(db, assessments):
    # Count only validated table metadata. These are not training or access grants.
    counts = dict.fromkeys(("session", "observation", "action", "outcome", "annotation",
                            "model_version", "evaluation"), 0)
    for kind, count in db.execute("SELECT kind, count(*) FROM items GROUP BY kind"):
        _require(kind in counts and type(count) is int and 0 < count <= store.MAX_RECORDS)
        counts[kind] = count
    _require(sum(counts.values()) <= store.MAX_RECORDS
             and counts["model_version"] == assessments["models_total"]
             and counts["evaluation"] == assessments["evaluations_total"])
    for table, limit in (("samples", store.MAX_RECORDS), ("changes", store.MAX_CHANGES)):
        # Table names are fixed here and never supplied by a request.
        count = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        _require(type(count) is int and 0 <= count <= limit)
        counts[table] = count
    return counts


def _inspect(root, source, destination, check_root):
    location = _location(root, source, destination, check_root)
    raw = store._file_bytes(source)
    game_id = store.discover_game_id(raw)
    opened = store.LearningStore.from_bytes(raw, game_id)
    try:
        version = store._version(opened._db)
        _require(version in (2, 3))
        count = opened._db.execute("SELECT count(*) FROM records").fetchone()[0]
        _require(type(count) is int and 0 <= count <= store.MAX_RECORDS)
        first = opened._db.execute("SELECT label,kind FROM records ORDER BY id LIMIT 1").fetchone()
        preview = _summary(*first) if first else ""
        assessments = _assessments(opened._db)
        inventory = _inventory(opened._db, assessments)
        output = opened.export_records(format="jsonl")
    finally:
        opened.close()
    _require(type(output) is bytes and len(output) <= store.MAX_BYTES)
    _require(_location(root, source, destination, check_root) == location)
    evidence = (location, hashlib.sha256(raw).digest(), hashlib.sha256(output).hexdigest(),
                game_id, version, count, len(output))
    return evidence, preview, output, assessments, inventory


def _editable(output, count):
    if not count or not 0 < len(output) <= workspace.MAX_DATA_BYTES:
        return False
    return not workspace.validate_document_text(output.decode("utf-8"), ".jsonl")


@dataclass(frozen=True)
class _Plan:
    ticket: str
    context: object
    root: Path
    source: Path
    destination: Path
    evidence: tuple


class NativeLegacyRecords:
    """Host-owned one-shot preview. Context is compared by object identity."""

    def __init__(self):
        self._plan = None

    def revoke(self):
        self._plan = None

    def preview(self, root: Path, value: str, *, confirmed: bool, check_root, context) -> dict:
        """Return the records payload; the host adds status, games and game_id."""
        self.revoke()
        try:
            _require(confirmed is False and context is not None and check_root() == root)
            source, destination = _request(root, value)
            evidence, summary, output, assessments, inventory = _inspect(root, source, destination, check_root)
            _, _, digest, game_id, version, count, size = evidence
            ticket = ""
            if destination is not None and _editable(output, count):
                ticket = secrets.token_hex(16)
                self._plan = _Plan(ticket, context, root, source, destination, evidence)
            return {"source": str(source), "destination": str(destination) if destination else "",
                    "source_version": version, "game_id": game_id, "records": count,
                    "assessments": assessments, "inventory": inventory,
                    "bytes": size, "sha256": digest, "preview": summary, "ticket": ticket}
        except Exception:
            self.revoke()
            raise ValueError("legacy_records_invalid") from None

    def cancel(self, ticket: str, *, confirmed: bool, context) -> dict:
        plan, self._plan = self._plan, None
        if (confirmed is not False or plan is None or context is not plan.context
                or type(ticket) is not str or not _TICKET.fullmatch(ticket) or ticket != plan.ticket):
            raise ValueError("legacy_records_stale")
        return {"status": "cancelled"}

    def save(self, root: Path, ticket: str, *, confirmed: bool, check_root, context) -> dict:
        """Create one new JSONL file. An uncertain write must never be retried."""
        plan, self._plan = self._plan, None
        try:
            _require(confirmed is True and plan is not None and context is plan.context
                     and root == plan.root and type(ticket) is str
                     and _TICKET.fullmatch(ticket) and ticket == plan.ticket)
            evidence, _, output, _, _ = _inspect(root, plan.source, plan.destination, check_root)
            _require(evidence == plan.evidence and _editable(output, evidence[5]))
            _require(_location(root, plan.source, plan.destination, check_root) == evidence[0])
        except Exception:
            raise ValueError("legacy_records_stale") from None
        try:
            store._write_new(plan.destination, output)
            _require(_location(root, plan.source, plan.destination, check_root, published=True) == evidence[0])
            _require(hashlib.sha256(store._file_bytes(plan.source)).digest() == evidence[1])
            _require(store._file_bytes(plan.destination) == output)
            _require(_location(root, plan.source, plan.destination, check_root, published=True) == evidence[0])
        except Exception:
            raise ValueError("legacy_records_unknown") from None
        return {"destination": str(plan.destination), "bytes": len(output), "sha256": evidence[2]}
