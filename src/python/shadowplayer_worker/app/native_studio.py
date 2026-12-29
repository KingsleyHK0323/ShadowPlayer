"""Authorized studio session and explicit legacy migration. OpenAI-Codex_StudioHost56. OpenAI-Codex_RetirementX."""

import hashlib
import json
import os
import re
from pathlib import Path
import secrets
import stat
import uuid

from shadowplayer_worker.workspace import learning_store_v2 as store
from shadowplayer_worker.workspace import learning_workspace as workspace

_GAME = re.compile(r"[0-9a-f]{32}", re.ASCII)
_TICKET = re.compile(r"[0-9a-f]{32}", re.ASCII)


def _check(condition):
    if not condition:
        raise ValueError("studio_request")


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        _check(key not in result)
        result[key] = value
    return result


def _migration_paths(root, value):
    _check(type(value) is str and len(value.encode("utf-8")) <= 16384)
    try:
        data = json.loads(value, object_pairs_hook=_pairs)
    except (ValueError, TypeError, RecursionError):
        raise ValueError("studio_request") from None
    _check(type(data) is dict and set(data) == {"source", "backup", "destination"})
    paths = []
    for key in ("source", "backup", "destination"):
        raw = data[key]
        _check(type(raw) is str and 0 < len(raw) <= 4096 and "\x00" not in raw
               and not raw.startswith(("//", "\\\\")))
        path = Path(raw)
        _check(path.is_absolute() and ".." not in path.parts and path.suffix.casefold() == ".sqlite3")
        try:
            relative = path.relative_to(root)
        except ValueError:
            raise ValueError("studio_request") from None
        _check(relative.parts and all(part.casefold() != ".shadowplayer-studio" for part in relative.parts))
        workspace._reject_internal(relative)
        workspace._reject_sensitive_relative(relative)
        resolved = workspace.resolve_in_root(root, relative, allow_missing=key != "source")
        _check(resolved == path)
        store._safe_path(path)
        paths.append(path)
    _check(len({os.path.normcase(str(path)) for path in paths}) == 3)
    _check(not os.path.lexists(paths[1]) and not os.path.lexists(paths[2]))
    return tuple(paths)


def _parent_ids(paths):
    identities = []
    for path in paths:
        store._safe_path(path)
        info = path.parent.lstat()
        _check(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400
               and info.st_ino != 0 and path.parent.resolve(strict=True) == path.parent)
        identities.append((info.st_dev, info.st_ino))
    return tuple(identities)


# OpenAI-Codex_StudioMigration: Validate the exact source before choosing an identity.
def _legacy_snapshot(path):
    before = path.lstat()
    data = store._file_bytes(path)
    after = path.lstat()
    stamp = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink)
    _check(stamp(before) == stamp(after))
    db = store._load_bytes(data)
    try:
        version = store._version(db)
        _check(version in (1, 2))
        game_id = store.discover_game_id(data) if version == 2 else None
        store._validate(db, version, game_id)
        count = db.execute("SELECT count(*) FROM records").fetchone()[0]
    finally:
        db.close()
    return data, stamp(after), count, version, game_id


def _converted(data, game_id, source_version):
    db = store._load_bytes(data)
    try:
        _check(source_version in (1, 2) and store._version(db) == source_version)
        if source_version == 2:
            _check(store.discover_game_id(data) == game_id)
        store._validate(db, source_version, game_id if source_version == 2 else None)
        db.execute("BEGIN IMMEDIATE")
        try:
            if source_version == 1:
                store._extend(db, game_id)
                for ident, label, kind, payload in db.execute(
                        "SELECT id,label,kind,payload FROM records ORDER BY id").fetchall():
                    envelope = {"$schema": store.RECORD_SCHEMA, "label": label,
                                "kind": kind, "payload": store._decode(payload)}
                    db.execute("INSERT INTO changes(entity,entity_id,revision,before_value,after_value) "
                               "VALUES ('record',?,1,NULL,?)", (ident, store._encode(envelope)))
                store._validate(db, 2, game_id)
            store._upgrade_documents(db)
            store._validate(db, store.COMPACT_VERSION, game_id)
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        result = db.serialize()
        _check(len(result) <= store.MAX_BYTES)
    finally:
        db.close()
    verified = store.LearningStore.from_bytes(result, game_id)
    verified.close()
    return result


class NativeStudio:
    """Keep one repository and knowledge draft per authorized root session."""

    def __init__(self):
        self._key = None
        self._repository = None
        self._knowledge = None
        self._video = None
        self._game = ""
        self._video_enabled = False
        self._retiring = False
        self._migration = None
        self._records = None
        self._language = "en-US"

    def _dirty(self):
        return self._knowledge is not None and (
            self._knowledge._dirty() or self._knowledge._review is not None)

    def _knowledge_service(self):
        if self._knowledge is None:
            from .native_knowledge import NativeKnowledge
            self._knowledge = NativeKnowledge()
        return self._knowledge

    def _video_service(self):
        if self._video is None:
            from .native_video import NativeVideo
            self._video = NativeVideo()
        return self._video

    def _records_service(self):
        if self._records is None:
            from .native_legacy_records import NativeLegacyRecords
            self._records = NativeLegacyRecords()
        return self._records

    def revoke_records(self):
        if self._records is not None:
            self._records.revoke()

    # OpenAI-Codex_LeaseStudioU: Retain the service until its joined worker acknowledges the lease.
    def _retire_video(self):
        self._video_enabled = False
        if self._video is None:
            self._retiring = False
            return False
        self._retiring = True
        jobs = self._video.close()
        _check(type(jobs) is list and len(jobs) <= 1 and all(
            type(job) is dict and set(job) == {"job_id", "kind"}
            and type(job["job_id"]) is str and _TICKET.fullmatch(job["job_id"])
            and job["kind"] in ("preview", "analysis") for job in jobs))
        if jobs:
            return True
        self._video = None
        self._retiring = False
        return False

    def _video_idle(self):
        if self._retire_video():
            raise ValueError("studio_busy")

    def revoke(self):
        """Revoke transient approvals while retaining an unsaved knowledge draft."""
        self.revoke_records()
        self._migration = None
        if self._knowledge is not None:
            # A review token is a one-use permission, not the editor draft.
            self._knowledge._review = None
        self._video_idle()

    def ensure_switch(self):
        if self._dirty():
            self.revoke()
            raise ValueError("studio_dirty")
        self._video_idle()

    def unbind(self):
        self.ensure_switch()
        self.close()

    def close(self):
        """End the session without saving or deleting user data."""
        try:
            self.revoke()
        except ValueError as error:
            if error.args != ("studio_busy",):
                raise
            # A live host may still deliver the exact join acknowledgement.
            return
        self._knowledge = None
        self._repository = None
        self._key = None
        self._game = ""

    def bind(self, root, roots, key):
        if self._key == key:
            return
        self.ensure_switch()
        from shadowplayer_worker.workspace.studio_repository import StudioRepository
        repository = StudioRepository(root, registered_roots=roots)
        self.close()
        self._repository = repository
        self._key = key

    def _games(self):
        games = self._repository.games()
        _check(type(games) is list and len(games) <= 256)
        result = {}
        for game in games:
            _check(type(game) is dict and set(game) == {"id", "name"}
                   and type(game["id"]) is str and _GAME.fullmatch(game["id"])
                   and type(game["name"]) is str and game["id"] not in result)
            result[game["id"]] = game["name"]
        return result

    def _view(self, status="ready", **extra):
        games = [{"id": key, "name": value} for key, value in self._games().items()]
        return dict(games=games, game_id=self._game if self._game in
                    {g["id"] for g in games} else "", status=status, **extra)

    def _select(self, game):
        _check(type(game) is str and _GAME.fullmatch(game) and game in self._games())
        if game == self._game:
            self._video_enabled = True
            return
        _check(not self._dirty())
        self._video_idle()
        service = self._knowledge_service()
        result = service.handle("workspace_knowledge", {
            "action": "game", "value": game, "edits": {}, "query": "", "filter": 0,
            "language": self._language}, repository=self._repository)
        _check(result.get("game_id") == game and game in self._games())
        self._game = game
        self._video_enabled = True

    def _preview(self, root, value, check_root):
        _check(check_root() == root)
        paths = _migration_paths(root, value)
        parents = _parent_ids(paths)
        data, stamp, count, version, existing_id = _legacy_snapshot(paths[0])
        _check(check_root() == root and _parent_ids(paths) == parents)
        ticket = secrets.token_hex(16)
        game_id = uuid.uuid4().hex if version == 1 else existing_id
        _check(type(game_id) is str and _GAME.fullmatch(game_id))
        self._migration = (ticket, self._key, paths, parents, stamp,
                           hashlib.sha256(data).digest(), game_id, version, store.COMPACT_VERSION)
        return self._view("preview", migration={
            "ticket": ticket, "source": str(paths[0]), "backup": str(paths[1]),
            "destination": str(paths[2]), "bytes": len(data), "records": count, "game_id": game_id,
            "source_version": version, "target_version": store.COMPACT_VERSION})

    def _apply(self, root, ticket, check_root):
        plan, self._migration = self._migration, None
        _check(plan is not None and type(ticket) is str and _TICKET.fullmatch(ticket)
               and ticket == plan[0] and self._key == plan[1])
        _, _, paths, parents, stamp, digest, game_id, version, target_version = plan
        _check(target_version == store.COMPACT_VERSION)
        _check(check_root() == root and _parent_ids(paths) == parents)
        value = json.dumps(dict(zip(("source", "backup", "destination"), map(str, paths))), ensure_ascii=False)
        _check(_migration_paths(root, value) == paths)
        data, current_stamp, _, current_version, current_id = _legacy_snapshot(paths[0])
        _check(current_stamp == stamp and hashlib.sha256(data).digest() == digest
               and current_version == version and (version == 1 or current_id == game_id))
        converted = _converted(data, game_id, version)
        view = self._view()
        _check(check_root() == root and _parent_ids(paths) == parents
               and _migration_paths(root, value) == paths)
        try:
            # Preserve the approved source bytes; neither destination may be replaced.
            store._write_new(paths[1], data)
            _check(check_root() == root and _parent_ids(paths) == parents)
            again, current_stamp, _, current_version, current_id = _legacy_snapshot(paths[0])
            _check(current_stamp == stamp and hashlib.sha256(again).digest() == digest
                   and current_version == version and (version == 1 or current_id == game_id))
            _check(workspace.resolve_in_root(root, paths[2], allow_missing=True) == paths[2])
            _check(check_root() == root and _parent_ids(paths) == parents)
            store._write_new(paths[2], converted)
        except Exception:
            view["status"] = "migration_incomplete"
            return view
        view.update(status="migrated", migration={"game_id": game_id, "backup": str(paths[1]),
                                                  "destination": str(paths[2])})
        return view

    def control(self, action, value, confirmed, root, check_root):
        if self._retiring:
            raise ValueError("studio_busy")
        if action in ("records-save", "migration-apply"):
            self._video_idle()
        if action not in ("records-save", "records-cancel"):
            self.revoke_records()
        if action not in ("migration-apply", "migration-cancel"):
            self._migration = None
        if action == "revoke":
            _check(value == "" and not confirmed)
            self.revoke()
            return self._view("revoked")
        if action == "reset":
            _check(value == "" and not confirmed)
            self.revoke()
            if self._dirty():
                return self._view("dirty")
            self._knowledge = None
            self._game = ""
            return self._view()
        if action == "games":
            _check(value == "" and not confirmed)
            return self._view()
        if action == "select":
            _check(not confirmed)
            self._migration = None
            if self._dirty() and value != self._game:
                self.revoke()
                return self._view("dirty")
            self._select(value)
            return self._view()
        if action == "records-preview":
            _check(not confirmed)
            if self._dirty():
                return self._view("dirty")
            records = self._records_service().preview(
                root, value, confirmed=False, check_root=check_root, context=self._key)
            return self._view("records_preview", records=records)
        if action == "records-cancel":
            _check(self._records is not None)
            self._records.cancel(value, confirmed=confirmed, context=self._key)
            return self._view("cancelled")
        if action == "records-save":
            _check(self._records is not None and not self._dirty())
            view = self._view()
            records = self._records.save(
                root, value, confirmed=confirmed, check_root=check_root, context=self._key)
            view.update(status="records_saved", records=records)
            return view
        if action == "migration-preview":
            _check(not confirmed)
            self._migration = None
            if self._dirty():
                return self._view("dirty")
            return self._preview(root, value, check_root)
        if action == "migration-cancel":
            plan, self._migration = self._migration, None
            _check(not confirmed and plan is not None and value == plan[0])
            return self._view("cancelled")
        if action == "migration-apply":
            _check(confirmed and not self._dirty())
            return self._apply(root, value, check_root)
        raise ValueError("studio_request")

    # OpenAI-Codex_RetirementX: Release only the cancelled, joined lease without consulting the root.
    def finish_retiring(self, op, params):
        from . import native_video as wire

        _check(self._retiring and not self._video_enabled and self._video is not None
               and self._repository is not None and self._key is not None
               and type(self._game) is str and _GAME.fullmatch(self._game))
        _check(op == "workspace_video")
        wire._fields(params, "action value edits language game_id payload")
        action = wire._text(params["action"], 64)
        job = wire._text(params["value"], 128)
        edits = params["edits"]
        _check(action in ("finish-preview", "cancel-job") and _TICKET.fullmatch(job)
               and type(params["game_id"]) is str and params["game_id"] == self._game
               and type(params["language"]) is str and params["language"] in wire._LANG
               and type(edits) is dict and set(edits) <= wire._EDITS
               and type(params["payload"]) is dict and not params["payload"])
        for value in edits.values():
            wire._text(value)
        kind = "preview" if action == "finish-preview" else "analysis"
        uses = self._video._uses
        use = uses.get(job)
        if (len(uses) != 1 or use is None or use.get("game") != self._game
                or use.get("kind") != kind or use.get("cancelled") is not True):
            return {"released": False}
        released = self._video._finish_use(self._game, job, kind)
        if released:
            _check(not self._video._uses)
            # close() already revoked storage. Do not reopen or revalidate a replaced root.
            self._video = None
            self._retiring = False
        return {"released": released}

    def delegate(self, op, params, *, export_root=None, export_completed=None):
        if self._retiring:
            return self.finish_retiring(op, params)
        self.revoke_records()
        self._migration = None
        if op == "workspace_knowledge":
            self._video_idle()
            service = self._knowledge_service()
            review = service._review
            result = service.handle(op, params, repository=self._repository)
            receipt = service.take_export_receipt()
            if receipt is not None and export_completed is not None:
                # OpenAI-Codex_WorkspaceStepsAQ: Bind the one-shot receipt locally.
                relative = None
                try:
                    _check(self._key is not None and self._key[0] == export_root
                           and review is not None and review.kind == "export"
                           and type(params) is dict and params.get("action") == "confirm"
                           and params.get("value") == review.token
                           and result.get("game_id") == review.game_id
                           and not service._uncertain and service._notice == "saved"
                           and receipt == (review.game_id, hashlib.sha256(
                               review.target_path.encode("utf-8")).hexdigest()))
                    relative = Path(review.target_path).relative_to(export_root).as_posix()
                    _check(relative not in ("", ".") and ".." not in Path(relative).parts)
                except (ValueError, TypeError, AttributeError, IndexError):
                    relative = None
                export_completed(relative)
            game = result.get("game_id")
            games = self._games()
            if (type(game) is str and game and game in games
                    and not service._uncertain and service._notice not in ("failed", "invalid", "stale")):
                self._game = game
                self._video_enabled = True
            return result
        _check(op == "workspace_video" and type(params) is dict and self._video_enabled
               and self._game and params.get("game_id") == self._game and self._game in self._games())
        result = self._video_service().handle(op, params, repository=self._repository)
        if self._video._status in ("invalid", "changed"):
            self.revoke()
        return result


# OpenAI-Codex_StudioHost56
# OpenAI-Codex_LegacyRecordsHost
# OpenAI-Codex_LeaseStudioU
