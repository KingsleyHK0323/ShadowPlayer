"""Synthetic repository and authorized feature batches for video review.

OpenAI-Codex_SourceCode02_Registry58
OpenAI-Codex_VideoBatchSession
OpenAI-Codex_VideoBatchSession_Proof
OpenAI-Codex_RecoveryServiceV
OpenAI-Codex_EvidenceServiceW
OpenAI-Codex_MomentServiceX
OpenAI-Codex_WindowProofX
OpenAI-Codex_InventoryServiceY
OpenAI-Codex_VideoServiceFixZ
OpenAI-Codex_PostRemoveExportAA
OpenAI-Codex_CatalogNamesAE
OpenAI-Codex_VideoCasAF
OpenAI-Codex_UnlinkedInventoryAI
"""
# OpenAI-Codex_RecheckServiceAH
# OpenAI-Codex_TimeMapAK
# OpenAI-Codex_EvidenceTimingAZ
# OpenAI-Codex_EvidenceFixBB
import copy
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
import struct
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import native_video
from shadowplayer_worker.app.native_video import NativeVideo
from shadowplayer_worker.workspace.game_bindings import Binding, BindingLibrary, Control, GameBindings, Stroke
from shadowplayer_worker.workspace.game_knowledge import GameKnowledge
from shadowplayer_worker.workspace.studio_repository import StudioRepository

GAME = "1" * 32
OTHER = "2" * 32
SHA = "a" * 64
AREA = {"region_left": "0", "region_top": "0", "region_right": "100", "region_bottom": "100"}
BINDING, OBJECT, CARD = "3" * 32, "4" * 32, "5" * 32
LINK = {"binding_id": BINDING, "object_id": OBJECT, "card_id": CARD}


def knowledge_document(game):
    manual, catalogue = GameKnowledge(game), GameKnowledge(game)
    manual.create_record(OBJECT, {"name": "Object"}, confirmed=True)
    catalogue.create_record(CARD, {"name": "Card"}, confirmed=True)
    game_bindings, profile = GameBindings(game).create_profile("Main")
    binding = Binding(BINDING, "Move", (Stroke((Control("keyboard", "A"),), 100),))
    game_bindings = game_bindings.edit_profile(profile, bindings=(binding,))
    return {"schema": "shadowplayer-knowledge-domain/1", "game_id": game,
            "manual": manual.to_dict(), "catalogue": catalogue.to_dict(),
            "bindings": json.loads(BindingLibrary((game_bindings,)).to_json()),
            "steps": [{"number": 1, "action": "save", "section": 0, "subject": OBJECT}]}


def batch(job, frames, processed=None):
    return {**job, "complete": True, "processed_frames": len(frames) if processed is None else processed,
            "frames": frames}


class Repository:
    def __init__(self):
        self.rows = {}
        self.exports = {}
        self.writes = 0
        self.knowledge = {game: knowledge_document(game) for game in (GAME, OTHER)}

    def games(self):
        return [{"id": GAME, "name": "One"}, {"id": OTHER, "name": "Two"}]

    def read(self, game, domain):
        if domain == "knowledge":
            return 1, copy.deepcopy(self.knowledge[game])
        return copy.deepcopy(self.rows.get((game, domain), (0, None)))

    def write(self, game, domain, expected_revision, value, summary, *, expected_value=...):
        revision, current = self.read(game, domain)
        if revision != expected_revision or (expected_value is not ... and
                native_video._canonical(current) != native_video._canonical(expected_value)):
            raise ValueError("revision")
        self.rows[game, domain] = revision + 1, copy.deepcopy(value)
        self.writes += 1
        return revision + 1

    def read_import(self, path):
        return self.exports[path]

    def write_export(self, path, data):
        if path in self.exports:
            raise ValueError("exists")
        self.exports[path] = data


def frame(at, luma=30):
    return {"at_ms": at, "luma": [luma] * 64, "change_milli": 10, "dx": None, "dy": None}


@contextmanager
def fake_checked_batch(payload, *, start_ms, end_ms, existing, use_leases, single=False):
    # The service fake isolates transactions; file validation has separate tests.
    if (set(payload) != {"clips"} or type(payload["clips"]) is not list
            or not (len(payload["clips"]) == 1 if single else 2 <= len(payload["clips"]) <= 16)
            or len(existing) + len(payload["clips"]) > 256):
        raise ValueError("invalid_batch")
    clips = payload["clips"]
    if any(type(c) is not dict or set(c) != {"path", "clip_sha256"}
           or not c["path"] or len(c["clip_sha256"]) != 64 for c in clips):
        raise ValueError("invalid_batch")
    if len({c["path"] for c in clips}) != len(clips):
        raise ValueError("invalid_batch")
    yield tuple(SimpleNamespace(path=c["path"], digest=c["clip_sha256"]) for c in clips)


def synthetic_avi(color=48):
    # One uncompressed 1x1 BGR frame in a complete RIFF/AVI container.
    def chunk(tag, data):
        return tag + struct.pack("<I", len(data)) + data + (b"\0" if len(data) % 2 else b"")

    def list_chunk(tag, data):
        return chunk(b"LIST", tag + data)

    main = struct.pack("<14I", 1_000_000, 4, 0, 0x10, 1, 0, 1, 4, 1, 1, 0, 0, 0, 0)
    stream = struct.pack("<4s4sIHH8I4h", b"vids", b"DIB ", 0, 0, 0,
                         0, 1, 1, 0, 1, 4, 0xFFFFFFFF, 0, 0, 0, 1, 1)
    bitmap = struct.pack("<IiiHHIIiiII", 40, 1, 1, 1, 24, 0, 4, 0, 0, 0, 0)
    headers = list_chunk(b"hdrl", chunk(b"avih", main) +
                         list_chunk(b"strl", chunk(b"strh", stream) + chunk(b"strf", bitmap)))
    frame_bytes = bytes((0, 0, color, 0))
    movie = list_chunk(b"movi", chunk(b"00db", frame_bytes))
    index = chunk(b"idx1", struct.pack("<4sIII", b"00db", 0x10, 4, len(frame_bytes)))
    return chunk(b"RIFF", b"AVI " + headers + movie + index)


class FakeStorage:
    """Isolate storage and decoder lifetimes; never touch real media."""

    def __init__(self):
        from shadowplayer_worker.workspace.video_registry import VideoUseLeases
        self._use_leases = VideoUseLeases()
        self._proof = None
        self.bound = {}
        self.attested = []
        self.results = set()
        self.tickets = {}
        self.leases = set()
        self.completed = []
        self.counter = 0
        self.unknown = False
        self.references = 1
        self.recoveries = []
        self.manual = False
        self.recovery_uncertain = False
        self.inventory_mode = False
        self.inventory = set()
        self.check_calls = []

    def clear_reference_checks(self):
        self.inventory.clear()

    def check_reference(self, repository, game, clip, path, *, expected_revision):
        # Model only the storage boundary here; filesystem checks have separate tests.
        self.check_calls.append((game, clip, path, expected_revision))
        revision, state = repository.read(game, "video")
        target = next((c for c in (state or {}).get("clips", []) if c["id"] == clip), None)
        rows = [(g, c) for (g, domain), (_, doc) in repository.rows.items()
                if domain == "video" and doc for c in doc["clips"] if c["path"] == path]
        hashes = {c["sha256"] for _, c in rows}
        missing = any((g, c["id"]) not in self.bound and (path, c["sha256"]) not in self.inventory
                      for g, c in rows)
        if (self.leases or revision != expected_revision or target is None
                or self.bound.get((game, clip)) != (target["path"], target["sha256"])
                or len(hashes) != 1 or not missing):
            raise ValueError("changed")
        self.inventory.add((path, next(iter(hashes))))

    def revoke(self):
        self.bound.clear()
        self.attested.clear()
        self.results.clear()
        self.tickets.clear()
        self.inventory.clear()

    @contextmanager
    def relink_guard(self, repository, game, clip, path, sha256):
        from shadowplayer_worker.workspace.video_storage_io import StorageError

        self.tickets.clear()
        key = (game, clip)
        if key in self.leases:
            raise StorageError("source_in_use")
        old = self.bound.pop(key, None)
        self.attested = [row for row in self.attested if row[:2] != key]
        self.results.discard(game)
        revision, state = repository.read(game, "video")
        row = next((c for c in (state or {}).get("clips", []) if c["id"] == clip), None)
        if (row is None or type(path) is not str or sha256 != row["sha256"]
                or old is not None and old != (row["path"], row["sha256"])):
            raise StorageError("registry_changed")
        expected = dict(row, path=path, area=None)
        yield
        updated_revision, updated = repository.read(game, "video")
        matches = [c for c in (updated or {}).get("clips", []) if c["id"] == clip]
        if updated_revision not in (revision, revision + 1) or matches != [expected]:
            raise StorageError("registry_changed")
        # A failed write or recheck never publishes the replacement binding.
        self.bound[key] = (path, sha256)

    @contextmanager
    def checked_batch(self, payload, *, repository, game, expected_revision, start_ms, end_ms, existing, single=False):
        # This isolated fake issues a one-use proof like the storage owner.
        with fake_checked_batch(payload, start_ms=start_ms, end_ms=end_ms, existing=existing,
                                use_leases=self.use_leases, single=single) as checked:
            self._proof = checked
            try:
                yield checked
            finally:
                self._proof = None

    @contextmanager
    def bind_checked_batch(self, repository, game, revision, rows, checked):
        # Publish all bindings only after the caller's transaction succeeds.
        if checked is not self._proof or any((game, row["id"]) in self.leases for row in rows):
            raise ValueError("invalid_binding")
        yield
        self.bound.update({(game, row["id"]): (file.path, file.digest)
                           for row, file in zip(rows, checked)})

    @property
    def use_leases(self):
        return self._use_leases

    def bind_source(self, repository, game, clip, path, sha256):
        self.bound[game, clip] = (path, sha256)
        return self.reply("ok", info={"bytes": 42})

    def attest_review(self, repository, game, clip, proposal, sequence):
        if (game, clip) not in self.bound:
            return self.reply("error", error="source_not_bound")
        self.attested.append((game, clip, proposal, sequence))
        return self.reply("ok")

    def bind_result(self, repository, game, path):
        self.results.add(game)
        return self.reply("ok", info={"bound": sum(g == game for g, _ in self.bound)})

    @contextmanager
    def use(self, repository, game, clip):
        key = (game, clip)
        if key not in self.bound or key in self.leases:
            raise ValueError("unbound")
        self.leases.add(key)
        try:
            yield
        finally:
            self.leases.remove(key)

    @contextmanager
    def review_guard(self, repository, game, clip, revision, state, proposal, sequence, *, rejected=False):
        from shadowplayer_worker.workspace.video_storage_io import StorageError

        current_revision, current = repository.read(game, "video")
        row = next((c for c in (current or {}).get("clips", []) if c["id"] == clip), None)
        bound = self.bound.get((game, clip))
        if (current_revision != revision or row is None or bound != (row["path"], row["sha256"])
                or (game, clip) in self.leases):
            raise StorageError("source_not_bound")
        yield

    # OpenAI-Codex_RecoveryNoticeAS: Match the public storage reply shape.
    @staticmethod
    def reply(status, *, stage="", token="", info=None, error=""):
        return {"status": status, "stage": stage, "token": token, "info": info or {}, "error": error}

    def handle(self, action, *, repository, game_id, clip_id, token=""):
        key = (game_id, clip_id)
        _, state = repository.read(game_id, "video")
        clip = next((c for c in (state or {}).get("clips", []) if c["id"] == clip_id), None)
        if clip is None:
            return self.reply("error", error="unknown_reference")
        bound = self.bound.get(key)
        if action == "info":
            if token:
                return self.reply("error", error="invalid_token")
            info = {"path": clip["path"], "bytes": 42 if bound else None,
                    "shared_references": None if self.unknown else (self.references if bound else None),
                    "bound": bound is not None, "result_ready": game_id in self.results,
                    "persistent_cache": False, "recoveries": list(self.recoveries),
                    "manual_recovery_required": self.manual, "reference_pending": -1 if self.unknown else 0,
                    "reference_suggestion": ""}
            if self.inventory_mode:
                missing = sorted({c["path"] for (g, domain), (_, doc) in repository.rows.items()
                                  if domain == "video" and doc for c in doc["clips"]
                                  if (g, c["id"]) not in self.bound
                                  and (c["path"], c["sha256"]) not in self.inventory})
                info.update(reference_pending=len(missing),
                            reference_suggestion=Path(missing[0]).name if missing else "")
                if not missing and bound:
                    info["shared_references"] = sum(
                        c["path"] == bound[0] for (_, domain), (_, doc) in repository.rows.items()
                        if domain == "video" and doc for c in doc["clips"])
                if missing:
                    info["shared_references"] = None
            return self.reply("ok", info=info)
        if action in ("cancel-review", "confirm-review"):
            item = self.tickets.get(token)
            if item is None or item[0] != key:
                return self.reply("error", error="invalid_token")
            self.tickets.pop(token)
            if action == "cancel-review":
                return self.reply("cancelled")
            _, operation, stage, info = item
            if operation == "review-delete" and stage == 1:
                return self.challenge(key, operation, 2, info)
            if operation == "review-recovery":
                if self.recovery_uncertain:
                    return self.reply("error", error="recovery_uncertain")
                if not self.recoveries or self.recoveries[0]["state"] != info["intent_state"]:
                    return self.reply("error", error="registry_changed")
                self.recoveries = []
            if operation in ("review-delete", "review-unlink"):
                revision, current = repository.read(game_id, "video")
                row = next(c for c in current["clips"] if c["id"] == clip_id)
                row["path"], row["area"] = "", None
                repository.write(game_id, "video", revision, current, "Video storage reference")
                self.bound.pop(key, None)
                self.results.discard(game_id)
                self.tickets.clear()
            self.completed.append(operation)
            result = {"review-delete": {"operation": "delete_source"},
                      "review-unlink": {"operation": "unlink_reference", "persistent_cache": False},
                      "review-cache": {"operation": "clear_cache", "persistent_cache": False},
                      "review-recovery": {"operation": "restore"}}[operation]
            return self.reply("ok", info=result)
        if action == "review-recovery":
            if not bound or self.manual or len(self.recoveries) != 1 or self.recoveries[0]["id"] != token:
                return self.reply("error", error="untrusted_journal")
            info = {"path": clip["path"], "intent_id": token, "intent_state": self.recoveries[0]["state"],
                    "staging_path": bound[0].rsplit("/", 1)[0] + "/.shadowplayer-stage-" + token}
        else:
            if token:
                return self.reply("error", error="invalid_token")
            if action == "review-delete":
                if not bound:
                    return self.reply("error", error="source_not_bound")
                if game_id not in self.results or key in self.leases:
                    return self.reply("error", error="independent_result_unverified")
                info = {"path": bound[0], "bytes": 42, "references": self.references}
            elif action in ("review-unlink", "review-cache"):
                info = {"path": clip["path"] if action == "review-unlink" else "", "persistent_cache": False}
            else:
                return self.reply("error", error="invalid_action")
        return self.challenge(key, action, 1, info)

    def challenge(self, key, operation, stage, info):
        self.counter += 1
        token = "inner-" + str(self.counter)
        self.tickets[token] = (key, operation, stage, info)
        step = ("review" if stage == 1 else "delete_source") if operation == "review-delete" else (
            "restore" if operation == "review-recovery" else "confirm")
        return self.reply("confirm", stage=step, token=token, info=info)

class NativeVideoTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repository()
        self.now = 0.0
        self.storage = FakeStorage()
        self.video = NativeVideo(clock=lambda: self.now, storage=self.storage)

    def call(self, action, value="", edits=None, payload=None, game=GAME, language="en-US"):
        return self.video.handle("workspace_video", {
            "action": action, "value": value, "edits": edits or {}, "language": language,
            "game_id": game, "payload": payload or {},
        }, repository=self.repo)

    def sync_pair(self):
        for path, start, end, digest in (("/private/a.mp4", "100", "1000", "b" * 64),
                                         ("/private/b.mp4", "300", "1200", "c" * 64)):
            self.call("add-clip", edits={"video_path": path, "clip_start": start, "clip_end": end},
                      payload={"clip_sha256": digest})
        _, state = self.repo.read(GAME, "video")
        return tuple(c["id"] for c in state["clips"])

    def save_sync(self, source, target, a, b):
        return self.call("save-sync", edits={"sync_source_clip": source, "sync_target_clip": target,
                                             "sync_source_time": str(a), "sync_target_time": str(b)})

    def test_sync_projects_only_common_half_open_ranges_in_both_directions(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        view = self.save_sync(b, a, 350, 200)
        first, reverse = view["sync_maps"]
        _, state = self.repo.read(GAME, "video")
        self.assertEqual(first["title"], state["sync"][0]["id"])
        self.assertIn(f"Source 1 ({a}) → Target 2 ({b})", first["detail"])
        self.assertIn("Source anchor: 200 ms · Target anchor: 350 ms · offset: +150 ms", first["detail"])
        self.assertIn("Source range: [150, 1000) ms ↔ Target range: [300, 1150) ms", first["detail"])
        self.assertIn("Source range: [300, 1150) ms ↔ Target range: [150, 1000) ms", reverse["detail"])
        self.assertIn("offset: -150 ms", reverse["detail"])
        self.assertEqual(first["status"], "Estimated, unverified · start included, end excluded")
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        bindings = dict(self.storage.bound)
        self.call("select-sync", "0")
        for language, title, anchor, status in (
            ("en-US", "Source 1", "Source anchor", "Estimated, unverified"),
            ("en-GB", "Source 1", "Source anchor", "Estimated, unverified"),
            ("zh-HK", "來源 1", "來源 錨點", "估算、未核實"),
            ("zh-TW", "來源 1", "來源 錨點", "估算、未核實"),
            ("zh-CN", "来源 1", "来源 锚点", "估算、未核实"),
        ):
            projected = self.call("refresh", language=language)["sync_maps"][0]
            self.assertIn(title, projected["detail"])
            self.assertIn(a, projected["detail"])
            self.assertIn(anchor, projected["detail"])
            self.assertIn("[150, 1000)", projected["detail"])
            self.assertIn(status, projected["status"])
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)
        self.assertEqual(self.storage.bound, bindings)

    def test_sync_conflicts_and_legacy_out_of_range_do_not_guess_or_write(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        self.save_sync(b, a, 350, 200)
        view = self.save_sync(a, b, 200, 400)
        for row in view["sync_maps"]:
            self.assertEqual(row["status"], "Unavailable · conflicting offsets")
            self.assertNotIn("range:", row["detail"])
        revision, state = self.repo.read(GAME, "video")
        state["sync"] = state["sync"][:1]
        state["sync"][0]["source_ms"] = 1000  # The clip end is exclusive.
        self.repo.write(GAME, "video", revision, state, "test:legacy")
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        view = self.call("refresh")
        self.assertEqual(view["sync_maps"][0]["status"], "Unavailable · invalid anchor or interval")
        self.assertNotIn("range:", view["sync_maps"][0]["detail"])
        self.assertEqual(len(view["clips"]), 2)
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)

    def test_malformed_legacy_sync_is_read_only_and_never_invents_times(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        revision, state = self.repo.read(GAME, "video")
        del state["sync"][0]["source_ms"]
        state["sync"][0]["target_ms"] = "350"
        self.repo.write(GAME, "video", revision, state, "test:legacy")
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        flags = ("can_edit", "can_analyze", "can_pause", "can_resume", "can_cancel",
                 "can_review", "can_configure", "can_transfer", "can_relink", "can_unlink",
                 "can_clear_cache", "can_delete_original", "region_authorized", "can_recheck")
        for language, reason in (
            ("en-US", "Read-only · invalid time mapping"),
            ("en-GB", "Read-only · invalid time mapping"),
            ("zh-HK", "唯讀 · 時間對映無效"),
            ("zh-TW", "唯讀 · 時間對映無效"),
            ("zh-CN", "只读 · 时间映射无效"),
        ):
            view = self.call("refresh", language=language)
            self.assertEqual(len(view["clips"]), 2)
            self.assertEqual(view["status_code"], "mapping_read_only")
            self.assertIn(reason, view["sync_maps"][0]["status"])
            self.assertIn(a, view["sync_maps"][0]["detail"])
            self.assertIsNone(view["selected_evidence"])
            self.assertEqual(view["moments"], [])
            self.assertEqual(view["region_summary"], "")
            for flag in flags:
                self.assertFalse(view.get(flag, False), (language, flag))
        self.assertFalse(self.storage.bound)
        # An existing storage selection must not re-enable actions in the final view.
        self.video._selected["storage"] = 0
        view = self.call("select-sync", "0")
        self.assertEqual(view["sync_index"], 0)
        for flag in flags:
            self.assertFalse(view.get(flag, False), flag)
        for action, edits in (
            ("export", {"transfer_path": "/private/out.spvideo"}),
            ("review-area", AREA), ("save-configuration", {"configuration_name": "Example"}),
            ("relink", {}), ("review-delete", {}),
        ):
            view = self.call(action, edits=edits)
            for flag in flags:
                self.assertFalse(view.get(flag, False), (action, flag))
        self.save_sync(a, b, 200, 350)
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)
        self.assertFalse(self.repo.exports)

    def select_sync_frame(self, frame_ms):
        self.call("select-clip", "0")
        first = self.call("review-area", edits=AREA)
        self.call("review-area", edits=AREA, payload={"confirm": first["confirmation"]["token"]})
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(frame_ms), frame(700)]))
        self.call("save-annotation", edits={"annotation_time": str(frame_ms), "annotation_value": json.dumps(LINK)})
        self.assertIsNotNone(self.select_evidence())

    def test_sync_projection_uses_only_current_verified_frame_in_both_directions(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        self.save_sync(b, a, 350, 200)
        self.select_sync_frame(500)
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        for language, label in (("en-US", "Selected frame estimate (unverified)"),
                                ("en-GB", "Selected frame estimate (unverified)"),
                                ("zh-HK", "已選影格估算（未核實）"),
                                ("zh-TW", "已選影格估算（未核實）"),
                                ("zh-CN", "所选帧估算（未核实）")):
            self.select_evidence(language=language)
            rows = self.call("refresh", language=language)["sync_maps"]
            self.assertIn(label, rows[0]["detail"])
            self.assertIn("500 ms ↔", rows[0]["detail"])
            self.assertIn("650 ms", rows[0]["detail"])
            self.assertIn("650 ms ↔", rows[1]["detail"])
            self.assertIn("500 ms", rows[1]["detail"])
        self.now = 121.0
        rows = self.call("refresh", language="zh-CN")["sync_maps"]
        self.assertNotIn("所选帧估算", rows[0]["detail"])
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)

    def test_sync_projection_rejects_outside_intersection_and_unverified_frame(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        self.select_sync_frame(110)
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        row = self.call("refresh")["sync_maps"][0]
        self.assertNotIn("Selected frame estimate", row["detail"])
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)

    def test_sync_projection_loses_estimate_when_binding_is_revoked(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        self.select_sync_frame(500)
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        self.assertIn("Selected frame estimate", self.call("refresh")["sync_maps"][0]["detail"])
        self.storage.bound.clear()
        self.assertNotIn("Selected frame estimate", self.call("refresh")["sync_maps"][0]["detail"])
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)

    def test_sync_conflict_never_projects_a_verified_frame(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        self.save_sync(b, a, 400, 200)
        self.select_sync_frame(500)
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        for row in self.call("refresh")["sync_maps"]:
            self.assertEqual(row["status"], "Unavailable · conflicting offsets")
            self.assertNotIn("Selected frame estimate", row["detail"])
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)

    def test_sync_projection_excludes_right_endpoint_in_both_directions(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        self.save_sync(b, a, 350, 200)
        _, state = self.repo.read(GAME, "video")
        for selected in ((a, 1000), (b, 1150), (a, 149), (b, 299)):
            rows = native_video._sync_maps(state["clips"], state["sync"], "en-US", selected)
            for row in rows:
                self.assertNotIn("Selected frame estimate", row["detail"])
        for selected in ((a, 150), (b, 300), (a, 999), (b, 1149)):
            rows = native_video._sync_maps(state["clips"], state["sync"], "en-US", selected)
            for row in rows:
                self.assertIn("Selected frame estimate", row["detail"])

    def select_evidence(self, index=0, language="en-US"):
        rows = self.call("refresh", language=language)["observations"]
        return self.call("select-observation", str(index), payload={"proposal_id": rows[index]["title"]},
                         language=language)["selected_evidence"]

    def review_evidence(self, action, index=0, edits=None, language="en-US"):
        selected = self.select_evidence(index, language)
        return self.call(action, str(index), edits=edits,
                         payload={"proposal_id": selected["proposal_id"], "receipt": selected["receipt"]},
                         language=language)

    def authorize(self):
        self.call("add-clip", edits={"video_path": "/private/clip.mp4", "clip_start": "0",
                                     "clip_end": "1000"}, payload={"clip_sha256": SHA})
        first = self.call("review-area", edits=AREA)
        token = first["confirmation"]["token"]
        return self.call("review-area", edits=AREA, payload={"confirm": token})

    def test_unbound_evidence_cannot_be_reviewed_or_written(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.call("save-annotation", edits={"annotation_time": "100", "annotation_value": json.dumps(LINK)})
        selected = self.select_evidence()
        payload = {"proposal_id": selected["proposal_id"], "receipt": selected["receipt"]}
        before = self.repo.writes
        committed = self.repo.read(GAME, "video")
        self.storage.bound.clear()
        # OpenAI-Codex_EvidenceFixBB: The confirmed display receipt changes when
        # local verification is lost. Refresh drops the old selection.
        self.assertIsNone(self.call("refresh")["selected_evidence"])
        for action in ("confirm-observation", "correct-observation", "reject-observation"):
            with self.subTest(action=action):
                self.assertNotEqual(self.call(action, "0", payload=payload)["status_code"], "saved")
                self.assertEqual(self.repo.writes, before)
                self.assertEqual(self.repo.read(GAME, "video"), committed)
        # Explicit reselection may display the saved evidence without granting review.
        view = self.select_evidence()
        self.assertIsNotNone(view)
        self.assertFalse(view["can_confirm"])
        self.assertFalse(view["can_correct"])
        readonly_payload = {"proposal_id": view["proposal_id"], "receipt": view["receipt"]}
        self.assertNotEqual(self.call("reject-observation", "0", payload=readonly_payload)["status_code"], "saved")
        self.assertEqual(self.repo.writes, before)
        self.assertEqual(self.repo.read(GAME, "video"), committed)

    def test_moments_and_separate_input_times_require_current_local_grant(self):
        self.call("add-clip", edits={"video_path": "/private/long.mp4", "clip_start": "0",
                                    "clip_end": "5000"}, payload={"clip_sha256": SHA})
        token = self.call("review-area", edits=AREA)["confirmation"]["token"]
        self.call("confirm-review", token, edits=AREA)
        job = self.call("analyze", edits=AREA)["job"]
        view = self.call("ingest", payload=batch(job, [frame(1000), frame(2000), frame(3000)]))
        self.assertEqual([(m["frame_ms"], m["start_ms"], m["end_ms"]) for m in view["moments"]],
                         [(1000, 0, 2001), (2000, 1000, 3001), (3000, 2000, 4001)])
        self.assertEqual((view["moments"][0]["change_milli"], view["moments"][0]["dx"],
                          view["moments"][0]["dy"]), (10, None, None))
        before = self.repo.writes
        invalid = self.call("save-annotation", edits={"annotation_time": "1000",
                            "annotation_input_time": "2001", "annotation_value": json.dumps(LINK)})
        self.assertNotEqual(invalid["status_code"], "saved")
        self.assertEqual(self.repo.writes, before)
        result = self.call("save-annotation", edits={"annotation_time": "1000",
                           "annotation_input_time": "0", "annotation_value": json.dumps(LINK)})
        self.assertEqual(result["status_code"], "saved")
        self.assertEqual(result["observations"][0]["detail"], f"1000 ms · {BINDING}")
        result = self.review_evidence("correct-observation", edits={"annotation_input_time": "2000",
                                      "annotation_value": json.dumps(LINK)})
        self.assertEqual(result["status_code"], "saved")
        result = self.review_evidence("correct-observation", edits={"annotation_value": json.dumps(LINK)})
        self.assertEqual(result["status_code"], "saved")
        reviews = self.repo.read(GAME, "video")[1]["book"]["reviews"]
        self.assertEqual(reviews[-1]["replacement"]["input_ms"], 2000)
        selected = self.select_evidence()
        self.assertIn("+1000", selected["description"])
        before = self.repo.writes
        for value in ("2001", "-1", "１"):
            with self.subTest(value=value):
                result = self.review_evidence("correct-observation", edits={
                    "annotation_input_time": value, "annotation_value": json.dumps(LINK)})
                self.assertNotEqual(result["status_code"], "saved")
                self.assertEqual(self.repo.writes, before)
        result = self.review_evidence("confirm-observation", edits={"annotation_input_time": "0"})
        self.assertEqual(result["status_code"], "saved")
        reviews = self.repo.read(GAME, "video")[1]["book"]["reviews"]
        self.assertEqual(reviews[-1]["replacement"]["input_ms"], 2000)
        self.assertEqual(self.review_evidence("reject-observation",
                         edits={"annotation_input_time": "0"})["status_code"], "saved")
        # Two explicit annotations may share one retained frame without duplicating it.
        for at in ("1000", "3000"):
            result = self.call("save-annotation", edits={"annotation_time": at,
                               "annotation_input_time": "", "annotation_value": json.dumps(LINK)})
            self.assertEqual(result["status_code"], "saved")
        state = self.repo.read(GAME, "video")[1]
        self.assertEqual(len(state["features"]), 3)
        self.assertEqual(len(state["book"]["proposals"]), 3)
        self.assertEqual(state["book"]["proposals"][-1]["link"]["input_ms"], 3000)
        self.assertEqual(self.call("leave")["moments"], [])
        self.assertEqual(self.call("refresh")["moments"], [])
        before = self.repo.writes
        self.assertNotEqual(self.call("save-annotation", edits={"annotation_time": "1000",
                            "annotation_value": json.dumps(LINK)})["status_code"], "saved")
        self.assertEqual(self.repo.writes, before)

    def test_selected_review_uses_receipt_not_editor_draft(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.call("save-annotation", edits={"annotation_time": "100", "annotation_value": json.dumps(LINK)})
        selected = self.select_evidence(language="zh-HK")
        self.assertEqual(set(selected), {"proposal_id", "clip_id", "receipt", "description",
                                         "can_confirm", "can_correct"})
        self.assertIs(type(selected["can_confirm"]), bool)
        self.assertIs(type(selected["can_correct"]), bool)
        self.assertEqual(len(selected["receipt"]), 64)
        self.assertNotIn("/private/", selected["description"])
        before = self.repo.writes
        payload = {"proposal_id": selected["proposal_id"], "receipt": selected["receipt"]}
        # A different draft cannot change the selected confirmation target.
        result = self.call("confirm-observation", "0", edits={"annotation_time": "200",
                           "annotation_value": "invalid draft"}, payload=payload, language="zh-HK")
        self.assertEqual(result["status_code"], "saved")
        self.assertIsNone(result["selected_evidence"])
        self.assertEqual(self.repo.writes, before + 1)
        self.assertEqual(self.repo.read(GAME, "video")[1]["book"]["reviews"][-1]["decision"], "confirm")

    def test_changed_window_cannot_reuse_a_local_receipt(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.call("save-annotation", edits={"annotation_time": "100", "annotation_value": json.dumps(LINK)})
        original_selection = self.select_evidence()
        old_receipt = {"proposal_id": original_selection["proposal_id"], "receipt": original_selection["receipt"]}
        revision, state = self.repo.read(GAME, "video")
        book, features, _ = native_video._model(state)
        clip = state["clips"][0]
        feature = next(f for f in features if f.frame.at_ms == 100)
        self.assertTrue(self.video._moment_verified(GAME, book, clip, feature))
        changed = copy.deepcopy(state)
        evidence = next(e for e in changed["book"]["evidence"] if e["id"] == feature.evidence_id)
        evidence.update(start_ms=100, end_ms=101)
        changed_book, _, _ = native_video._model(changed)
        self.assertFalse(self.video._moment_verified(GAME, changed_book, clip, feature))
        self.repo.write(GAME, "video", revision, changed, "external")
        refreshed = self.call("refresh")
        self.assertFalse(self.video._local_features)
        self.assertEqual(refreshed["observations"], [])
        self.assertIsNone(refreshed["selected_evidence"])
        before = self.repo.writes
        self.assertNotEqual(self.call("confirm-observation", "0", payload=old_receipt)["status_code"], "saved")
        self.assertEqual(self.repo.writes, before)
        # Reconnecting the source does not authorize the altered evidence.
        self.call("select-storage", "0")
        relinked = self.call("relink", payload={"clip_sha256": SHA, "path": clip["path"]})
        self.assertEqual(relinked["status_code"], "saved")
        self.assertEqual(self.repo.writes, before + 1)
        self.call("select-clip", "0")
        selected = self.select_evidence()
        self.assertFalse(selected["can_confirm"])
        self.assertFalse(selected["can_correct"])
        before = self.repo.writes
        result = self.call("confirm-observation", "0", payload={
            "proposal_id": selected["proposal_id"], "receipt": selected["receipt"]})
        self.assertNotEqual(result["status_code"], "saved")
        self.assertEqual(self.repo.writes, before)
        token = self.call("review-area", edits=AREA)["confirmation"]["token"]
        self.assertTrue(self.call("confirm-review", token, edits=AREA)["region_authorized"])
        job = self.call("analyze", edits=AREA)["job"]
        self.assertEqual(self.call("ingest", payload=batch(job, [frame(100), frame(200)]))["ingested"], 2)
        # OpenAI-Codex_AnnotationReceiptAY: A new scope creates distinct evidence.
        _, fresh = self.repo.read(GAME, "video")
        fresh_book, fresh_features, _ = native_video._model(fresh)
        scope_id = fresh["clips"][0]["area"]["scope_id"]
        matching = [f for f in fresh_features if f.scope_id == scope_id and f.frame.at_ms == 100]
        self.assertEqual(len(matching), 1)
        new_feature = matching[0]
        old_window = changed_book.get_evidence(feature.evidence_id)
        new_window = fresh_book.get_evidence(new_feature.evidence_id)
        self.assertNotEqual(new_feature.evidence_id, feature.evidence_id)
        self.assertNotEqual(new_feature.scope_id, feature.scope_id)
        self.assertEqual((old_window.start_ms, old_window.end_ms), (100, 101))
        self.assertEqual((new_window.start_ms, new_window.end_ms), (0, 1000))
        self.assertTrue(self.video._moment_verified(GAME, fresh_book, fresh["clips"][0], new_feature))
        self.assertFalse(self.video._moment_verified(GAME, fresh_book, fresh["clips"][0], feature))
        snapshot, writes = self.repo.read(GAME, "video"), self.repo.writes
        self.assertNotEqual(self.call("confirm-observation", "0", payload=old_receipt)["status_code"], "saved")
        self.assertEqual((self.repo.read(GAME, "video"), self.repo.writes), (snapshot, writes))

        edits = {"annotation_time": "100", "annotation_value": json.dumps(LINK)}
        prior_ids = {p["id"] for p in snapshot[1]["book"]["proposals"]}
        self.assertEqual(self.call("save-annotation", edits=edits)["status_code"], "saved")
        self.assertEqual(self.repo.writes, writes + 1)
        saved = self.repo.read(GAME, "video")
        added = [p for p in saved[1]["book"]["proposals"] if p["id"] not in prior_ids]
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0]["evidence_id"], new_feature.evidence_id)
        attested = list(self.storage.attested)
        self.assertEqual(self.call("save-annotation", edits=edits)["status_code"], "annotation_exists")
        self.assertEqual((self.repo.read(GAME, "video"), self.repo.writes, self.storage.attested),
                         (saved, writes + 1, attested))
        other_edits = {"annotation_time": "100",
                       "annotation_value": json.dumps({"binding_id": None, "object_id": OBJECT, "card_id": CARD})}
        self.assertEqual(self.call("save-annotation", edits=other_edits)["status_code"], "saved")
        self.assertEqual(self.repo.writes, writes + 2)
        _, after = self.repo.read(GAME, "video")
        other_added = [p for p in after["book"]["proposals"]
                       if p["id"] not in {q["id"] for q in saved[1]["book"]["proposals"]}]
        self.assertEqual(len(other_added), 1)
        self.assertEqual(other_added[0]["evidence_id"], new_feature.evidence_id)
        rows = self.call("refresh")["observations"]
        indices = [i for i, row in enumerate(rows) if row["title"] == other_added[0]["id"]]
        self.assertEqual(len(indices), 1)
        selected = self.select_evidence(indices[0])
        self.assertTrue(selected["can_confirm"])
        result = self.call("confirm-observation", str(indices[0]), payload={
            "proposal_id": selected["proposal_id"], "receipt": selected["receipt"]})
        self.assertEqual(result["status_code"], "saved")
        self.assertEqual(self.repo.writes, writes + 3)

    def test_window_validation_rejects_nonstandard_and_wrong_scope(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        _, state = self.repo.read(GAME, "video")
        book, features, _ = native_video._model(state)
        clip = state["clips"][0]
        feature = features[0]
        self.assertTrue(self.video._valid_window(book, clip, feature))
        altered = copy.deepcopy(state)
        evidence = next(e for e in altered["book"]["evidence"] if e["id"] == feature.evidence_id)
        evidence["end_ms"] -= 1
        altered_book, _, _ = native_video._model(altered)
        self.assertFalse(self.video._valid_window(altered_book, clip, feature))
        self.assertFalse(self.video._moment_verified(GAME, altered_book, clip, feature))

    def test_exact_annotation_duplicates_do_not_write_and_round_trip(self):
        # OpenAI-Codex_AnnotationUniqueAX: Compare effective links and preserve history.
        from shadowplayer_worker.workspace.video_evidence import EvidenceBook

        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))

        def add(frame_ms, input_ms, link, language="en-US"):
            return self.call("save-annotation", edits={
                "annotation_time": str(frame_ms), "annotation_input_time": str(input_ms),
                "annotation_value": json.dumps(link),
            }, language=language)

        self.assertEqual(add(100, 100, LINK)["status_code"], "saved")
        messages = (
            "This annotation already exists. Select it to make a correction.",
            "This annotation already exists. Select it to make a correction.",
            "已有相同標註。請選取該筆標註再改正。",
            "已有相同標註。請選取該筆標註再更正。",
            "已有相同标注。请选择该条标注再更正。",
        )
        snapshot, writes, attested = self.repo.read(GAME, "video"), self.repo.writes, list(self.storage.attested)
        for language, message in zip(("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"), messages):
            with self.subTest(language=language):
                view = add(100, 100, LINK, language)
                self.assertEqual((view["status_code"], view["status"]), ("annotation_exists", message))
                self.assertEqual(self.repo.read(GAME, "video"), snapshot)
                self.assertEqual(self.repo.writes, writes)
                self.assertEqual(self.storage.attested, attested)

        other = {"binding_id": None, "object_id": OBJECT, "card_id": CARD}
        self.assertEqual(add(100, 101, LINK)["status_code"], "saved")
        self.assertEqual(add(100, 100, other)["status_code"], "saved")
        self.assertEqual(add(200, 100, LINK)["status_code"], "saved")
        snapshot, writes, attested = self.repo.read(GAME, "video"), self.repo.writes, list(self.storage.attested)
        result = self.review_evidence("correct-observation", index=2, edits={
            "annotation_input_time": "100", "annotation_value": json.dumps(LINK)})
        self.assertEqual(result["status_code"], "annotation_exists")
        self.assertEqual((self.repo.read(GAME, "video"), self.repo.writes, self.storage.attested),
                         (snapshot, writes, attested))

        result = self.review_evidence("correct-observation", index=2, edits={
            "annotation_input_time": "102", "annotation_value": json.dumps(LINK)})
        self.assertEqual(result["status_code"], "saved")
        self.assertEqual(add(100, 102, LINK)["status_code"], "annotation_exists")
        self.assertEqual(add(100, 100, other)["status_code"], "saved")
        self.assertEqual(self.review_evidence("reject-observation", index=0)["status_code"], "saved")
        self.assertEqual(add(100, 100, LINK)["status_code"], "saved")
        snapshot, writes, attested = self.repo.read(GAME, "video"), self.repo.writes, list(self.storage.attested)
        self.assertEqual(self.review_evidence("confirm-observation", index=0)["status_code"], "annotation_exists")
        self.assertEqual((self.repo.read(GAME, "video"), self.repo.writes, self.storage.attested),
                         (snapshot, writes, attested))

        def truths(state):
            book = EvidenceBook.from_json(json.dumps(state["book"]))
            return {(t.proposal_id, t.evidence_id, t.link) for t in book.confirmed_truths()}

        expected = truths(snapshot[1])
        old_id = snapshot[1]["book"]["proposals"][0]["id"]
        self.assertNotIn(old_id, {t[0] for t in expected})
        self.assertEqual(len(expected), 5)
        self.call("export", edits={"transfer_path": "/export/annotation.json"})
        data = self.repo.exports["/export/annotation.json"]
        self.repo = Repository()
        self.repo.exports["/export/annotation.json"] = data
        self.video = NativeVideo(clock=lambda: self.now, storage=FakeStorage())
        first = self.call("reload", edits={"transfer_path": "/export/annotation.json"})["confirmation"]
        result = self.call("reload", edits={"transfer_path": "/export/annotation.json"}, payload={
            "confirm": first["token"], "trusted_sha256": first["trusted_sha256"]})
        self.assertEqual(result["status_code"], "saved")
        self.assertEqual(truths(self.repo.read(GAME, "video")[1]), expected)

    def test_review_timing_receipt_requires_current_local_evidence(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.assertEqual(self.call("save-annotation", edits={
            "annotation_time": "100", "annotation_input_time": "90", "annotation_value": json.dumps(LINK)
        })["status_code"], "saved")
        selected = self.select_evidence()
        self.assertIn("10 ms earlier", selected["description"])
        revision, state = self.repo.read(GAME, "video")
        knowledge = self.video._knowledge(self.repo, GAME)
        for method in ("_moment_verified", "_review_bound", "_live"):
            with self.subTest(method=method), patch.object(self.video, method, return_value=False):
                _, _, _, _, projection = self.video._project_observation(
                    state, knowledge, "en-US", revision, selected["proposal_id"], self.repo)
                self.assertNotIn("10 ms earlier", projection["description"])
                self.assertIn("Saved review only", projection["description"])
                self.assertNotEqual(projection["receipt"], selected["receipt"])
        self.assertEqual(self.repo.read(GAME, "video"), (revision, state))


    def test_host_correction_uses_only_the_verified_frame_time_and_explicit_link(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.call("save-annotation", edits={"annotation_time": "100", "annotation_value": json.dumps(LINK)})
        replacement = {"binding_id": BINDING, "object_id": None, "card_id": CARD}
        for time_fields in ({}, {"annotation_time": ""}, {"annotation_time": "100"}):
            with self.subTest(time_fields=time_fields):
                before = self.repo.writes
                result = self.review_evidence("correct-observation", edits={
                    **time_fields, "annotation_value": json.dumps(replacement)})
                self.assertEqual(result["status_code"], "saved")
                self.assertEqual(self.repo.writes, before + 1)
                reviews = self.repo.read(GAME, "video")[1]["book"]["reviews"]
                self.assertEqual(reviews[-1]["replacement"], {**replacement, "input_ms": 100})
        for edits in (
                {"annotation_time": "200", "annotation_value": json.dumps(replacement)},
                {"annotation_time": "", "annotation_value": ""},
                {"annotation_value": json.dumps({"binding_id": None, "object_id": None, "card_id": None})},
                {"annotation_value": "{}"}):
            with self.subTest(edits=edits):
                before = self.repo.writes
                result = self.review_evidence("correct-observation", edits=edits)
                self.assertNotEqual(result["status_code"], "saved")
                self.assertEqual(self.repo.writes, before)
        # The host validates wire types before returning a service view.
        for field in ("annotation_time", "annotation_input_time"):
            for value in (100, None, True):
                with self.subTest(field=field, value=value):
                    before = self.repo.writes
                    saved = self.repo.read(GAME, "video")
                    bound = copy.deepcopy(self.storage.bound)
                    with self.assertRaises(ValueError):
                        self.review_evidence("correct-observation", edits={
                            field: value, "annotation_value": json.dumps(replacement)})
                    self.assertEqual(self.repo.writes, before)
                    self.assertEqual(self.repo.read(GAME, "video"), saved)
                    self.assertEqual(self.storage.bound, bound)
        before = self.repo.writes
        result = self.call("save-annotation", edits={"annotation_time": "", "annotation_value": json.dumps(LINK)})
        self.assertNotEqual(result["status_code"], "saved")
        self.assertEqual(self.repo.writes, before)

    def test_corrections_rejection_and_reconfirmation_keep_the_latest_link(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.call("save-annotation", edits={"annotation_time": "100", "annotation_value": json.dumps(LINK)})
        first = {"binding_id": None, "object_id": OBJECT, "card_id": CARD}
        second = {"binding_id": BINDING, "object_id": None, "card_id": CARD}
        selected = self.select_evidence()
        payload = {"proposal_id": selected["proposal_id"], "receipt": selected["receipt"]}
        before = self.repo.writes
        wrong = self.call("correct-observation", "0", edits={"annotation_time": "200",
                          "annotation_value": json.dumps(first)}, payload=payload)
        self.assertNotEqual(wrong["status_code"], "saved")
        self.assertEqual(self.repo.writes, before)
        for link in (first, second):
            result = self.review_evidence("correct-observation", edits={
                "annotation_time": "100", "annotation_value": json.dumps(link)})
            self.assertEqual(result["status_code"], "saved")
        self.assertEqual(self.review_evidence("reject-observation")["status_code"], "saved")
        selected = self.select_evidence()
        self.assertIn(CARD, selected["description"])
        self.assertIn(BINDING, selected["description"])
        self.assertEqual(self.review_evidence("confirm-observation")["status_code"], "saved")
        state = self.repo.read(GAME, "video")[1]
        self.assertEqual(len(state["book"]["proposals"]), 1)
        self.assertEqual(state["book"]["reviews"][-1]["replacement"], {**second, "input_ms": 100})
        self.assertEqual(self.review_evidence("reject-observation")["status_code"], "saved")
        from shadowplayer_worker.workspace.video_evidence import EvidenceBook
        book = EvidenceBook.from_json(json.dumps(self.repo.read(GAME, "video")[1]["book"]))
        self.assertEqual(book.confirmed_truths(), ())
        self.assertEqual(self.call("refresh")["observations"][0]["detail"], f"100 ms · {BINDING}")

    def test_selection_requires_exact_visible_id_receipt_and_current_session(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.call("save-annotation", edits={"annotation_time": "100", "annotation_value": json.dumps(LINK)})
        selected = self.select_evidence()
        payload = {"proposal_id": selected["proposal_id"], "receipt": selected["receipt"]}
        before = self.repo.writes
        self.assertNotEqual(self.call("confirm-observation", "0", payload={**payload, "receipt": "0" * 64})
                            ["status_code"], "saved")
        self.assertEqual(self.repo.writes, before)
        selected = self.select_evidence()
        self.assertIsNone(self.call("clear-observation")["selected_evidence"])
        self.assertNotEqual(self.call("reject-observation", "0", payload=payload)["status_code"], "saved")
        selected = self.select_evidence()
        self.now += 121
        self.assertIsNone(self.call("refresh")["selected_evidence"])
        self.assertNotEqual(self.call("confirm-observation", "0", payload=payload)["status_code"], "saved")
        self.select_evidence()
        self.assertIsNone(self.call("refresh", language="zh-CN")["selected_evidence"])
        self.assertEqual(self.repo.writes, before)

    def test_visible_indices_are_clip_scoped_and_cannot_target_another_clip(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.call("save-annotation", edits={"annotation_time": "100", "annotation_value": json.dumps(LINK)})
        first = self.select_evidence()
        self.call("add-clip", edits={"video_path": "/private/second.mp4", "clip_start": "0",
                                    "clip_end": "1000"}, payload={"clip_sha256": SHA})
        token = self.call("review-area", edits=AREA)["confirmation"]["token"]
        self.call("confirm-review", token, edits=AREA)
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.call("save-annotation", edits={"annotation_time": "100", "annotation_value": json.dumps(LINK)})
        rows = self.call("refresh")["observations"]
        self.assertEqual(len(rows), 1)
        self.assertNotEqual(rows[0]["title"], first["proposal_id"])
        before = self.repo.writes
        self.assertIsNone(self.call("select-observation", "0", payload={"proposal_id": first["proposal_id"]})
                          ["selected_evidence"])
        self.assertNotEqual(self.call("reject-observation", "0", payload={
            "proposal_id": first["proposal_id"], "receipt": first["receipt"]})["status_code"], "saved")
        self.assertEqual(self.repo.writes, before)
        self.call("select-clip", "0")
        self.assertEqual(self.call("refresh")["observations"][0]["title"], first["proposal_id"])

    def test_missing_names_allow_rejection_but_never_confirmation_or_correction(self):
        from unittest.mock import patch

        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.call("save-annotation", edits={"annotation_time": "100", "annotation_value": json.dumps(LINK)})
        original = self.video._knowledge

        def missing(repository, game):
            result = original(repository, game)
            result["object_id"].pop(OBJECT)
            return result

        with patch.object(self.video, "_knowledge", side_effect=missing):
            selected = self.select_evidence(language="zh-TW")
            self.assertFalse(selected["can_confirm"])
            self.assertFalse(selected["can_correct"])
            payload = {"proposal_id": selected["proposal_id"], "receipt": selected["receipt"]}
            before = self.repo.writes
            self.assertNotEqual(self.call("confirm-observation", "0", payload=payload,
                                          language="zh-TW")["status_code"], "saved")
            self.assertEqual(self.repo.writes, before)
            self.assertEqual(self.review_evidence("reject-observation", language="zh-TW")["status_code"], "saved")

    def test_recovery_requires_selected_owned_intent_and_separate_confirmation(self):
        self.authorize()
        self.call("select-storage", "0")
        intent = "6" * 32
        self.storage.recoveries = [{"id": intent, "state": "prepared"}]
        before = self.repo.writes
        view = self.call("review-recovery", intent, language="zh-TW")
        confirmation = view["confirmation"]
        self.assertEqual(confirmation["kind"], "review-recovery")
        self.assertEqual(confirmation["details"]["intent_state"], "prepared")
        self.assertEqual(confirmation["details"]["intent_id"], intent)
        self.assertNotEqual(confirmation["details"]["path"], confirmation["details"]["staging_path"])
        self.assertIn(confirmation["details"]["staging_path"], view["review_detail"])
        self.assertFalse(view["can_delete_original"])
        self.call("cancel-review", confirmation["token"])
        self.assertEqual(self.storage.completed, [])
        self.assertNotIn("confirmation", self.call("confirm-review", confirmation["token"]))
        view = self.call("review-recovery", intent)
        token = view["confirmation"]["token"]
        self.call("confirm-review", token)
        self.assertEqual(self.storage.completed, ["review-recovery"])
        self.assertEqual(self.storage.recoveries, [])
        self.assertEqual(self.repo.writes, before)
        self.call("confirm-review", token)
        self.assertEqual(self.storage.completed, ["review-recovery"])

    def test_recovery_ambiguous_or_uncertain_never_retries(self):
        self.authorize()
        self.call("select-storage", "0")
        intent = "6" * 32
        self.storage.recoveries = [{"id": intent, "state": "staged"}]
        self.storage.manual = True
        self.assertNotIn("confirmation", self.call("review-recovery", intent))
        self.storage.manual = False
        self.assertNotIn("confirmation", self.call("review-delete", "0"))
        self.assertNotIn("confirmation", self.call("review-recovery", "7" * 32))
        self.storage.recovery_uncertain = True
        token = self.call("review-recovery", intent)["confirmation"]["token"]
        before = self.repo.writes
        self.assertEqual(self.call("confirm-review", token)["status_code"], "save_uncertain")
        self.call("confirm-review", token)
        self.assertEqual(self.storage.completed, [])
        self.assertEqual(self.repo.writes, before)

    def prepare_recheck(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        result = self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.assertTrue(result["can_recheck"])
        return job

    # OpenAI-Codex_RecoveryNoticeAS: Keep the double's wire envelopes exact.
    def test_storage_double_reply_envelopes(self):
        self.authorize()
        _, state = self.repo.read(GAME, "video")
        clip = state["clips"][0]
        self.storage.results.add(GAME)
        before = self.repo.read(GAME, "video")

        def storage(action, token=""):
            return self.storage.handle(action, repository=self.repo, game_id=GAME,
                                       clip_id=clip["id"], token=token)

        fields = {"status", "stage", "token", "info", "error"}
        info = storage("info")
        self.assertEqual(set(info), fields)
        self.assertEqual((info["status"], info["stage"], info["token"], info["error"]), ("ok", "", "", ""))
        self.assertIs(info["info"]["persistent_cache"], False)
        first = storage("review-delete")
        self.assertEqual(set(first), fields)
        self.assertEqual((first["status"], first["stage"], first["error"]), ("confirm", "review", ""))
        self.assertEqual(first["info"], {"path": clip["path"], "bytes": 42, "references": 1})
        second = storage("confirm-review", first["token"])
        self.assertEqual(set(second), fields)
        self.assertEqual((second["status"], second["stage"], second["error"]), ("confirm", "delete_source", ""))
        self.assertNotEqual(second["token"], first["token"])
        self.assertEqual(second["info"], first["info"])
        self.assertEqual(storage("cancel-review", second["token"]), self.storage.reply("cancelled"))
        self.assertEqual(storage("confirm-review", second["token"]),
                         self.storage.reply("error", error="invalid_token"))
        for action, path in (("review-unlink", clip["path"]), ("review-cache", "")):
            challenge = storage(action)
            self.assertEqual(set(challenge), fields)
            self.assertEqual((challenge["status"], challenge["stage"], challenge["error"]), ("confirm", "confirm", ""))
            self.assertEqual(challenge["info"], {"path": path, "persistent_cache": False})
            self.assertEqual(storage("cancel-review", challenge["token"]), self.storage.reply("cancelled"))
        intent = "6" * 32
        self.storage.recoveries = [{"id": intent, "state": "staged"}]
        challenge = storage("review-recovery", intent)
        self.assertEqual(set(challenge), fields)
        self.assertEqual((challenge["status"], challenge["stage"], challenge["error"]), ("confirm", "restore", ""))
        self.assertEqual(set(challenge["info"]), {"path", "staging_path", "intent_id", "intent_state"})
        self.assertEqual(storage("cancel-review", challenge["token"]), self.storage.reply("cancelled"))
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.storage.completed, [])

    def test_failed_relink_never_publishes_replacement_binding(self):
        self.authorize()
        self.call("select-storage", "0")
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        with patch.object(self.repo, "write", side_effect=OSError("synthetic")) as write:
            view = self.call("relink", payload={"path": "/private/replacement.mp4", "clip_sha256": SHA})
            self.assertEqual(view["status_code"], "save_uncertain")
            self.call("refresh")
            write.assert_called_once()
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)
        self.assertFalse(self.storage.bound)
        self.assertFalse(view["region_authorized"])

    # OpenAI-Codex_RecoveryNoticeAS: Exercise the public two-stage boundary.
    def _uncertain_delete(self, error):
        self.authorize()
        self.call("select-storage", "0")
        self.storage.results.add(GAME)
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        first = self.call("review-delete", "0")["confirmation"]["token"]
        second = self.call("confirm-review", first)["confirmation"]["token"]
        original = self.storage.handle
        attempted = []

        def fail(action, **kwargs):
            if action == "confirm-review":
                attempted.append(kwargs["token"])
                self.storage.tickets.pop(kwargs["token"], None)
                return self.storage.reply("error", error=error)
            return original(action, **kwargs)

        with patch.object(self.storage, "handle", side_effect=fail):
            view = self.call("confirm-review", second)
            self.assertEqual(view["status_code"], "recovery_required")
            self.assertTrue(view["manual_recovery_required"])
            self.assertFalse(view["region_authorized"])
            self.assertFalse(view["can_delete_original"])
            self.assertFalse(view["can_unlink"])
            self.assertFalse(view["can_clear_cache"])
            self.assertFalse(view["can_analyze"])
            self.assertEqual(view["review_token"], "")
            self.assertNotIn("confirmation", view)
            self.assertNotIn("/private/", view["status"])
            self.assertIsNone(self.video._permit)
            self.assertFalse(self.video._local_features)
            self.assertFalse(self.storage.bound)
            self.call("confirm-review", second)
            self.assertNotIn("confirmation", self.call("review-delete", "0"))
            self.assertEqual(self.call("refresh")["status_code"], "recovery_required")
        self.assertEqual(len(attempted), 1)
        self.assertEqual(self.storage.completed, [])
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)

    def test_original_restored_code_without_identity_still_requires_inspection(self):
        # OpenAI-Codex_RestoredProofAT: A code alone cannot verify the original or journal.
        self._uncertain_delete("original_restored")

    def test_retained_code_without_durable_evidence_requires_inspection(self):
        self._uncertain_delete("committed_stage_retained")

    def test_removed_with_pending_intent_never_claims_retained_or_saved(self):
        self._uncertain_delete("removed_intent_pending")

    def test_unknown_final_error_never_reuses_consent(self):
        self._uncertain_delete("verification_failed")
        phrases = ("manual inspection", "manual inspection", "人工檢查", "人工檢查", "人工检查")
        for language, phrase in zip(native_video._LANG, phrases, strict=True):
            with self.subTest(language=language):
                view = self.call("refresh", language=language)
                self.assertEqual(view["status_code"], "recovery_required")
                self.assertIn(phrase, view["status"])
                self.assertNotIn("/private/", view["status"])
                self.assertFalse(view["region_authorized"])
                self.assertFalse(view["can_delete_original"])

    def test_cache_reply_requires_boolean_and_does_not_retry(self):
        self.authorize()
        self.call("select-storage", "0")
        token = self.call("review-clear-cache", "0")["confirmation"]["token"]
        before = self.repo.read(GAME, "video")
        original = self.storage.handle

        def malformed(action, **kwargs):
            result = original(action, **kwargs)
            if action == "confirm-review" and result.get("status") == "ok":
                result["info"]["persistent_cache"] = 0
            return result

        with patch.object(self.storage, "handle", side_effect=malformed):
            view = self.call("confirm-review", token)
        self.assertEqual(view["status_code"], "save_uncertain")
        self.assertFalse(view["region_authorized"])
        self.assertNotIn("confirmation", self.call("confirm-review", token))
        self.assertEqual(self.storage.completed, ["review-cache"])
        self.assertEqual(self.repo.read(GAME, "video"), before)

    def test_storage_success_requires_exact_readback(self):
        self.authorize()
        self.call("select-storage", "0")
        self.storage.results.add(GAME)
        first = self.call("review-delete", "0")["confirmation"]["token"]
        second = self.call("confirm-review", first)["confirmation"]["token"]
        original_handle, original_read = self.storage.handle, self.repo.read
        completed = []

        def handle(action, **kwargs):
            result = original_handle(action, **kwargs)
            if action == "confirm-review" and result.get("status") == "ok":
                completed.append(True)
            return result

        def read(game, domain):
            if completed and domain == "video":
                raise OSError("synthetic")
            return original_read(game, domain)

        with patch.object(self.storage, "handle", side_effect=handle), patch.object(self.repo, "read", side_effect=read):
            view = self.call("confirm-review", second)
        self.assertEqual(view["status_code"], "recovery_required")
        self.assertFalse(view["can_delete_original"])
        self.assertIsNone(self.video._permit)
        self.assertEqual(self.storage.completed, ["review-delete"])
        self.assertEqual(original_read(GAME, "video")[1]["clips"][0]["path"], "")
        self.assertNotIn("confirmation", self.call("confirm-review", second))

    def test_delete_success_and_cancel_preserve_exact_storage_boundary(self):
        self.authorize()
        self.call("select-storage", "0")
        self.storage.results.add(GAME)
        before = self.repo.read(GAME, "video")
        first = self.call("review-delete", "0")["confirmation"]["token"]
        self.call("cancel-review", first)
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertNotIn("confirmation", self.call("confirm-review", first))
        first = self.call("review-delete", "0")["confirmation"]["token"]
        second = self.call("confirm-review", first)["confirmation"]["token"]
        self.call("cancel-review", second)
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertNotIn("confirmation", self.call("confirm-review", second))
        first = self.call("review-delete", "0")["confirmation"]["token"]
        second = self.call("confirm-review", first)["confirmation"]["token"]
        view = self.call("confirm-review", second)
        self.assertEqual(view["status_code"], "saved")
        revision, state = self.repo.read(GAME, "video")
        expected = copy.deepcopy(before[1])
        expected["clips"][0]["path"], expected["clips"][0]["area"] = "", None
        self.assertEqual((revision, state), (before[0] + 1, expected))
        self.assertFalse(view["region_authorized"])
        self.assertEqual(self.storage.completed, ["review-delete"])
        self.call("confirm-review", second)
        self.assertEqual(self.storage.completed, ["review-delete"])

    def test_recheck_is_explicit_read_only_and_uses_a_new_job(self):
        original = self.prepare_recheck()
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        ordinary = self.call("refresh")
        self.assertTrue(ordinary["can_recheck"])
        request = self.call("analyze", edits=AREA, payload={"review_only": True})
        self.assertTrue(request["review_only"])
        job = request["job"]
        self.assertNotEqual(job["job_id"], original["job_id"])
        self.assertEqual({k: v for k, v in job.items() if k != "job_id"},
                         {k: v for k, v in original.items() if k != "job_id"})
        result = self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.assertEqual(result["status_code"], "analyzed")
        self.assertEqual(result["analysis_counts"], {"processed": 2, "retained": 2})
        self.assertTrue(result["review_only"])
        self.assertEqual(result["ingested"], 0)
        self.assertEqual(result["verified_proposals"], [])
        self.assertFalse(result.get("can_recheck", False))
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)
        replay = self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.assertNotEqual(replay["status_code"], "analyzed")
        self.assertEqual(self.repo.writes, writes)

    def test_recheck_returns_only_original_proposals_without_predicting_or_writing(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        prediction = SimpleNamespace(status="predicted", label=(BINDING, OBJECT, CARD))
        with patch.object(native_video.VideoModel, "predict", return_value=prediction):
            original = self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        ids = [row["title"] for row in original["observations"]]
        self.assertEqual(len(ids), 2)
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        request = self.call("analyze", edits=AREA, payload={"review_only": True})
        with patch.object(native_video.VideoModel, "predict", side_effect=AssertionError("unexpected prediction")):
            result = self.call("ingest", payload=batch(request["job"], [frame(100), frame(200)]))
        self.assertEqual(result["verified_proposals"], ids)
        self.assertEqual(result["ingested"], 0)
        self.assertFalse(result.get("can_recheck", False))
        self.assertNotIn("job", self.call("analyze", edits=AREA, payload={"review_only": True}))
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)

    def test_recheck_cannot_bypass_an_open_confirmation(self):
        self.prepare_recheck()
        writes = self.repo.writes
        pending = self.call("review-area", edits=AREA)
        self.assertIn("confirmation", pending)
        self.assertFalse(pending.get("can_recheck", False))
        result = self.call("analyze", edits=AREA, payload={"review_only": True})
        self.assertNotIn("job", result)
        self.assertEqual(self.repo.writes, writes)

    def test_recheck_rejects_changed_frames_counts_and_descriptor(self):
        for change in ("frame", "count", "scope", "extra"):
            with self.subTest(change=change):
                self.video.close()
                self.setUp()
                self.prepare_recheck()
                before = self.repo.read(GAME, "video")
                writes = self.repo.writes
                request = self.call("analyze", edits=AREA, payload={"review_only": True})
                job = request["job"]
                data = batch(job, [frame(100), frame(200)])
                if change == "frame":
                    data["frames"][0] = frame(100, luma=31)
                elif change == "count":
                    data["processed_frames"] = 3
                elif change == "scope":
                    data["scope_id"] = "0" * 32
                else:
                    data["review_only"] = True
                result = self.call("ingest", payload=data)
                self.assertNotEqual(result["status_code"], "analyzed")
                self.assertNotIn("verified_proposals", result)
                self.assertFalse(result.get("can_recheck", False))
                self.assertEqual(self.repo.read(GAME, "video"), before)
                self.assertEqual(self.repo.writes, writes)
                self.assertFalse(self.storage.leases)

    def test_recheck_revocation_cancel_and_changed_snapshot_do_not_restore_access(self):
        self.prepare_recheck()
        before = self.repo.writes
        self.assertNotIn("job", self.call("analyze", edits=AREA, payload={"review_only": False}))
        self.assertTrue(self.call("refresh")["can_recheck"])
        job = self.call("analyze", edits=AREA, payload={"review_only": True})["job"]
        self.call("cancel-job")
        self.assertEqual(self.call("cancel-job", job["job_id"])["released"], True)
        self.assertNotIn("job", self.call("analyze", edits=AREA, payload={"review_only": True}))
        self.assertNotEqual(self.call("ingest", payload=batch(job, [frame(100), frame(200)]))["status_code"],
                            "analyzed")
        self.assertEqual(self.repo.writes, before)
        self.call("leave")
        self.assertNotIn("job", self.call("analyze", edits=AREA, payload={"review_only": True}))
        self.assertFalse(self.call("refresh")["region_authorized"])
        self.assertEqual(self.repo.writes, before)

    def test_recheck_rejects_same_revision_content_change_and_game_switch(self):
        self.prepare_recheck()
        revision, state = self.repo.read(GAME, "video")
        state["features"][0]["frame"]["luma"][0] = 31
        self.repo.rows[GAME, "video"] = revision, state
        writes = self.repo.writes
        result = self.call("analyze", edits=AREA, payload={"review_only": True})
        self.assertNotIn("job", result)
        self.assertFalse(result.get("can_recheck", False))
        self.assertEqual(self.repo.read(GAME, "video"), (revision, state))
        self.assertEqual(self.repo.writes, writes)
        self.assertNotIn("job", self.call("analyze", edits=AREA, game=OTHER,
                                          payload={"review_only": True}))
        self.assertNotIn("job", self.call("analyze", edits=AREA, payload={"review_only": True}))
        self.assertEqual(self.repo.writes, writes)

    def test_local_review_after_navigation_requires_relinked_evidence(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.call("leave")
        before = self.repo.writes
        edits = {"annotation_time": "100", "annotation_value": json.dumps(LINK)}
        self.assertEqual(self.call("save-annotation", edits=edits)["status_code"], "source_required")
        self.assertEqual(self.repo.writes, before)
        self.call("select-storage", "0")
        self.call("relink", payload={"path": "/private/clip.mp4", "clip_sha256": SHA})
        self.assertFalse(self.call("refresh")["region_authorized"])
        self.assertEqual(self.repo.writes, before + 1)
        # Relinking clears the region and local evidence. It cannot authorize capture.
        self.assertEqual(self.call("save-annotation", edits=edits)["status_code"], "source_required")
        self.assertEqual(self.repo.writes, before + 1)
        token = self.call("review-area", edits=AREA)["confirmation"]["token"]
        self.assertTrue(self.call("confirm-review", token, edits=AREA)["region_authorized"])
        self.assertEqual(self.repo.writes, before + 2)
        self.assertEqual(self.call("save-annotation", edits=edits)["status_code"], "source_required")
        self.assertEqual(self.repo.writes, before + 2)
        job = self.call("analyze", edits=AREA)["job"]
        self.assertEqual(self.call("ingest", payload=batch(job, [frame(100), frame(200)]))["ingested"], 2)
        self.assertEqual(self.repo.writes, before + 3)
        self.assertEqual(self.call("save-annotation", edits=edits)["status_code"], "saved")
        self.assertEqual(self.repo.writes, before + 4)
        selected = self.select_evidence()
        self.call("leave")
        before = self.repo.writes
        self.assertEqual(self.call("reject-observation", "0", payload={
            "proposal_id": selected["proposal_id"], "receipt": selected["receipt"]})["status_code"], "changed")
        self.assertEqual(self.repo.writes, before)

    def test_new_session_cannot_review_unproven_local_features(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.video.close()
        self.video = NativeVideo(clock=lambda: self.now, storage=self.storage)
        self.call("select-clip", "0")
        self.call("select-storage", "0")
        self.call("relink", payload={"path": "/private/clip.mp4", "clip_sha256": SHA})
        before = self.repo.writes
        view = self.call("save-annotation", edits={"annotation_time": "100", "annotation_value": json.dumps(LINK)})
        self.assertEqual(view["status_code"], "source_required")
        self.assertEqual(self.repo.writes, before)
        self.assertFalse(view["region_authorized"])
        first = self.call("review-area", edits=AREA)["confirmation"]
        self.call("confirm-review", first["token"], edits=AREA)
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.assertEqual(self.call("save-annotation", edits={"annotation_time": "100",
                         "annotation_value": json.dumps(LINK)})["status_code"], "saved")

    def test_video_step_summaries_use_fixed_original_actions(self):
        from unittest.mock import patch

        with patch.object(self.repo, "write", wraps=self.repo.write) as write:
            self.authorize()
            job = self.call("analyze", edits=AREA)["job"]
            self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
            self.call("save-annotation", edits={"annotation_time": "100", "annotation_value": json.dumps(LINK)})
            self.review_evidence("reject-observation")
        self.assertEqual([call.args[-1] for call in write.call_args_list],
                         ["video:add-clip", "video:review-area", "video:analyze",
                          "video:save-annotation", "video:reject-observation"])

    def test_batch_add_commits_once_without_restoring_authorization(self):
        self.authorize()
        before = self.repo.writes
        clips = [{"path": "/private/one.mp4", "clip_sha256": SHA},
                 {"path": "/private/two.mp4", "clip_sha256": SHA}]
        view = self.call("add-clips", edits={"clip_start": "100", "clip_end": "900"},
                         payload={"clips": clips})
        self.assertEqual(view["status_code"], "saved")
        self.assertEqual(self.repo.writes, before + 1)
        rows = self.repo.read(GAME, "video")[1]["clips"]
        self.assertEqual([r["path"] for r in rows[-2:]], [c["path"] for c in clips])
        self.assertTrue(all(r["area"] is None and r["masks"] == [] for r in rows[-2:]))
        self.assertTrue(all((GAME, r["id"]) in self.storage.bound for r in rows[-2:]))
        self.assertFalse(view["region_authorized"])

    def test_invalid_batch_never_writes_or_binds(self):
        before = self.repo.writes
        for clips in ([], [{"path": "/private/one.mp4", "clip_sha256": SHA}],
                      [{"path": "/private/one.mp4", "clip_sha256": SHA}] * 2):
            with self.subTest(clips=clips):
                view = self.call("add-clips", edits={"clip_start": "0", "clip_end": "1000"},
                                 payload={"clips": clips})
                self.assertEqual(view["status_code"], "invalid")
                self.assertEqual(self.repo.writes, before)
                self.assertFalse(self.storage.bound)

    def test_uncertain_batch_write_is_not_retried_or_bound(self):
        original = self.repo.write
        calls = []
        def uncertain(*args, **kwargs):
            calls.append(args[1])
            original(*args, **kwargs)
            raise OSError("synthetic")
        with patch.object(self.repo, "write", side_effect=uncertain):
            view = self.call("add-clips", edits={"clip_start": "0", "clip_end": "1000"},
                             payload={"clips": [{"path": "/private/a.mp4", "clip_sha256": SHA},
                                                {"path": "/private/b.mp4", "clip_sha256": SHA}]})
        self.assertEqual(view["status_code"], "save_uncertain")
        self.assertEqual(calls, ["video"])
        self.assertEqual(len(self.repo.read(GAME, "video")[1]["clips"]), 2)
        self.assertFalse(self.storage.bound)

    def test_real_batch_validates_every_file_before_one_write(self):
        with TemporaryDirectory() as root:
            directory = Path(root).resolve(strict=True)
            repository = StudioRepository(directory, registered_roots=(directory,))
            game = repository.create_game("Synthetic batch")
            paths = [directory / "one.avi", directory / "two.avi"]
            data = synthetic_avi()
            for path in paths:
                path.write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            clips = [{"path": str(path), "clip_sha256": digest} for path in paths]
            video = NativeVideo(clock=lambda: self.now)

            def add(items):
                return video.handle("workspace_video", {"action": "add-clips", "value": "",
                    "edits": {"clip_start": "0", "clip_end": "1000"}, "language": "en-US",
                    "game_id": game, "payload": {"clips": items}}, repository=repository)

            bad = [clips[0], dict(clips[1], clip_sha256="b" * 64)]
            self.assertEqual(add(bad)["status_code"], "invalid")
            self.assertEqual(repository.read(game, "video"), (0, None))
            self.assertEqual(add(clips)["status_code"], "saved")
            revision, value = repository.read(game, "video")
            self.assertEqual(revision, 1)
            self.assertEqual([row["sha256"] for row in value["clips"]], [digest, digest])
            self.assertEqual([row["path"] for row in value["clips"]], list(map(str, paths)))
            video.close()

    def test_batch_does_not_write_while_decoder_owns_a_lease(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        before = self.repo.writes
        view = self.call("add-clips", edits={"clip_start": "0", "clip_end": "1000"},
                         payload={"clips": [{"path": "/private/a.mp4", "clip_sha256": SHA},
                                            {"path": "/private/b.mp4", "clip_sha256": SHA}]})
        self.assertEqual(view["status_code"], "busy")
        self.assertEqual(self.repo.writes, before)
        self.assertTrue(self.storage.leases)
        self.assertEqual(self.call("cancel-job", job["job_id"]), {"released": True})

    def test_authorization_and_complete_batch_are_bound_and_cancelled(self):
        self.call("add-clip", edits={"video_path": "/private/clip.mp4", "clip_start": "0",
                                     "clip_end": "1000"}, payload={"clip_sha256": SHA})
        self.assertNotIn("job", self.call("analyze", edits=AREA))
        first = self.call("review-area", edits=AREA)
        changed = {**AREA, "region_right": "90"}
        self.assertFalse(self.call("review-area", edits=changed,
                                   payload={"confirm": first["confirmation"]["token"]})["region_authorized"])
        confirm = self.call("review-area", edits=AREA)["confirmation"]["token"]
        self.assertTrue(self.call("review-area", edits=AREA, payload={"confirm": confirm})["region_authorized"])
        job = self.call("analyze", edits=AREA)["job"]
        before = self.repo.writes
        self.call("cancel-job")
        result = self.call("ingest", payload=batch(job, [frame(100)]))
        self.assertNotIn("ingested", result)
        self.assertEqual(self.repo.writes, before)
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload={**batch(job, [frame(100)]), "complete": False})
        self.assertEqual(self.repo.writes, before)
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload={**batch(job, [frame(100)]), "clip_sha256": "b" * 64})
        self.assertEqual(self.repo.writes, before)

    def test_expired_cross_game_and_paused_jobs_cannot_commit(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        before = self.repo.writes
        self.assertEqual(self.call("pause")["job_control"], {"job_id": job["job_id"], "paused": True})
        self.call("ingest", payload=batch(job, [frame(100)]))
        self.assertEqual(self.repo.writes, before)
        job = self.call("analyze", edits=AREA)["job"]
        self.now += 1801
        self.call("ingest", payload=batch(job, [frame(100)]))
        self.assertEqual(self.repo.writes, before)
        job = self.call("analyze", edits=AREA)["job"]
        self.call("seek", "0.5", game=OTHER)
        self.call("ingest", payload=batch(job, [frame(100)]))
        self.assertEqual(self.repo.writes, before)
        self.assertEqual(self.repo.read(OTHER, "video"), (0, None))

    def test_manual_review_export_reload_and_prediction_without_original(self):
        view = self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        result = self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.assertEqual(result["ingested"], 2)
        self.call("save-configuration", edits={"configuration_name": "Move",
                                               "configuration_value": json.dumps(LINK)})
        config = self.call("select-configuration", "0")["configurations"][0]["detail"]
        for at in ("100", "200"):
            self.call("save-annotation", edits={"annotation_time": at, "annotation_label": config})
        self.call("export", edits={"transfer_path": "/export/video.json"})
        data = self.repo.exports["/export/video.json"]
        self.assertNotIn(b"/private/clip.mp4", data)
        self.assertNotIn(b"/export/video.json", data)
        first = self.call("reload", edits={"transfer_path": "/export/video.json"})
        self.assertIn("confirmation", first)
        count = self.repo.writes
        self.call("reload", edits={"transfer_path": "/export/video.json"},
                  payload={"confirm": first["confirmation"]["token"],
                           "trusted_sha256": first["confirmation"]["trusted_sha256"]})
        self.assertEqual(self.repo.writes, count + 1)
        # A new controller can use persisted numerical evidence without opening a clip.
        self.video = NativeVideo(clock=lambda: self.now, storage=self.storage)
        self.call("select-clip", "0")
        evidence_id = self.repo.read(GAME, "video")[1]["features"][0]["evidence_id"]
        prediction = self.call("predict", payload={"evidence_id": evidence_id})["prediction"]
        self.assertEqual(prediction["status"], "predicted")
        self.assertEqual(prediction["label"], [BINDING, OBJECT, CARD])

    def test_rejection_and_corrupt_or_foreign_import_do_not_write(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.call("save-annotation", edits={"annotation_time": "100",
                                           "annotation_value": json.dumps(LINK)})
        self.review_evidence("reject-observation")
        result = self.call("predict", payload={"clip_id": job["clip_id"], "clip_sha256": SHA,
                           "scope_id": job["scope_id"], "authorization_id": job["authorization_id"],
                           "frame": frame(300)})
        self.assertEqual(result["prediction"]["status"], "insufficient")
        self.call("export", edits={"transfer_path": "/export/video.json"})
        before = self.repo.writes
        self.call("reload", edits={"transfer_path": "/export/video.json"}, game=OTHER)
        self.repo.exports["bad"] = b'{"body":{},"sha256":"bad"}'
        self.call("reload", edits={"transfer_path": "bad"})
        self.assertEqual(self.repo.writes, before)
        self.call("delete-original", value="anything")
        self.assertEqual(self.repo.writes, before)

    def test_capacity_budget_and_processed_counts(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.assertEqual(job["review_budget"], 48)
        frames = [frame(i) for i in range(48)]
        result = self.call("ingest", payload=batch(job, frames, 1200))
        self.assertEqual(result["analysis_counts"], {"processed": 1200, "retained": 48})
        self.assertIn("1200", result["status"])
        self.assertIn("48", result["status"])
        before = self.repo.writes
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100)], 1200))
        self.assertEqual(self.repo.writes, before)
        # Fill the remaining capacity in bounded, complete batches.
        for start in (48, 96, 144, 192, 240):
            job = self.call("analyze", edits=AREA)["job"]
            self.assertEqual(job["review_budget"], min(48, 256 - start))
            result = self.call("ingest", payload=batch(job, [frame(i) for i in
                range(start, min(start + 48, 256))]))
            self.assertEqual(result["ingested"], min(48, 256 - start))
        before = self.repo.writes
        result = self.call("analyze", edits=AREA)
        self.assertNotIn("job", result)
        self.assertFalse(result["can_analyze"])
        self.assertIn("capacity", result["status"])
        self.assertEqual(self.repo.writes, before)

    def test_session_permit_and_import_trust_do_not_survive_navigation(self):
        self.authorize()
        self.video.close()
        self.call("select-clip", "0")
        self.assertNotIn("job", self.call("analyze", edits=AREA))
        self.call("select-storage", "0")
        self.call("relink", payload={"clip_sha256": SHA, "path": "/private/clip.mp4"})
        first = self.call("review-area", edits=AREA)
        self.call("confirm-review", first["confirmation"]["token"], edits=AREA)
        job = self.call("analyze", edits=AREA)["job"]
        # Editing the bound region, path or range revokes the active job.
        for changed in ({**AREA, "region_right": "90"}, {"video_path": "/private/other.mp4"},
                        {"clip_start": "0", "clip_end": "900"}):
            view = self.call("refresh", edits=changed)
            if job is not None:
                self.assertEqual(view["stop_jobs"], [{"job_id": job["job_id"], "kind": "analysis"}])
                self.assertTrue(self.storage.leases)
                # The synthetic decoder has now stopped. Only its own acknowledgement releases it.
                self.assertEqual(self.call("cancel-job", "b" * 32), {"released": False})
                self.assertTrue(self.storage.leases)
                self.assertEqual(self.call("cancel-job", job["job_id"]), {"released": True})
                self.assertFalse(self.storage.leases)
                job = None
            else:
                self.assertEqual(view["stop_jobs"], [])
            self.assertNotIn("job", self.call("analyze", edits=AREA))
            first = self.call("review-area", edits=AREA)
            view = self.call("confirm-review", first["confirmation"]["token"], edits=AREA)
            self.assertTrue(view["region_authorized"])
        self.call("leave")
        self.assertNotIn("job", self.call("analyze", edits=AREA))
        self.call("export", edits={"transfer_path": "/export/video.json"})
        before = self.repo.writes
        first = self.call("reload", edits={"transfer_path": "/export/video.json"})
        self.call("confirm-review", first["confirmation"]["token"])
        self.assertEqual(self.repo.writes, before)

    def test_video_writes_bind_the_exact_previous_snapshot(self):
        with patch.object(self.repo, "write", wraps=self.repo.write) as write:
            first = self.call("add-clip", edits={"video_path": "/private/first.mp4",
                "clip_start": "0", "clip_end": "1000"}, payload={"clip_sha256": SHA})
            self.assertEqual(first["status_code"], "saved")
            _, previous = self.repo.read(GAME, "video")
            second = self.call("add-clip", edits={"video_path": "/private/second.mp4",
                "clip_start": "0", "clip_end": "1000"}, payload={"clip_sha256": "b" * 64})
            self.assertEqual(second["status_code"], "saved")
            self.assertEqual(write.call_count, 2)
            self.assertIsNone(write.call_args_list[0].kwargs["expected_value"])
            self.assertEqual(write.call_args_list[1].kwargs["expected_value"], previous)


    def test_catalogue_names_use_knowledge_limits_and_stable_ids(self):
        document = self.repo.knowledge[GAME]
        manual = GameKnowledge.from_dict(document["manual"])
        catalogue = GameKnowledge.from_dict(document["catalogue"])
        for store, prefix in ((manual, "6"), (catalogue, "7")):
            store.create_record(prefix * 32, {"name": "物" * 129}, confirmed=True)
            store.create_record(prefix + "a", {"name": "長" * 200}, confirmed=True)
            store.create_record(prefix + "b", {"name": "短名"}, confirmed=True)
            before = store.to_dict()
            with self.assertRaises(ValueError):
                store.create_record(prefix + "c", {"name": "長" * 201}, confirmed=True)
            self.assertEqual(store.to_dict(), before)
        document["manual"], document["catalogue"] = manual.to_dict(), catalogue.to_dict()
        knowledge = NativeVideo._knowledge(self.repo, GAME)
        for kind, prefix in (("object_id", "6"), ("card_id", "7")):
            self.assertEqual(knowledge[kind][prefix * 32], "物" * 129)
            self.assertEqual(knowledge[kind][prefix + "a"], "長" * 200)
        self.assertEqual(knowledge["binding_id"][BINDING], "Move")
        with self.assertRaises(ValueError):
            Binding(BINDING, "動" * 129, (Stroke((Control("keyboard", "A"),), 100),))
        rows = self.call("refresh", edits={"catalog_query": "短名"})["catalog"]
        self.assertEqual({(r["status"], r["detail"], r["title"]) for r in rows},
                         {("object_id", "6b", "短名"), ("card_id", "7b", "短名")})
        for i, row in enumerate(rows):
            selected = self.call("select-catalog", str(i), edits={"catalog_query": "短名"})
            self.assertEqual(selected["selected_" + row["status"]], row["detail"])

    def test_dotted_knowledge_ids_are_scoped_and_binding_ids_cannot_be_forged(self):
        document = self.repo.knowledge[GAME]
        for domain, dotted, short in (("manual", "object.v1", "obj"),
                                      ("catalogue", "card.v1", "card")):
            store = GameKnowledge.from_dict(document[domain])
            store.create_record(dotted, {"name": "長名" * 100}, confirmed=True)
            store.create_record(short, {"name": "短名"}, confirmed=True)
            document[domain] = store.to_dict()
        knowledge = NativeVideo._knowledge(self.repo, GAME)
        self.assertEqual(knowledge["object_id"]["object.v1"], "長名" * 100)
        self.assertEqual(knowledge["card_id"]["card.v1"], "長名" * 100)
        self.assertEqual(knowledge["object_id"]["obj"], "短名")
        self.assertEqual(knowledge["card_id"]["card"], "短名")
        link = NativeVideo._link({"binding_id": BINDING, "object_id": "object.v1",
                                  "card_id": "card.v1"}, 0, knowledge)
        self.assertEqual((link.binding_id, link.object_id, link.card_id, link.input_ms),
                         (BINDING, "object.v1", "card.v1", 0))
        rows = self.call("refresh", edits={"catalog_query": "短名"})["catalog"]
        self.assertEqual({(r["status"], r["detail"]) for r in rows},
                         {("object_id", "obj"), ("card_id", "card")})
        # Even a forged lookup entry must not admit a dotted binding identifier.
        forged = copy.deepcopy(knowledge)
        forged["binding_id"]["binding.fake"] = "Forged"
        for binding in ("binding.fake", "missing", 1, False):
            with self.subTest(binding=binding), self.assertRaises(ValueError):
                NativeVideo._link({"binding_id": binding, "object_id": "object.v1",
                                   "card_id": "card.v1"}, 0, forged)
        with self.assertRaises(ValueError):
            Binding("binding.fake", "Forged", (Stroke((Control("keyboard", "A"),), 100),))
        for invalid in ("bad..id/other", ".leading", "x" * 64 + ".v", "absent.v1"):
            with self.subTest(object_id=invalid), self.assertRaises(ValueError):
                NativeVideo._link({"binding_id": BINDING, "object_id": invalid,
                                   "card_id": "card.v1"}, 0, knowledge)


    def test_real_video_write_rejects_same_revision_different_content(self):
        # Two valid stores share a game identity and revision but have different video data.
        with TemporaryDirectory() as temporary:
            root, branch = Path(temporary) / "root", Path(temporary) / "branch"
            root.mkdir()
            branch.mkdir()
            # Resolve Windows short-name temporary paths before recording file identities.
            root = root.resolve(strict=True)
            branch = branch.resolve(strict=True)
            repository = StudioRepository(root, registered_roots=(root,))
            game = repository.create_game("Synthetic")
            target = root / ".shadowplayer-studio" / game / "learning.spdb"
            other = branch / ".shadowplayer-studio" / game / "learning.spdb"
            other.parent.mkdir(parents=True)
            other.write_bytes(target.read_bytes())
            branch_repo = StudioRepository(branch, registered_roots=(branch,))
            initial = native_video._empty()
            replacement = copy.deepcopy(initial)
            replacement["clips"].append({"id": "8" * 32, "sha256": SHA,
                "path": str(branch / "other.avi"), "start": 0, "end": 1000,
                "masks": [], "area": None})
            repository.write(game, "video", 0, initial, "video:add-clip")
            branch_repo.write(game, "video", 0, replacement, "video:add-clip")
            self.assertEqual(repository.read(game, "video"), (1, initial))
            self.assertEqual(branch_repo.read(game, "video"), (1, replacement))
            media = root / "synthetic.avi"
            media.write_bytes(synthetic_avi())
            digest = hashlib.sha256(media.read_bytes()).hexdigest()
            self.video = NativeVideo(clock=lambda: self.now)
            original = repository.write
            calls = []

            def replace_before_write(*args, **kwargs):
                calls.append(kwargs["expected_value"])
                target.write_bytes(other.read_bytes())
                return original(*args, **kwargs)

            with patch.object(repository, "write", side_effect=replace_before_write):
                view = self.video.handle("workspace_video", {"action": "add-clip", "value": "",
                    "edits": {"video_path": str(media), "clip_start": "0", "clip_end": "1000"},
                    "language": "en-US", "game_id": game,
                    "payload": {"clip_sha256": digest}}, repository=repository)
            self.assertEqual(calls, [initial], f"pre-write status: {view['status_code']}")
            self.assertEqual(view["status_code"], "save_uncertain")
            self.assertFalse(view["region_authorized"])
            self.assertIsNone(self.video._permit)
            self.assertEqual(repository.read(game, "video"), (1, replacement))
            self.video.close()


    def test_real_repository_uses_game_scoped_knowledge(self):
        with TemporaryDirectory() as root:
            directory = Path(root).resolve(strict=True)
            repository = StudioRepository(directory, registered_roots=(directory,))
            media = directory / "synthetic.avi"
            media.write_bytes(synthetic_avi())
            digest = hashlib.sha256(media.read_bytes()).hexdigest()
            self.video = NativeVideo(clock=lambda: self.now)
            game = repository.create_game("Synthetic")
            knowledge = knowledge_document(game)
            repository.write(game, "knowledge", 0, knowledge, "knowledge:save")

            def call(action, edits=None, payload=None, value=""):
                return self.video.handle("workspace_video", {"action": action, "value": value,
                    "edits": edits or {}, "language": "en-US", "game_id": game,
                    "payload": payload or {}}, repository=repository)

            added = call("add-clip", {"video_path": str(media), "clip_start": "0",
                                      "clip_end": "1000"}, {"clip_sha256": digest})
            self.assertEqual(added["status_code"], "saved")
            first = call("review-area", AREA)
            call("confirm-review", AREA, value=first["confirmation"]["token"])
            job = call("analyze", AREA)["job"]
            self.assertEqual(call("ingest", payload=batch(job, [frame(100), frame(200)]))["ingested"], 2)
            call("save-annotation", {"annotation_time": "100", "annotation_value": json.dumps(LINK)})
            call("save-annotation", {"annotation_time": "200", "annotation_value": json.dumps(LINK)})
            evidence_id = repository.read(game, "video")[1]["features"][0]["evidence_id"]
            prediction = call("predict", payload={"evidence_id": evidence_id})["prediction"]
            self.assertEqual(prediction["label"], [BINDING, OBJECT, CARD])
            self.assertEqual(repository.read(game, "knowledge"), (1, knowledge))
            view = call("select-storage", value="0")
            self.assertEqual(view["storage_items"][0]["size"], str(media.stat().st_size))
            self.assertFalse(view["can_delete_original"])
            archive = directory / "reviewed.spvideo"
            call("export", {"transfer_path": str(archive)})
            view = call("refresh")
            self.assertTrue(view["can_delete_original"])
            challenge = call("review-delete", value="0")["confirmation"]
            call("cancel-review", value=challenge["token"])
            self.assertTrue(media.exists())
            preview = call("seek", AREA, value="0.5")["preview_job"]
            call("finish-preview", value=preview["job_id"])
            self.video.close()

    def test_real_inventory_export_readback_and_two_cancelled_delete_stages(self):
        with TemporaryDirectory() as root:
            directory = Path(root).resolve(strict=True)
            repository = StudioRepository(directory, registered_roots=(directory,))
            other = repository.create_game("Synthetic other")
            game = repository.create_game("Synthetic target")
            repository.write(game, "knowledge", 0, knowledge_document(game), "knowledge:save")
            original, other_file = directory / "target.avi", directory / "other.avi"
            original.write_bytes(synthetic_avi(48))
            other_file.write_bytes(synthetic_avi(64))
            hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (original, other_file)}
            self.video = NativeVideo(clock=lambda: self.now)

            def call(action, edits=None, payload=None, value="", owner=game):
                return self.video.handle("workspace_video", {"action": action, "value": value,
                    "edits": edits or {}, "language": "en-US", "game_id": owner,
                    "payload": payload or {}}, repository=repository)

            def add(path, owner):
                return call("add-clip", {"video_path": str(path), "clip_start": "0", "clip_end": "1000"},
                            {"clip_sha256": hashes[path]}, owner=owner)

            self.assertEqual(add(other_file, other)["status_code"], "saved")
            self.assertEqual(add(original, game)["status_code"], "saved")
            first = call("review-area", AREA)
            self.assertTrue(call("confirm-review", AREA, value=first["confirmation"]["token"])["region_authorized"])
            job = call("analyze", AREA)["job"]
            self.assertEqual(call("ingest", payload=batch(job, [frame(100), frame(200)]))["ingested"], 2)
            for at in ("100", "200"):
                self.assertEqual(call("save-annotation", {"annotation_time": at,
                    "annotation_value": json.dumps(LINK)})["status_code"], "saved")
            selected = call("select-storage", value="0")
            self.assertEqual(selected["reference_pending"], 1)
            before = repository.read(game, "video")
            checked = call("check-reference", {"transfer_path": str(other_file)}, {"path": str(other_file)})
            self.assertEqual((checked["status_code"], checked["reference_pending"]), ("ready", 0))
            self.assertEqual(repository.read(game, "video"), before)
            archive = directory / "reviewed.spvideo"
            self.assertEqual(call("export", {"transfer_path": str(archive)})["status_code"], "saved")
            data = repository.read_import(str(archive))
            self.assertEqual(data, archive.read_bytes())
            self.assertTrue(call("refresh")["can_delete_original"])
            first = call("review-delete", value="0")["confirmation"]
            self.assertEqual(first["details"]["stage"], 1)
            call("cancel-review", value=first["token"])
            self.assertTrue(original.exists())
            self.assertNotIn("confirmation", call("confirm-review", value=first["token"]))
            # Rejecting a replay clears volatile inventory. Verify it again
            # explicitly before requesting a new independent review.
            self.assertEqual(call("refresh")["reference_pending"], 1)
            checked = call("check-reference", {"transfer_path": str(other_file)}, {"path": str(other_file)})
            self.assertEqual((checked["status_code"], checked["reference_pending"]), ("ready", 0))
            self.assertTrue(checked["can_delete_original"])
            self.assertEqual(repository.read(game, "video"), before)
            first = call("review-delete", value="0")["confirmation"]
            self.assertEqual(first["details"]["stage"], 1)
            second = call("confirm-review", value=first["token"])["confirmation"]
            self.assertEqual(second["details"]["stage"], 2)
            self.assertNotEqual(first["token"], second["token"])
            call("cancel-review", value=second["token"])
            self.assertNotIn("confirmation", call("confirm-review", value=second["token"]))
            self.assertEqual(repository.read(game, "video"), before)
            self.assertTrue(original.exists())
            self.assertTrue(other_file.exists())
            # Importing a verified archive revokes session bindings and inventory.
            reload = call("reload", {"transfer_path": str(archive)})["confirmation"]
            reloaded = call("confirm-review", {"transfer_path": str(archive)},
                            {"trusted_sha256": reload["trusted_sha256"]}, value=reload["token"])
            self.assertEqual(reloaded["status_code"], "saved")
            view = call("select-storage", value="0")
            self.assertFalse(view["can_delete_original"])
            self.assertNotIn("confirmation", call("review-delete", value="0"))
            self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), hashes[original])
            self.assertEqual(hashlib.sha256(other_file.read_bytes()).hexdigest(), hashes[other_file])
            self.video.close()

    def test_review_preview_preserves_unicode_and_every_mask_in_all_languages(self):
        path = "/私人/遊戲 畫面.mp4"
        self.call("add-clip", edits={"video_path": path, "clip_start": "100", "clip_end": "900"},
                  payload={"clip_sha256": SHA})
        for left, top, right, bottom in ((1, 2, 5, 8), (10, 12, 20, 25)):
            self.call("add-mask", edits={"mask_left": str(left), "mask_top": str(top),
                                         "mask_right": str(right), "mask_bottom": str(bottom)})
        words = {"en-US": "Source path", "en-GB": "Source path", "zh-HK": "來源路徑",
                 "zh-TW": "來源路徑", "zh-CN": "来源路径"}
        for language, source_label in words.items():
            with self.subTest(language=language):
                view = self.call("review-area", edits=AREA, language=language)
                token = view["confirmation"]["token"]
                self.assertEqual(view["review_path"], path)
                detail = view["review_detail"]
                for text in (source_label, path, SHA, GAME, "100", "900", "(0, 0, 100, 100)",
                             "(1, 2, 5, 8)", "(10, 12, 20, 25)"):
                    self.assertIn(text, detail)
                self.assertNotIn("\\u", detail)
                self.call("cancel-review", token, language=language)
                self.assertNotIn("confirmation", self.call("confirm-review", token, edits=AREA,
                                                            language=language))
                self.assertFalse(self.call("refresh")["region_authorized"])

    def test_review_tokens_cannot_survive_mask_changes_expiry_or_stale_cancel(self):
        self.call("add-clip", edits={"video_path": "/私人/clip.mp4", "clip_start": "0",
                                     "clip_end": "1000"}, payload={"clip_sha256": SHA})
        first = self.call("review-area", edits=AREA)["confirmation"]["token"]
        self.call("add-mask", edits={"mask_left": "1", "mask_top": "2",
                                     "mask_right": "5", "mask_bottom": "8"})
        self.assertFalse(self.call("confirm-review", first, edits=AREA)["region_authorized"])
        current = self.call("review-area", edits=AREA)["confirmation"]["token"]
        view = self.call("cancel-review", first)
        self.assertEqual(view["review_token"], current)
        self.now += 120
        self.assertEqual(self.call("refresh")["review_token"], "")
        self.assertFalse(self.call("confirm-review", current, edits=AREA)["region_authorized"])

    def test_import_preview_requires_exact_file_trust_and_unchanged_bytes(self):
        self.authorize()
        path = "/匯入/審閱.json"
        self.call("export", edits={"transfer_path": path})
        words = {"en-US": "reviewer identity", "en-GB": "reviewer identity", "zh-HK": "審閱者身分",
                 "zh-TW": "檢視者身分", "zh-CN": "审阅者身份"}
        for language, warning in words.items():
            with self.subTest(language=language):
                view = self.call("reload", edits={"transfer_path": path}, language=language)
                self.assertEqual(view["review_path"], path)
                self.assertIn(path, view["review_detail"])
                self.assertIn(warning, view["review_detail"])
                self.assertIn(view["confirmation"]["trusted_sha256"], view["review_detail"])
                self.call("cancel-review", view["confirmation"]["token"])
        view = self.call("reload", edits={"transfer_path": path})["confirmation"]
        before = self.repo.writes
        self.call("confirm-review", view["token"])
        self.assertEqual(self.repo.writes, before)
        view = self.call("reload", edits={"transfer_path": path})["confirmation"]
        self.repo.exports[path] += b"\n"
        self.call("confirm-review", view["token"], edits={"transfer_path": path},
                  payload={"trusted_sha256": view["trusted_sha256"]})
        self.assertEqual(self.repo.writes, before)
        self.call("confirm-review", view["token"], edits={"transfer_path": path},
                  payload={"trusted_sha256": view["trusted_sha256"]})
        self.assertEqual(self.repo.writes, before)

    def test_preview_rejects_control_characters_in_paths(self):
        for bad in ("/clip\nSource path: forged", "/clip\tname", "/clip\u202ename", "/clip\u0085name"):
            with self.subTest(path=repr(bad)):
                before = self.repo.writes
                view = self.call("add-clip", edits={"video_path": bad, "clip_start": "0",
                                                   "clip_end": "1000"}, payload={"clip_sha256": SHA})
                self.assertEqual(self.repo.writes, before)
                self.assertNotIn("confirmation", self.call("review-area", edits=AREA))
                self.assertEqual(view["clips"], [])

    def test_relink_rejects_control_characters_without_changing_source(self):
        self.authorize()
        self.call("select-storage", "0")
        before = self.repo.writes
        for path in ("/clip\nforged", "/clip\tname", "/clip\u202ename"):
            with self.subTest(path=repr(path)):
                self.call("relink", payload={"clip_sha256": SHA, "path": path})
                self.assertEqual(self.repo.writes, before)
                self.assertEqual(self.repo.read(GAME, "video")[1]["clips"][0]["path"], "/private/clip.mp4")

    def test_inventory_checks_only_explicit_registered_file_without_binding_or_writing(self):
        self.storage.inventory_mode = True
        self.call("add-clip", edits={"video_path": "/other/clip.mp4", "clip_start": "0",
                                     "clip_end": "1000"}, payload={"clip_sha256": SHA}, game=OTHER)
        self.call("add-clip", edits={"video_path": "/private/clip.mp4", "clip_start": "0",
                                     "clip_end": "1000"}, payload={"clip_sha256": SHA})
        view = self.call("select-storage", "0")
        self.assertEqual((view["reference_pending"], view["reference_suggestion"]), (1, "clip.mp4"))
        self.assertFalse(view["can_delete_original"])
        before = self.repo.writes
        checked = self.call("check-reference", edits={"transfer_path": "/other/clip.mp4"},
                            payload={"path": "/other/clip.mp4"})
        self.assertEqual(checked["status_code"], "ready")
        self.assertEqual((checked["reference_pending"], checked["reference_suggestion"]), (0, ""))
        self.assertFalse(checked["can_delete_original"])
        self.assertEqual(len(self.storage.bound), 1)
        self.assertEqual(self.repo.writes, before)
        self.assertIn("new name", checked["status"])
        # A matching digest at a different path is not a registered reference.
        bad = self.call("check-reference", edits={"transfer_path": "/elsewhere/clip.mp4"},
                        payload={"path": "/elsewhere/clip.mp4"})
        self.assertNotEqual(bad["status_code"], "ready")
        self.assertFalse(self.storage.inventory)
        self.assertEqual(len(self.storage.bound), 1)
        self.assertEqual(self.repo.writes, before)
        self.assertEqual(self.call("refresh")["reference_pending"], 1)

    def test_inventory_same_path_shared_reference_never_allows_deletion(self):
        self.storage.inventory_mode = True
        for game in (OTHER, GAME):
            self.call("add-clip", edits={"video_path": "/shared/clip.mp4", "clip_start": "0",
                                         "clip_end": "1000"}, payload={"clip_sha256": SHA}, game=game)
        self.storage.results.add(GAME)
        self.call("select-storage", "0")
        before = self.repo.writes
        view = self.call("check-reference", edits={"transfer_path": "/shared/clip.mp4"},
                         payload={"path": "/shared/clip.mp4"})
        self.assertEqual(view["status_code"], "ready")
        self.assertEqual(view["reference_pending"], 0)
        self.assertEqual(view["storage_items"][0]["references"], "2")
        self.assertFalse(view["can_delete_original"])
        self.assertNotIn("confirmation", self.call("review-delete", "0"))
        self.assertEqual(self.repo.writes, before)
        self.assertEqual(len(self.storage.bound), 1)

    def test_inventory_rejects_drafts_busy_and_navigation_without_retaining_proof(self):
        self.storage.inventory_mode = True
        self.call("add-clip", edits={"video_path": "/other/clip.mp4", "clip_start": "0",
                                     "clip_end": "1000"}, payload={"clip_sha256": SHA}, game=OTHER)
        self.authorize()
        self.call("select-storage", "0")
        args = {"edits": {"transfer_path": "/other/clip.mp4"},
                "payload": {"path": "/other/clip.mp4"}}
        before = self.repo.writes
        self.assertEqual(self.call("check-reference", **args)["reference_pending"], 0)
        calls = len(self.storage.check_calls)
        self.call("check-reference", edits={"transfer_path": "/other/clip.mp4"},
                  payload={"path": "/other/clip.mp4", "clip_sha256": SHA})
        self.assertEqual(len(self.storage.check_calls), calls)
        self.assertFalse(self.storage.inventory)
        self.call("check-reference", **args)
        preview = self.call("seek", "0.5", edits=AREA)["preview_job"]
        calls = len(self.storage.check_calls)
        self.assertEqual(self.call("check-reference", **args)["status_code"], "busy")
        self.assertEqual(len(self.storage.check_calls), calls)
        self.assertTrue(self.storage.leases)
        self.assertFalse(self.storage.inventory)
        self.call("finish-preview", preview["job_id"])
        self.call("check-reference", **args)
        self.call("leave")
        self.assertFalse(self.storage.inventory)
        self.assertEqual(self.repo.writes, before)
        writes = self.repo.writes
        with self.assertRaisesRegex(ValueError, "changed"):
            self.call("check-reference", **args, game=OTHER)
        self.assertEqual(self.repo.writes, writes)
        self.assertFalse(self.storage.inventory)

    def test_storage_requests_are_separate_and_confirmation_is_revision_bound(self):
        self.authorize()
        self.call("select-storage", "0")
        first = self.call("review-clear-cache", "0")["confirmation"]
        self.assertEqual(first["details"]["index"], 0)
        self.assertFalse(self.call("refresh")["can_delete_original"])
        self.call("add-mask", edits={"mask_left": "1", "mask_top": "1",
                                      "mask_right": "2", "mask_bottom": "2"})
        self.call("confirm-review", first["token"])
        self.assertEqual(self.storage.completed, [])
        second = self.call("review-clear-cache", "0")["confirmation"]
        self.call("confirm-review", second["token"])
        self.assertEqual(self.storage.completed, ["review-cache"])
        self.assertFalse(self.call("refresh")["can_delete_original"])

    def test_delete_requires_two_distinct_current_tokens_and_known_references(self):
        self.authorize()
        self.call("select-storage", "0")
        self.assertNotIn("confirmation", self.call("review-delete", "0"))
        self.storage.results.add(GAME)
        self.storage.unknown = True
        self.assertFalse(self.call("refresh")["can_delete_original"])
        self.assertNotIn("confirmation", self.call("review-delete", "0"))
        self.storage.unknown = False
        first = self.call("review-delete", "0")["confirmation"]
        self.assertEqual(first["details"]["stage"], 1)
        second = self.call("confirm-review", first["token"])["confirmation"]
        self.assertEqual(second["details"]["stage"], 2)
        self.assertNotEqual(first["token"], second["token"])
        self.assertEqual(self.storage.completed, [])
        self.call("cancel-review", first["token"])
        self.assertEqual(self.call("refresh")["review_token"], second["token"])
        self.call("confirm-review", second["token"])
        self.call("confirm-review", second["token"])
        self.assertEqual(self.storage.completed, ["review-delete"])

    def _inventory_view_fixture(self):
        # The storage double supplies verified metadata; no media is opened.
        for path, digest in (("/private/first.mp4", SHA), ("/private/second.mp4", "b" * 64)):
            self.call("add-clip", edits={"video_path": path, "clip_start": "0", "clip_end": "1000"},
                      payload={"clip_sha256": digest})
        self.call("select-storage", "0")
        clips = self.repo.read(GAME, "video")[1]["clips"]
        original = self.storage.handle
        mutations, calls = [None], []

        def handle(action, **kwargs):
            reply = original(action, **kwargs)
            if action != "info":
                return reply
            calls.append(kwargs["clip_id"])
            index = next(i for i, c in enumerate(clips) if c["id"] == kwargs["clip_id"])
            clip = clips[index]
            info = reply["info"]
            info.update(path=clip["path"], bytes=42 if (GAME, clip["id"]) in self.storage.bound else None,
                        shared_references=2 if (GAME, clip["id"]) in self.storage.bound else None,
                        reference_pending=0, reference_suggestion="",
                        clip_inventory={c["id"]: {"path": c["path"], "sha256": c["sha256"],
                                                  "bytes": 42 if i == 0 else 900,
                                                  "shared_references": 2 if i == 0 else 3}
                                        for i, c in enumerate(clips) if c["path"]})
            if mutations[0] is not None:
                mutations[0](info)
            return reply

        return clips, handle, mutations, calls

    def test_storage_inventory_is_display_only_and_never_selects_or_writes(self):
        clips, handle, mutations, calls = self._inventory_view_fixture()
        before = self.repo.writes
        self.storage.bound.pop((GAME, clips[1]["id"]), None)
        with patch.object(self.storage, "handle", side_effect=handle):
            view = self.call("refresh")
            self.assertEqual(calls, [clips[0]["id"]])
            self.assertEqual([(r["size"], r["references"]) for r in view["storage_items"]],
                             [("42", "2"), ("900", "3")])
            self.assertTrue(all(r["delete_token"] == "" for r in view["storage_items"]))
            self.assertFalse(view["can_delete_original"])
            self.assertNotIn("confirmation", self.call("review-unlink", "1"))
            self.assertEqual(self.repo.writes, before)
            # Selecting a row uses its own info, even when inventory has a size.
            selected = self.call("select-storage", "1")
            self.assertEqual(selected["storage_items"][1]["size"], "Unknown")
            self.assertEqual(selected["storage_items"][1]["references"], "Unknown")
            self.assertFalse(selected["can_delete_original"])
            self.assertNotIn("confirmation", self.call("review-delete", "1"))
            self.assertEqual(self.repo.writes, before)
            self.assertNotIn((GAME, clips[1]["id"]), self.storage.bound)

    def test_storage_inventory_preserves_other_rows_for_explicitly_unlinked_selection(self):
        clips, handle, mutations, calls = self._inventory_view_fixture()
        revision, state = self.repo.read(GAME, "video")
        state["clips"][0]["path"] = ""
        clips[0]["path"] = ""
        self.repo.write(GAME, "video", revision, state, "test:unlink")
        before = self.repo.writes
        with patch.object(self.storage, "handle", side_effect=handle):
            view = self.call("select-storage", "0")
            self.assertEqual([(r["size"], r["references"]) for r in view["storage_items"]],
                             [("Unknown", "Unknown"), ("900", "3")])
            self.assertFalse(view["can_delete_original"])
            self.assertNotIn("confirmation", view)
            self.assertNotIn((GAME, clips[0]["id"]), self.storage.bound)
            bad = [
                lambda i: i.pop("bound"),
                lambda i: i.update(bound=True),
                lambda i: i.pop("result_ready"),
                lambda i: i.update(result_ready=True),
                lambda i: i.pop("bytes"),
                lambda i: i.pop("shared_references"),
                lambda i: i.update(bytes=0),
                lambda i: i.update(shared_references=1),
                lambda i: i.update(path="/different.mp4"),
                lambda i: i["clip_inventory"].update({clips[0]["id"]: {}}),
                lambda i: i["clip_inventory"].pop(clips[1]["id"]),
                lambda i: i["clip_inventory"][clips[1]["id"]].update(sha256="c" * 64),
            ]
            for mutate in bad:
                with self.subTest(mutate=mutate):
                    mutations[0] = mutate
                    rejected = self.call("refresh")
                    self.assertEqual(rejected["storage_items"][1]["size"], "Unknown")
                    self.assertEqual(rejected["storage_items"][1]["references"], "Unknown")
                    self.assertFalse(rejected["can_delete_original"])
            mutations[0] = None
        self.assertEqual(self.repo.writes, before)

    def test_storage_inventory_rejects_incomplete_mismatched_and_unbounded_metadata(self):
        clips, handle, mutations, calls = self._inventory_view_fixture()
        second = clips[1]["id"]
        before = self.repo.writes
        mutations_to_check = [
            lambda i: i.pop("clip_inventory"),
            lambda i: i["clip_inventory"].pop(second),
            lambda i: i["clip_inventory"].update({OTHER: i["clip_inventory"][second]}),
            lambda i: i["clip_inventory"][second].update(path="/different.mp4"),
            lambda i: i["clip_inventory"][second].update(sha256="c" * 64),
            lambda i: i["clip_inventory"][second].update(extra=True),
            lambda i: i["clip_inventory"][second].update(bytes=True),
            lambda i: i["clip_inventory"][second].update(bytes=-1),
            lambda i: i["clip_inventory"][second].update(bytes=1 << 64),
            lambda i: i["clip_inventory"][second].update(shared_references=0),
            lambda i: i["clip_inventory"][second].update(shared_references=1.0),
            lambda i: i["clip_inventory"][second].update(shared_references=1 << 64),
            lambda i: i.update(bytes=43),
            lambda i: i.update(path="/different.mp4"),
            lambda i: i.update(reference_pending=1),
            lambda i: i.update(reference_pending=-1),
            lambda i: i.update(reference_pending=False),
            lambda i: i.update(manual_recovery_required=True),
            lambda i: i.update(recoveries=[{"id": "c" * 32, "state": "prepared"}]),
        ]
        with patch.object(self.storage, "handle", side_effect=handle):
            for mutate in mutations_to_check:
                with self.subTest(mutate=mutate):
                    mutations[0] = mutate
                    view = self.call("refresh")
                    self.assertEqual(view["storage_items"][1]["size"], "Unknown")
                    self.assertEqual(view["storage_items"][1]["references"], "Unknown")
                    if view["reference_pending"] != 0:
                        self.assertEqual(view["storage_items"][0]["references"], "Unknown")
                        self.assertFalse(view["can_delete_original"])
            mutations[0] = None
            self.assertEqual(self.call("refresh")["storage_items"][1]["size"], "900")
        self.assertEqual(self.repo.writes, before)

    def test_clear_cache_explains_memory_only_in_every_language(self):
        self.authorize()
        self.call("select-storage", "0")
        expected = ("does not free disk space", "does not free disk space", "不會釋放磁碟空間",
                    "不會釋放磁碟空間", "不会释放磁盘空间")
        for language, phrase in zip(native_video._LANG, expected, strict=True):
            with self.subTest(language=language):
                view = self.call("review-clear-cache", "0", language=language)
                detail = view["review_detail"]
                self.assertIn(phrase, detail)
                self.call("cancel-review", view["confirmation"]["token"], language=language)

    def test_storage_view_has_separate_digest_and_busy_does_not_revoke(self):
        self.authorize()
        view = self.call("select-storage", "0")
        row = view["storage_items"][0]
        self.assertEqual(row["clip_sha256"], SHA)
        self.assertEqual(row["references"], "1")
        self.assertEqual(view["status_code"], "ready")
        view = self.call("seek", "0.5", edits=AREA)
        preview = view["preview_job"]
        self.assertTrue(view["busy"])
        self.assertFalse(view["paused"])
        self.assertFalse(view["can_cancel"])
        rejected = self.call("review-delete", "0")
        self.assertEqual(rejected["status_code"], "busy")
        self.assertTrue(rejected["region_authorized"])
        self.assertTrue(self.storage.leases)
        self.assertNotIn("confirmation", rejected)
        self.call("finish-preview", preview["job_id"])
        self.assertFalse(self.storage.leases)
        job = self.call("analyze", edits=AREA)["job"]
        rejected = self.call("review-unlink", "0")
        self.assertEqual(rejected["status_code"], "busy")
        self.assertTrue(rejected["busy"])
        self.call("cancel-job")
        self.call("cancel-job", job["job_id"])

    def test_shared_or_unknown_source_cancels_delete_ticket_at_each_stage(self):
        self.authorize()
        self.call("select-storage", "0")
        self.storage.results.add(GAME)
        first = self.call("review-delete", "0")["confirmation"]
        self.storage.references = 2
        self.assertFalse(self.call("refresh")["can_delete_original"])
        self.assertNotIn("confirmation", self.call("confirm-review", first["token"]))
        self.assertEqual(self.storage.tickets, {})
        self.storage.references = 1
        first = self.call("review-delete", "0")["confirmation"]
        second = self.call("confirm-review", first["token"])["confirmation"]
        self.storage.unknown = True
        self.call("confirm-review", second["token"])
        self.assertEqual(self.storage.tickets, {})
        self.assertEqual(self.storage.completed, [])
        for legacy in ("unlink", "clear-cache", "delete-original"):
            before = self.repo.writes
            self.assertNotIn("confirmation", self.call(legacy, "0"))
            self.assertEqual(self.repo.writes, before)
        self.assertEqual(self.storage.completed, [])

    def test_close_requests_join_and_keeps_lease_until_acknowledged(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.assertEqual(self.video.close(), [{"job_id": job["job_id"], "kind": "analysis"}])
        self.assertTrue(self.storage.leases)
        self.assertEqual(self.call("cancel-job", job["job_id"]), {"released": True})
        self.assertFalse(self.storage.leases)
        self.assertEqual(self.video.close(), [])

    def test_restart_relinks_two_clips_without_losing_the_first_binding(self):
        with TemporaryDirectory() as root:
            directory = Path(root).resolve(strict=True)
            repository = StudioRepository(directory, registered_roots=(directory,))
            game = repository.create_game("Synthetic")
            media = []
            for index in range(2):
                path = directory / ("clip-" + str(index) + ".avi")
                data = synthetic_avi(index + 1)
                path.write_bytes(data)
                media.append((path, hashlib.sha256(data).hexdigest()))

            def call(action, value="", edits=None, payload=None):
                return self.video.handle("workspace_video", {"action": action, "value": value,
                    "edits": edits or {}, "language": "en-US", "game_id": game,
                    "payload": payload or {}}, repository=repository)

            self.video = NativeVideo(clock=lambda: self.now)
            for path, digest in media:
                view = call("add-clip", edits={"video_path": str(path), "clip_start": "0",
                                              "clip_end": "1000"}, payload={"clip_sha256": digest})
                self.assertEqual(view["status_code"], "saved")
            self.assertEqual(self.video.close(), [])
            moved = []
            for path, digest in media:
                destination = path.with_name("moved-" + path.name)
                path.rename(destination)
                moved.append((destination, digest))
            self.video = NativeVideo(clock=lambda: self.now)
            for index, (path, digest) in enumerate(moved):
                call("select-storage", str(index))
                view = call("relink", payload={"path": str(path), "clip_sha256": digest})
                self.assertEqual(view["status_code"], "saved")
            _, state = repository.read(game, "video")
            for index, clip in enumerate(state["clips"]):
                view = call("select-storage", str(index))
                self.assertEqual(view["storage_items"][index]["references"], "1")
                call("select-clip", str(index))
                first = call("review-area", edits=AREA)["confirmation"]
                view = call("confirm-review", first["token"], edits=AREA)
                self.assertTrue(view["region_authorized"])
                self.assertEqual(view["storage_items"][index]["clip_sha256"], clip["sha256"])
            self.assertEqual(self.video.close(), [])

    def test_relink_rejects_invalid_new_source_before_repository_write(self):
        with TemporaryDirectory() as root:
            directory = Path(root).resolve(strict=True)
            repository = StudioRepository(directory, registered_roots=(directory,))
            game = repository.create_game("Synthetic")
            source = directory / "source.avi"
            data = synthetic_avi()
            source.write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            bad = directory / "bad.avi"
            bad.write_bytes(b"wrong content")

            def call(action, value="", edits=None, payload=None):
                return self.video.handle("workspace_video", {"action": action, "value": value,
                    "edits": edits or {}, "language": "en-US", "game_id": game,
                    "payload": payload or {}}, repository=repository)

            self.video = NativeVideo(clock=lambda: self.now)
            added = call("add-clip", edits={"video_path": str(source), "clip_start": "0",
                                            "clip_end": "1000"}, payload={"clip_sha256": digest})
            self.assertEqual(added["status_code"], "saved")
            self.assertEqual(self.video.close(), [])
            source.rename(directory / "moved.mp4")
            self.video = NativeVideo(clock=lambda: self.now)
            self.assertEqual(call("select-storage", "0")["storage_index"], 0)
            before = repository.read(game, "video")
            view = call("relink", payload={"path": str(bad), "clip_sha256": digest})
            self.assertEqual(view["status_code"], "changed")
            self.assertEqual(repository.read(game, "video"), before)
            self.assertFalse(view["region_authorized"])
            self.assertEqual(self.video.close(), [])

    def test_new_clip_time_bounds_and_ascii_are_checked_before_writes(self):
        edits = {"video_path": "/private/clip.mp4"}
        invalid = (("0", "120001"), ("3480000", "3600001"), ("10", "10"),
                   ("11", "10"), ("-1", "10"), ("+1", "10"), ("１", "10"),
                   ("0", "0:60:00"), ("0", "0:00:60"), ("0", "0:0:01"),
                   ("0", "0:00:01.1234"), ("0", " 10"))
        for start, end in invalid:
            with self.subTest(start=start, end=end):
                before = self.repo.writes
                view = self.call("add-clip", edits={**edits, "clip_start": start, "clip_end": end},
                                 payload={"clip_sha256": SHA})
                self.assertEqual(view["status_code"], "invalid")
                self.assertEqual(self.repo.writes, before)
                self.assertFalse(self.storage.bound)
        for start, end, expected in (("0", "120000", (0, 120000)),
                                     ("3480000", "1:00:00", (3480000, 3600000)),
                                     ("0:00:00.1", "0:00:01.01", (100, 1010)),
                                     ("0:00:01.001", "0:00:02", (1001, 2000))):
            with self.subTest(start=start, end=end):
                view = self.call("add-clip", edits={**edits, "clip_start": start, "clip_end": end},
                                 payload={"clip_sha256": SHA})
                self.assertEqual(view["status_code"], "saved")
                clip = self.repo.read(GAME, "video")[1]["clips"][-1]
                self.assertEqual((clip["start"], clip["end"]), expected)

    def test_legacy_long_clip_loads_but_cannot_authorize_or_analyze(self):
        self.authorize()
        revision, state = self.repo.read(GAME, "video")
        clip = state["clips"][0]
        clip["end"] = 120001
        state["book"]["scopes"][0]["end_ms"] = 120001
        self.repo.write(GAME, "video", revision, state, "Synthetic legacy interval")
        self.call("refresh")
        view = self.call("select-clip", "0")
        self.assertEqual(view["clips"][0]["end"], "120001")
        self.storage.bound[GAME, clip["id"]] = (clip["path"], clip["sha256"])
        before = self.repo.writes
        view = self.call("review-area", edits=AREA)
        self.assertEqual(view["status_code"], "invalid")
        self.assertNotIn("confirmation", view)
        # A stale in-memory permit must not launch the decoder either.
        self.video._permit = self.video._area_key(GAME, clip)
        view = self.call("analyze", edits=AREA)
        self.assertEqual(view["status_code"], "invalid")
        self.assertNotIn("job", view)
        self.assertEqual(self.repo.writes, before)
        self.assertFalse(self.storage.leases)

    def test_saved_area_cannot_authorize_an_unbound_source_after_restart(self):

        self.authorize()
        self.video.close()
        self.call("select-clip", "0")
        view = self.call("review-area", edits=AREA)
        self.assertNotIn("confirmation", view)
        self.assertFalse(view["region_authorized"])
        self.assertFalse(view["can_analyze"])
        self.call("select-storage", "0")
        self.call("relink", payload={"clip_sha256": SHA, "path": "/private/clip.mp4"})
        first = self.call("review-area", edits=AREA)["confirmation"]
        self.assertTrue(self.call("confirm-review", first["token"], edits=AREA)["region_authorized"])

    def test_cancel_expiry_and_page_exit_keep_lease_until_join(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.assertTrue(self.storage.leases)
        self.call("cancel-job")
        self.assertTrue(self.storage.leases)
        self.assertNotIn("job", self.call("analyze", edits=AREA))
        self.call("cancel-job", job["job_id"])  # Host has joined the decoder.
        self.assertFalse(self.storage.leases)
        job = self.call("analyze", edits=AREA)["job"]
        self.now += 1801
        view = self.call("refresh")
        self.assertEqual(view["stop_jobs"], [{"job_id": job["job_id"], "kind": "analysis"}])
        self.assertTrue(self.storage.leases)
        self.call("leave")
        self.assertTrue(self.storage.leases)
        self.call("cancel-job", job["job_id"])
        self.assertFalse(self.storage.leases)
        self.assertNotIn("ingested", self.call("ingest", payload=batch(job, [frame(100)])))

    def test_preview_requires_live_scope_and_releases_only_after_join(self):
        self.authorize()
        view = self.call("seek", "0.5", edits=AREA)
        job = view["preview_job"]
        self.assertEqual(job["review_budget"], 1)
        self.assertEqual(view["preview_at_ms"], 500)
        self.assertTrue(self.storage.leases)
        self.call("leave")
        self.assertTrue(self.storage.leases)
        self.assertEqual(self.call("finish-preview", "not-the-job"), {"released": False})
        self.call("finish-preview", job["job_id"])
        self.assertFalse(self.storage.leases)
        self.assertNotIn("preview_job", self.call("seek", "0.5", edits=AREA))

    def test_export_is_game_wide_and_uncertain_write_never_binds_or_retries(self):
        self.authorize()
        self.call("select-storage", "0")
        self.call("select-clip", "0")
        self.assertEqual(self.call("refresh")["storage_index"], 0)
        self.video._selected["storage"] = -1
        self.call("export", edits={"transfer_path": "/export/all.spvideo"})
        self.assertIn(GAME, self.storage.results)
        self.storage.results.clear()
        read_import = self.repo.read_import
        self.repo.read_import = lambda path: b"unverified"
        view = self.call("export", edits={"transfer_path": "/export/uncertain.spvideo"})
        self.assertEqual(view["status"], "The export could not be verified. Check the destination before trying again.")
        self.assertNotIn(GAME, self.storage.results)
        self.assertEqual(len(self.repo.exports), 2)
        self.repo.read_import = read_import

    def test_portable_export_and_binding_failure_are_distinct(self):
        self.authorize()
        languages = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
        portable_messages = (
            "Portable export saved and read back. No verifiable source binding is available. Reload this file to review it. This export grants no deletion permission.",
            "Portable export saved and read back. No verifiable source binding is available. Reload this file to review it. This export grants no deletion permission.",
            "可攜成果已匯出並讀回。沒有可核實的來源綁定。可重載此檔以審閱；本次匯出不授予刪除權限。",
            "可攜成果已匯出並讀回。沒有可核實的來源綁定。可重新載入此檔案以檢視；本次匯出不授予刪除權限。",
            "可携成果已导出并读回。没有可核实的来源绑定。可重新加载此文件以审阅；本次导出不授予删除权限。",
        )
        failed_messages = (
            "Export saved and read back. Independent source binding could not be verified. Keep the export and inspect the source before managing it.",
            "Export saved and read back. Independent source binding could not be verified. Keep the export and inspect the source before managing it.",
            "成果已匯出並讀回，但無法核實獨立來源綁定。請保留匯出檔，管理來源前先檢查來源。",
            "成果已匯出並讀回，但無法核實獨立來源綁定。請保留匯出檔案，管理來源前先檢查來源。",
            "成果已导出并读回，但无法核实独立来源绑定。请保留导出文件，管理来源前先检查来源。",
        )
        for reason, code, messages in (("source_not_bound", "saved", portable_messages),
                                       ("independent_result_unverified", "export_unbound", failed_messages)):
            with patch.object(self.storage, "bind_result", return_value={"status": "error", "error": reason}):
                for index, language in enumerate(languages):
                    path = f"/export/{reason}-{index}.spvideo"
                    view = self.call("export", edits={"transfer_path": path}, language=language)
                    self.assertEqual(view["status_code"], code)
                    self.assertEqual(view["status"], messages[index])
                    self.assertIn(path, self.repo.exports)
                    self.assertFalse(view["can_delete_original"])
                    self.assertNotIn("confirmation", view)
        self.assertNotIn(GAME, self.storage.results)

    def test_unknown_binding_never_reports_portable_success(self):
        self.authorize()
        for index, reply in enumerate((None, {"status": "unknown", "error": "source_not_bound"},
                                       {"status": "error", "error": "verification_failed"})):
            with patch.object(self.storage, "bind_result", return_value=reply):
                path = f"/export/unknown-{index}.spvideo"
                view = self.call("export", edits={"transfer_path": path})
                self.assertEqual(view["status_code"], "export_unbound")
                self.assertIn(path, self.repo.exports)
                self.assertFalse(view["can_delete_original"])
        with patch.object(self.storage, "bind_result", side_effect=OSError("synthetic")):
            view = self.call("export", edits={"transfer_path": "/export/exception.spvideo"})
        self.assertEqual(view["status_code"], "export_unbound")
        self.assertFalse(view["can_delete_original"])

    def test_export_failure_never_attempts_binding_or_reports_portable_success(self):
        self.authorize()
        with patch.object(self.storage, "bind_result") as bind:
            with patch.object(self.repo, "write_export", side_effect=OSError("synthetic")):
                failed = self.call("export", edits={"transfer_path": "/export/failed.spvideo"})
            self.assertEqual(failed["status_code"], "export_uncertain")
            self.assertNotIn("/export/failed.spvideo", self.repo.exports)
            with patch.object(self.repo, "read_import", return_value=b"unverified"):
                unreadable = self.call("export", edits={"transfer_path": "/export/unverified.spvideo"})
            self.assertEqual(unreadable["status_code"], "export_uncertain")
            self.assertFalse(unreadable["can_delete_original"])
            bind.assert_not_called()
        self.assertNotIn(GAME, self.storage.results)

    def test_only_local_review_attests_and_import_does_not(self):
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]
        self.call("ingest", payload=batch(job, [frame(100), frame(200)]))
        self.call("save-annotation", edits={"annotation_time": "100", "annotation_value": json.dumps(LINK)})
        self.assertEqual(len(self.storage.attested), 1)
        self.call("export", edits={"transfer_path": "/export/video.spvideo"})
        first = self.call("reload", edits={"transfer_path": "/export/video.spvideo"})["confirmation"]
        self.call("confirm-review", first["token"], edits={"transfer_path": "/export/video.spvideo"},
                  payload={"trusted_sha256": first["trusted_sha256"]})
        self.assertEqual(self.storage.attested, [])


    # OpenAI-Codex_SizeServiceU: Size reads use the selected binding, without a region grant.
    def size_fixture(self):
        self.call("add-clip", edits={"video_path": "/private/clip.mp4", "clip_start": "0",
                                     "clip_end": "1000"}, payload={"clip_sha256": SHA})
        return {"video_path": "/private/clip.mp4", "clip_start": "0", "clip_end": "1000",
                "region_left": "", "region_top": "", "region_right": "", "region_bottom": "",
                "mask_left": "", "mask_top": "", "mask_right": "", "mask_bottom": "",
                "annotation_time": "", "catalog_query": ""}

    def test_size_read_uses_selected_binding_without_region_or_write(self):
        edits = self.size_fixture()
        writes = self.repo.writes
        state = self.repo.read(GAME, "video")
        clip = state[1]["clips"][0]
        view = self.call("read-size", edits=edits)
        job = view["size_job"]
        self.assertEqual(set(job), {"job_id", "game_id", "clip_id", "clip_sha256"})
        self.assertEqual((job["game_id"], job["clip_id"], job["clip_sha256"]), (GAME, clip["id"], SHA))
        self.assertEqual(self.storage.leases, {(GAME, clip["id"])})
        self.assertFalse(view["region_authorized"])
        self.assertIsNone(self.video._permit)
        self.assertEqual(self.repo.writes, writes)
        self.assertEqual(self.repo.read(GAME, "video"), state)
        self.assertTrue(self.call("refresh", edits=edits)["busy"])
        self.assertEqual(self.call("finish-preview", job["job_id"], edits=edits), {"released": True})
        self.assertFalse(self.storage.leases)
        self.assertEqual(self.call("finish-preview", job["job_id"]), {"released": False})
        self.assertEqual(self.repo.writes, writes)

    def test_size_read_rejects_wrong_draft_source_game_and_payload(self):
        with self.assertRaises(ValueError):
            self.call("read-size", edits={"video_path": "/private/clip.mp4"})
        edits = self.size_fixture()
        writes = self.repo.writes
        for changes in ({"video_path": "/other/clip.mp4"}, {"clip_start": "1"},
                        {"clip_end": ""}, {"mask_left": "1"}):
            with self.subTest(changes=changes):
                view = self.call("read-size", edits={**edits, **changes})
                self.assertEqual(view["status_code"], "changed")
                self.assertNotIn("size_job", view)
                self.assertFalse(self.storage.leases)
        self.assertNotIn("size_job", self.call("read-size", "0", edits=edits))
        self.assertNotIn("size_job", self.call("read-size", edits=edits, payload={"path": "/other"}))
        with self.assertRaises(ValueError):
            self.call("read-size", edits=edits, game=OTHER)
        self.assertEqual(self.repo.writes, writes)
        self.assertFalse(self.storage.leases)

    def test_size_read_replay_and_revocation_hold_lease_until_join(self):
        edits = self.size_fixture()
        writes = self.repo.writes
        job = self.call("read-size", edits=edits)["size_job"]
        with self.assertRaises(ValueError):
            self.call("read-size", edits=edits)
        self.assertTrue(self.storage.leases)
        self.assertEqual(self.call("finish-preview", "b" * 32), {"released": False})
        self.assertEqual(self.call("cancel-job", job["job_id"]), {"released": False})
        self.assertTrue(self.storage.leases)
        self.assertEqual(self.call("finish-preview", job["job_id"], edits=edits), {"released": True})
        self.assertFalse(self.storage.leases)
        self.assertEqual(self.repo.writes, writes)

    def test_size_read_draft_or_binding_loss_requests_stop_without_releasing(self):
        edits = self.size_fixture()
        writes = self.repo.writes
        job = self.call("read-size", edits=edits)["size_job"]
        view = self.call("refresh", edits={**edits, "mask_top": "3"})
        self.assertEqual(view["stop_jobs"], [{"job_id": job["job_id"], "kind": "preview"}])
        self.assertTrue(self.storage.leases)
        self.call("finish-preview", job["job_id"])
        job = self.call("read-size", edits=edits)["size_job"]
        self.storage.bound.clear()
        view = self.call("refresh", edits=edits)
        self.assertEqual(view["stop_jobs"], [{"job_id": job["job_id"], "kind": "preview"}])
        self.assertTrue(self.storage.leases)
        self.call("finish-preview", job["job_id"])
        self.assertFalse(self.storage.leases)
        self.assertEqual(self.repo.writes, writes)


    def test_size_read_uses_selected_clip_not_the_first_or_editor_path(self):
        edits = self.size_fixture()
        self.call("add-clip", edits={"video_path": "/private/second.mp4", "clip_start": "0",
                                     "clip_end": "1000"}, payload={"clip_sha256": "b" * 64})
        first = self.repo.read(GAME, "video")[1]["clips"][0]
        second = self.repo.read(GAME, "video")[1]["clips"][1]
        self.call("select-clip", "0")
        writes = self.repo.writes
        self.assertNotIn("size_job", self.call("read-size", edits={**edits, "video_path": second["path"]}))
        job = self.call("read-size", edits=edits)["size_job"]
        self.assertEqual((job["clip_id"], job["clip_sha256"]), (first["id"], first["sha256"]))
        self.assertEqual(self.storage.leases, {(GAME, first["id"])})
        self.call("finish-preview", job["job_id"])
        self.assertEqual(self.repo.writes, writes)

    def test_size_binding_check_failure_requests_stop_without_unlocking(self):
        from shadowplayer_worker.workspace.video_storage_io import StorageError

        edits = self.size_fixture()
        job = self.call("read-size", edits=edits)["size_job"]
        with patch.object(self.storage, "handle", side_effect=StorageError("usage_unverified")):
            view = self.call("refresh", edits=edits)
        self.assertEqual(view["stop_jobs"], [{"job_id": job["job_id"], "kind": "preview"}])
        self.assertTrue(self.storage.leases)
        self.call("finish-preview", job["job_id"])
        self.assertFalse(self.storage.leases)


    # OpenAI-Codex_SizeServiceU: Old join acknowledgements cannot release a newer decoder.
    def test_join_acknowledgement_is_exact_and_cannot_release_a_new_job(self):
        self.authorize()
        first = self.call("analyze", edits=AREA)["job"]["job_id"]
        stopped = self.call("cancel-job")
        self.assertEqual(stopped["job_control"], {"job_id": first, "cancelled": True})
        self.assertTrue(self.storage.leases)
        self.assertEqual(self.call("cancel-job", first), {"released": True})
        second = self.call("analyze", edits=AREA)["job"]["job_id"]
        self.assertNotEqual(first, second)
        self.assertEqual(self.call("cancel-job", first), {"released": False})
        self.assertEqual(self.call("cancel-job", second, game="f" * 32), {"released": False})
        self.assertEqual(self.call("finish-preview", second), {"released": False})
        self.assertTrue(self.storage.leases)
        self.assertEqual(self.call("cancel-job", second), {"released": True})
        self.assertFalse(self.storage.leases)


    # OpenAI-Codex_TimeMapAK: Invalid anchors never grant write authority.
    def test_sync_bounds_are_strict_for_both_clips_and_all_write_paths(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        _, original = self.repo.read(GAME, "video")
        for source_ms, target_ms in ((99, 350), (1000, 350), (200, 299), (200, 1200),
                                      (True, 350), (200, 350.0), (None, 350)):
            with self.subTest(source_ms=source_ms, target_ms=target_ms):
                revision, state = self.repo.read(GAME, "video")
                state["sync"] = copy.deepcopy(original["sync"])
                state["sync"][0].update(source_ms=source_ms, target_ms=target_ms)
                self.repo.write(GAME, "video", revision, state, "test:legacy")
                before = self.repo.read(GAME, "video")
                writes = self.repo.writes
                with self.assertRaises(ValueError):
                    native_video._state(copy.deepcopy(state))
                for language, message in zip(native_video._LANG, native_video._MAPPING_READ_ONLY):
                    view = self.call("refresh", language=language)
                    self.assertEqual((view["status_code"], view["status"]), ("mapping_read_only", message))
                    self.assertTrue(view["verified"])
                    self.assertTrue(view["sync_maps"])
                    for key, flag in view.items():
                        if key.startswith("can_") or key in ("busy", "paused", "region_authorized"):
                            self.assertFalse(flag, key)
                    self.assertIsNone(view["selected_evidence"])
                    self.assertEqual((view["moments"], view["stop_jobs"], view["region_summary"],
                                      view["review_stage"], view["review_token"]), ([], [], "", 0, ""))
                self.assertEqual(self.call("select-sync", "0")["status_code"], "mapping_read_only")
                self.assertEqual(self.call("select-sync", "99")["status_code"], "invalid")
                for action, edits in (("export", {"transfer_path": "/private/out.spvideo"}),
                                      ("reload", {"transfer_path": "/private/in.spvideo"}),
                                      ("review-delete", {}), ("review-area", AREA)):
                    self.assertEqual(self.call(action, edits=edits)["status_code"], "changed")
                self.save_sync(a, b, 200, 350)
                self.assertEqual(self.repo.read(GAME, "video"), before)
                self.assertEqual(self.repo.writes, writes)
                self.assertFalse(self.repo.exports)
                self.assertFalse(self.storage.bound)

    def test_invalid_sync_import_and_pending_join_do_not_grant_read_only_success(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        self.call("export", edits={"transfer_path": "/private/valid.spvideo"})
        body = json.loads(self.repo.exports["/private/valid.spvideo"])["body"]
        body["state"]["sync"][0]["target_ms"] = 1200
        self.repo.exports["/private/bad.spvideo"] = native_video._canonical({
            "body": body, "sha256": native_video._digest(body)})
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        view = self.call("reload", edits={"transfer_path": "/private/bad.spvideo"})
        self.assertNotIn("confirmation", view)
        self.assertNotEqual(view["status_code"], "mapping_read_only")
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)

        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]["job_id"]
        revision, state = self.repo.read(GAME, "video")
        state["sync"][0]["source_ms"] = 1000
        self.repo.write(GAME, "video", revision, state, "test:legacy")
        view = self.call("refresh")
        self.assertNotEqual(view["status_code"], "mapping_read_only")
        self.assertIn({"job_id": job, "kind": "analysis"}, view["stop_jobs"])
        self.assertTrue(self.storage.leases)
        self.assertEqual(self.call("cancel-job", job), {"released": True})
        self.assertEqual(self.call("refresh")["status_code"], "mapping_read_only")


    # OpenAI-Codex_TimeMapAK: A reminder never grants recovery authority.
    def test_mapping_read_only_reports_conservative_journal_reminder(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        from shadowplayer_worker.workspace import video_registry

        with patch.object(video_registry, "mapping_needs_manual_recovery", create=True, return_value=False) as check:
            self.assertNotEqual(self.call("refresh")["status_code"], "mapping_read_only")
            check.assert_not_called()

        revision, state = self.repo.read(GAME, "video")
        state["sync"][0]["target_ms"] = 1200
        revision = self.repo.write(GAME, "video", revision, state, "test:legacy")
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        for result in (False, True, None):
            with self.subTest(result=result):
                with patch.object(video_registry, "mapping_needs_manual_recovery", create=True,
                                  return_value=result) as check:
                    view = self.call("refresh")
                    check.assert_called_once_with(self.repo, GAME, revision)
                    self.assertEqual(view["status_code"], "mapping_read_only")
                    self.assertIs(view["manual_recovery_required"], result if type(result) is bool else True)
                    self.assertEqual((view["review_stage"], view["review_token"], view["stop_jobs"]), (0, "", []))
                    self.assertFalse(view["can_delete_original"])
                    check.reset_mock()
                    self.assertEqual(self.call("select-sync", "0")["status_code"], "mapping_read_only")
                    check.assert_called_once_with(self.repo, GAME, revision)
                    check.reset_mock()
                    self.assertEqual(self.call("review-recovery")["status_code"], "changed")
                    check.assert_not_called()
        with patch.object(video_registry, "mapping_needs_manual_recovery", create=True,
                          side_effect=ValueError("synthetic")):
            self.assertTrue(self.call("refresh")["manual_recovery_required"])
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)

    # OpenAI-Codex_TimeMapAK: A real guarded store must distinguish a missing journal
    # from an unverified one even when its time mapping is invalid.
    def test_mapping_reminder_reads_clean_real_journal_without_accepting_bad_revision(self):
        from shadowplayer_worker.workspace import video_registry

        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        _, state = self.repo.read(GAME, "video")
        state["sync"][0]["target_ms"] = state["clips"][1]["end"]
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            repository = StudioRepository(root, registered_roots=(root,))
            game = repository.create_game("Synthetic mapping")
            revision = repository.write(game, "video", 0, state, "test:legacy")
            before = repository.read(game, "video")
            self.assertIs(video_registry.mapping_needs_manual_recovery(repository, game, revision), False)
            self.assertIs(video_registry.mapping_needs_manual_recovery(repository, game, revision + 1), True)
            self.assertEqual(repository.read(game, "video"), before)

    # OpenAI-Codex_SyncDataAL: Structured display is language independent and grants no capability.
    def test_sync_projection_matches_legacy_rows_in_each_language_and_direction(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        self.save_sync(b, a, 350, 200)
        self.select_sync_frame(500)
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        for language in native_video._LANG:
            self.select_evidence(language=language)
            view = self.call("refresh", language=language)
            rows = view["sync_projection"]
            self.assertEqual(len(rows), len(view["sync_maps"]))
            for i, (row, display) in enumerate(zip(rows, view["sync_maps"])):
                self.assertEqual(set(row), {"id", "source", "target", "kind", "anchors", "interval", "frame"})
                self.assertEqual(row["id"], display["title"])
                self.assertEqual(row["kind"], "estimate")
                self.assertEqual((row["source"], row["target"]), (a, b) if i == 0 else (b, a))
                self.assertEqual(row["anchors"], [200, 350] if i == 0 else [350, 200])
                self.assertEqual(row["interval"], [150, 1000] if i == 0 else [300, 1150])
                self.assertEqual(row["frame"], 500 if i == 0 else 650)
        # A language change without explicit reselection must clear the evidence.
        self.select_evidence(language="en-US")
        self.assertIsNone(self.call("refresh", language="zh-HK")["selected_evidence"])
        self.assertIsNone(self.call("refresh", language="en-US")["selected_evidence"])
        self.assertTrue(all(r["frame"] is None for r in self.call("refresh")["sync_projection"]))
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)

    # OpenAI-Codex_SyncDataAL: A successful correction does not extend selection lifetime.
    def test_correct_sync_selection_expires_and_requires_reselection(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        row_id = self.call("select-sync", "0")["sync_projection"][0]["id"]

        def correct(source_ms, target_ms):
            return self.call("correct-sync", row_id, edits={
                "sync_source_clip": a, "sync_target_clip": b,
                "sync_source_time": str(source_ms), "sync_target_time": str(target_ms)})

        self.now = 119.0
        self.assertEqual(correct(210, 360)["status_code"], "saved")
        self.assertEqual(correct(220, 370)["status_code"], "saved")
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        self.now = 120.0
        expired = correct(230, 380)
        self.assertEqual(expired["status_code"], "sync_expired")
        self.assertEqual(expired["sync_index"], -1)
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)
        self.call("select-sync", "0")
        self.now = 240.0
        self.assertEqual(self.call("refresh")["status_code"], "changed")
        self.assertEqual(correct(230, 380)["status_code"], "changed")
        self.assertEqual(self.repo.read(GAME, "video"), before)
        self.assertEqual(self.repo.writes, writes)
        self.call("select-sync", "0")
        self.assertEqual(correct(230, 380)["status_code"], "saved")
        self.assertEqual(self.repo.writes, writes + 1)

    # OpenAI-Codex_SyncPreflightAM: Only a fully revalidated pre-write expiry is specific.
    def test_sync_expiry_localization_and_reselection(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        edits = {"sync_source_clip": a, "sync_target_clip": b,
                 "sync_source_time": "210", "sync_target_time": "360"}
        messages = (
            ("en-US", "The time mapping selection expired. No changes were saved. Select the mapping again and review it."),
            ("en-GB", "The time mapping selection expired. No changes were saved. Select the mapping again and review it."),
            ("zh-HK", "時間對映的選取已逾時，未儲存變更。請重新選取並檢查。"),
            ("zh-TW", "時間對映的選取已逾時，未儲存變更。請重新選取並檢查。"),
            ("zh-CN", "时间映射的选择已超时，未保存更改。请重新选择并检查。"))
        before, writes = self.repo.read(GAME, "video"), self.repo.writes
        for language, message in messages:
            self.now = 0.0
            selected = self.call("select-sync", "0", language=language)
            row_id = selected["sync_projection"][0]["id"]
            self.now = 120.0
            expired = self.call("correct-sync", row_id, edits=edits, language=language)
            self.assertEqual((expired["status_code"], expired["status"], expired["sync_index"]),
                             ("sync_expired", message, -1))
            self.assertEqual(expired["sync_projection"], selected["sync_projection"])
            self.assertIsNone(expired["selected_evidence"])
            self.assertEqual((expired["review_token"], expired["stop_jobs"]), ("", []))
            self.assertIsNone(self.video._sync_selection)
            self.assertEqual(self.call("correct-sync", row_id, edits=edits, language=language)["status_code"], "changed")
            self.assertEqual((self.repo.read(GAME, "video"), self.repo.writes), (before, writes))

    def test_sync_expiry_does_not_mask_invalid_context_or_read_failure(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        edits = {"sync_source_clip": a, "sync_target_clip": b,
                 "sync_source_time": "210", "sync_target_time": "360"}
        before, writes = self.repo.read(GAME, "video"), self.repo.writes
        for change, value, language in (({}, "wrong", "en-US"),
                ({"sync_source_clip": b, "sync_target_clip": a}, None, "en-US"),
                ({"sync_source_time": "1000"}, None, "en-US"), ({}, None, "zh-HK")):
            self.now = 0.0
            row_id = self.call("select-sync", "0")["sync_projection"][0]["id"]
            self.now = 120.0
            result = self.call("correct-sync", value or row_id, edits={**edits, **change}, language=language)
            self.assertNotEqual(result["status_code"], "sync_expired")
            self.assertEqual((self.repo.read(GAME, "video"), self.repo.writes), (before, writes))
        for failure in ("revision", "root", "content"):
            self.now = 0.0
            row_id = self.call("select-sync", "0")["sync_projection"][0]["id"]
            self.now = 120.0
            original_read = self.repo.read
            reads = 0

            def read(game, domain):
                nonlocal reads
                result = original_read(game, domain)
                if domain == "video":
                    reads += 1
                    if reads == 2:
                        if failure == "root":
                            raise OSError("synthetic")
                        if failure == "content":
                            changed = copy.deepcopy(result[1])
                            changed["sync"][0]["source_ms"] += 1
                            return result[0], changed
                        return result[0] + 1, result[1]
                return result

            with patch.object(self.repo, "read", side_effect=read):
                result = self.call("correct-sync", row_id, edits=edits)
            self.assertEqual(result["status_code"], "changed")
            self.assertEqual((self.repo.read(GAME, "video"), self.repo.writes), (before, writes))

    def test_sync_expiry_with_changed_evidence_uses_general_protection(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        self.select_sync_frame(500)
        row_id = self.call("select-sync", "0")["sync_projection"][0]["id"]
        before, writes = self.repo.read(GAME, "video"), self.repo.writes
        self.now = 120.0
        result = self.call("correct-sync", row_id, edits={
            "sync_source_clip": a, "sync_target_clip": b,
            "sync_source_time": "210", "sync_target_time": "360"})
        self.assertEqual(result["status_code"], "changed")
        self.assertIsNone(result["selected_evidence"])
        self.assertEqual((self.repo.read(GAME, "video"), self.repo.writes), (before, writes))

    def test_sync_write_failure_remains_uncertain_even_if_clock_expires(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        edits = {"sync_source_clip": a, "sync_target_clip": b,
                 "sync_source_time": "210", "sync_target_time": "360"}
        row_id = self.call("select-sync", "0")["sync_projection"][0]["id"]
        self.now = 119.0
        before, writes = self.repo.read(GAME, "video"), self.repo.writes
        original_write = self.repo.write
        with patch.object(self.repo, "write", side_effect=OSError("synthetic")) as write:
            result = self.call("correct-sync", row_id, edits=edits)
        self.assertEqual(result["status_code"], "save_uncertain")
        self.assertEqual(write.call_count, 1)
        self.assertEqual((self.repo.read(GAME, "video"), self.repo.writes), (before, writes))
        row_id = self.call("select-sync", "0")["sync_projection"][0]["id"]

        def uncertain(*args, **kwargs):
            original_write(*args, **kwargs)
            self.now = 120.0
            raise OSError("synthetic")

        with patch.object(self.repo, "write", side_effect=uncertain) as write:
            result = self.call("correct-sync", row_id, edits=edits)
        self.assertEqual(result["status_code"], "save_uncertain")
        self.assertEqual(write.call_count, 1)
        self.assertEqual(self.repo.writes, writes + 1)
        self.assertEqual(self.repo.read(GAME, "video")[0], before[0] + 1)
        self.assertIsNone(self.video._sync_selection)

    def test_correct_sync_only_changes_selected_anchor_and_keeps_evidence(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        self.save_sync(b, a, 400, 200)
        self.select_sync_frame(500)
        view = self.call("select-sync", "1")
        selected_id = view["sync_projection"][1]["id"]
        self.assertEqual(view["sync_projection"][1]["kind"], "conflict")
        revision, before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        model_before = native_video._model(before)[2].to_bytes()
        edits = {"sync_source_clip": b, "sync_target_clip": a,
                 "sync_source_time": "350", "sync_target_time": "200"}
        result = self.call("correct-sync", selected_id, edits=edits)
        after_revision, after = self.repo.read(GAME, "video")
        self.assertEqual((after_revision, self.repo.writes), (revision + 1, writes + 1))
        expected = copy.deepcopy(before)
        expected["sync"][1]["source_ms"] = 350
        self.assertEqual(after, expected)
        self.assertEqual(native_video._model(after)[2].to_bytes(), model_before)
        self.assertEqual([r["kind"] for r in result["sync_projection"]], ["estimate", "estimate"])
        self.assertEqual(result["sync_projection"][1]["id"], selected_id)

    def test_correct_sync_rejects_stale_wrong_direction_noop_and_failed_write(self):
        a, b = self.sync_pair()
        view = self.save_sync(a, b, 200, 350)
        row_id = view["sync_projection"][0]["id"]
        edits = {"sync_source_clip": a, "sync_target_clip": b,
                 "sync_source_time": "210", "sync_target_time": "360"}
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        for value, changes in (("wrong", {}), (row_id, {"sync_source_clip": b, "sync_target_clip": a}),
                               (row_id, {"sync_source_time": "200", "sync_target_time": "350"}),
                               (row_id, {"sync_source_time": "1000"}),
                               (row_id, {"sync_target_time": "1200"})):
            self.call("select-sync", "0")
            self.call("correct-sync", value, edits={**edits, **changes})
            self.assertEqual(self.repo.read(GAME, "video"), before)
            self.assertEqual(self.repo.writes, writes)
        self.call("select-sync", "0")
        self.repo.write(GAME, "video", before[0], before[1], "test:revision")
        current = self.repo.read(GAME, "video")
        self.call("correct-sync", row_id, edits=edits)
        self.assertEqual(self.repo.read(GAME, "video"), current)
        self.call("select-sync", "0")
        with patch.object(self.repo, "write", side_effect=OSError("synthetic")):
            self.call("correct-sync", row_id, edits=edits)
        self.assertEqual(self.repo.read(GAME, "video"), current)
        self.call("select-sync", "0")
        self.call("cancel-review")
        self.call("correct-sync", row_id, edits=edits)
        self.assertEqual(self.repo.read(GAME, "video"), current)

    # OpenAI-Codex_SyncDataAL: Duplicate legacy IDs remain visible without authority.
    def test_duplicate_sync_ids_are_read_only_and_never_written_or_imported(self):
        a, b = self.sync_pair()
        for clip_id in (a, b):
            self.assertRegex(clip_id, r"\A[0-9a-f]{32}\Z")
        self.save_sync(a, b, 200, 350)
        self.call("export", edits={"transfer_path": "/private/valid.spvideo"})
        body = json.loads(self.repo.exports["/private/valid.spvideo"])["body"]
        row = body["state"]["sync"][0]
        row["id"] = "Legacy_Sync"
        body["state"]["sync"].extend([
            {**row, "source": b, "target": a, "source_ms": 350, "target_ms": 200},
            {**row, "id": "Other_Sync"}])
        self.repo.exports["/private/duplicate.spvideo"] = native_video._canonical({
            "body": body, "sha256": native_video._digest(body)})
        before, writes = self.repo.read(GAME, "video"), self.repo.writes
        with self.assertRaises(ValueError):
            native_video._state(body["state"])
        view = self.call("reload", edits={"transfer_path": "/private/duplicate.spvideo"})
        self.assertNotIn("confirmation", view)
        self.assertEqual((self.repo.read(GAME, "video"), self.repo.writes), (before, writes))

        revision, _ = before
        self.repo.write(GAME, "video", revision, body["state"], "test:legacy")
        before, writes = self.repo.read(GAME, "video"), self.repo.writes
        self.assertEqual(native_video._state(before[1], read_legacy_sync=True), before[1])
        projected = native_video._sync_display(before[1]["clips"], before[1]["sync"],
                                                "en-US", (a, 500))[1]
        self.assertEqual([r["id"] for r in projected], ["Legacy_Sync", "Legacy_Sync", "Other_Sync"])
        self.assertEqual([r["kind"] for r in projected], ["read_only", "read_only", "invalid"])
        for r in projected:
            self.assertIsNone(r["interval"])
            self.assertIsNone(r["frame"])
        for r in projected[:2]:
            self.assertIsNone(r["anchors"])
        for i in range(3):
            view = self.call("select-sync", str(i))
            self.assertEqual(view["status_code"], "mapping_read_only")
            self.assertIsNone(view["sync_projection"][i]["frame"])
        for action, value, edits in (
                ("correct-sync", "Legacy_Sync", {"sync_source_clip": a, "sync_target_clip": b,
                 "sync_source_time": "210", "sync_target_time": "360"}),
                ("save-sync", "", {"sync_source_clip": a, "sync_target_clip": b,
                 "sync_source_time": "210", "sync_target_time": "360"}),
                ("export", "", {"transfer_path": "/private/blocked.spvideo"})):
            self.call(action, value, edits=edits)
        self.assertNotIn("/private/blocked.spvideo", self.repo.exports)
        self.assertEqual((self.repo.read(GAME, "video"), self.repo.writes), (before, writes))

    # OpenAI-Codex_SyncPreflightAM: A blocked selection never authorizes correction.
    def test_pending_review_blocks_sync_selection_and_correction(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        row_id = self.call("select-sync", "0")["sync_projection"][0]["id"]
        self.call("select-clip", "0")
        pending = self.call("review-area", edits=AREA)["confirmation"]
        before = self.repo.read(GAME, "video")
        writes = self.repo.writes
        blocked = self.call("select-sync", "0")
        self.assertEqual(blocked["status_code"], "changed")
        self.assertEqual(blocked["sync_index"], -1)
        self.assertIsNone(self.video._sync_selection)
        self.assertNotIn("confirmation", blocked)
        edits = {"sync_source_clip": a, "sync_target_clip": b,
                 "sync_source_time": "210", "sync_target_time": "360"}
        rejected = self.call("correct-sync", row_id, edits=edits)
        self.assertEqual(rejected["status_code"], "changed")
        self.assertEqual((self.repo.read(GAME, "video"), self.repo.writes), (before, writes))
        self.call("cancel-review", pending["token"])
        selected = self.call("select-sync", "0")
        self.assertEqual(selected["status_code"], "ready")
        self.assertEqual(selected["sync_index"], 0)
        self.assertEqual(self.call("correct-sync", row_id, edits=edits)["status_code"], "saved")
        self.assertEqual(self.repo.writes, writes + 1)
    def test_correct_sync_records_one_compatible_summary(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        row_id = self.call("select-sync", "0")["sync_projection"][0]["id"]
        edits = {"sync_source_clip": a, "sync_target_clip": b,
                 "sync_source_time": "210", "sync_target_time": "360"}
        with patch.object(self.repo, "write", wraps=self.repo.write) as write:
            self.assertEqual(self.call("correct-sync", row_id, edits=edits)["status_code"], "saved")
            self.assertEqual(write.call_count, 1)
            self.assertEqual(write.call_args.args[4], "video:save-sync")
            self.call("correct-sync", "wrong", edits=edits)
            self.assertEqual(write.call_count, 1)

    def test_legacy_ids_are_exact_and_malformed_mappings_remain_read_only(self):
        a, b = self.sync_pair()
        self.save_sync(a, b, 200, 350)
        revision, state = self.repo.read(GAME, "video")
        state["clips"][0]["id"], state["clips"][1]["id"] = "Clip-A", "Clip_B"
        state["sync"][0].update(id="Legacy_Sync", source="Clip-A", target="Clip_B")
        self.repo.write(GAME, "video", revision, state, "test:legacy")
        view = self.call("select-sync", "0")
        self.assertEqual((view["sync_projection"][0]["id"], view["sync_projection"][0]["source"]),
                         ("Legacy_Sync", "Clip-A"))
        edits = {"sync_source_clip": "Clip-A", "sync_target_clip": "Clip_B",
                 "sync_source_time": "210", "sync_target_time": "360"}
        self.call("correct-sync", "legacy_sync", edits=edits)
        self.assertEqual(self.repo.read(GAME, "video")[1], state)
        self.call("select-sync", "0")
        self.call("correct-sync", "Legacy_Sync", edits=edits)
        revision, state = self.repo.read(GAME, "video")
        self.assertEqual(state["sync"][0]["source_ms"], 210)
        state["sync"][0]["source_ms"] = 1000
        self.repo.write(GAME, "video", revision, state, "test:legacy")
        before = self.repo.read(GAME, "video")
        view = self.call("select-sync", "0")
        self.assertEqual(view["status_code"], "mapping_read_only")
        self.assertIsNone(view["sync_projection"][0]["anchors"])
        self.assertIsNone(view["sync_projection"][0]["interval"])
        self.assertIsNone(view["sync_projection"][0]["frame"])
        self.call("correct-sync", "Legacy_Sync", edits=edits)
        self.assertEqual(self.repo.read(GAME, "video"), before)

    def test_sync_selected_during_busy_work_cannot_authorize_correction(self):
        a, b = self.sync_pair()
        row_id = self.save_sync(a, b, 200, 350)["sync_projection"][0]["id"]
        self.authorize()
        job = self.call("analyze", edits=AREA)["job"]["job_id"]
        self.call("select-sync", "0")
        self.assertEqual(self.call("cancel-job", job), {"released": True})
        before = self.repo.read(GAME, "video")
        self.call("correct-sync", row_id, edits={"sync_source_clip": a, "sync_target_clip": b,
                  "sync_source_time": "210", "sync_target_time": "360"})
        self.assertEqual(self.repo.read(GAME, "video"), before)

if __name__ == "__main__":
    unittest.main()
# OpenAI-Codex_RestoredProofAT
