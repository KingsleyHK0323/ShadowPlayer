"""Exercise studio services through the native JSONL protocol with synthetic data.

OpenAI-Codex_studio_exchange_qa
OpenAI-Codex_RoundtripFixR
OpenAI-Codex_RestoreJourneyY
"""

from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import struct

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app.native_engine import run_engine
from shadowplayer_worker.workspace.video_storage_io import StorageError
from shadowplayer_worker.workspace.video_registry import VideoUseLeases, inspect_source


AREA = {"region_left": "0", "region_top": "0", "region_right": "100", "region_bottom": "100"}
STROKES = [{"duration_ms": 100, "controls": [{"source": "keyboard", "code": "A", "slot": None}]}]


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


class _Wire:
    """Drive one in-process JSONL session without a subprocess or GUI."""

    def __init__(self, scenario):
        self.scenario = scenario
        self.output = bytearray()
        self.started = False
        self.identifier = 0

    def readline(self, _limit):
        try:
            if not self.started:
                self.started = True
                request = next(self.scenario)
            else:
                response = json.loads(bytes(self.output))
                self.output.clear()
                request = self.scenario.send(response)
        except StopIteration:
            return b""
        self.identifier += 1
        return (json.dumps({"id": self.identifier, **request}, allow_nan=False) + "\n").encode("utf-8")

    def write(self, data):
        self.output.extend(data)
        return len(data)

    def flush(self):
        pass


class StudioServiceRoundtripTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="shadowplayer-studio-services-", dir=os.environ.get("RUNNER_TEMP") or None)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.game = self.other = self.object_id = self.card_id = self.binding_id = None
        self.steps = None
        self.clip_bytes = synthetic_avi()
        self.clip_hash = sha256(self.clip_bytes).hexdigest()
        self.clip = self.root / "合成原片.avi"
        self.relinked = self.root / "合成重連.avi"
        for path in (self.clip, self.relinked):
            with path.open("xb") as stream:
                self.assertEqual(stream.write(self.clip_bytes), len(self.clip_bytes))

    def call(self, op, params, *, rejected=False, allow_rejected=False):
        response = yield {"op": op, "params": params}
        if rejected:
            self.assertFalse(response["ok"], response)
            self.assertEqual(response["error"], "delegate_error")
            return None
        if allow_rejected and not response["ok"]:
            self.assertEqual(response["error"], "delegate_error", response)
            return None
        self.assertTrue(response["ok"], response)
        return response["result"]

    def studio(self, action, value="", confirmed=False):
        return (yield from self.call("workspace_studio", dict(action=action, value=value, confirmed=confirmed)))

    def knowledge(self, action, value="", edits=None, language="en-US"):
        return (yield from self.call("workspace_knowledge", dict(
            action=action, value=value, edits=edits or {}, query="", filter=0, language=language)))

    def video(self, action, value="", edits=None, payload=None, *, game=None, rejected=False, allow_rejected=False):
        return (yield from self.call("workspace_video", dict(
            action=action, value=value, edits=edits or {}, payload=payload or {},
            language="en-US", game_id=game or self.game), rejected=rejected, allow_rejected=allow_rejected))

    def confirm_knowledge(self, review):
        self.assertTrue(review["reviewing"] and review["can_confirm"], review)
        result = yield from self.knowledge("confirm", review["review_id"])
        self.assertFalse(result["reviewing"], result)
        return result

    def create_game(self, name):
        yield from self.knowledge("new-game")
        review = yield from self.knowledge("save", edits={"game-name": name})
        return (yield from self.confirm_knowledge(review))["game_id"]

    def create_record(self, name):
        yield from self.knowledge("new")
        review = yield from self.knowledge("save", edits={"name": name})
        result = yield from self.confirm_knowledge(review)
        return next(row["id"] for row in result["rows"] if row["title"] == name)

    def assert_inactive(self, view):
        if view is not None:
            self.assertFalse(view["region_authorized"], view)
            self.assertNotIn("job", view)
            self.assertNotIn("preview_job", view)

    def assert_originals_unchanged(self):
        for path in (self.clip, self.relinked):
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), self.clip_hash)

    def assert_lease_held(self, path):
        source = inspect_source(str(path), self.clip_hash)
        with self.assertRaises(StorageError) as error:
            with VideoUseLeases().hold(source):
                self.fail("The active host job did not hold the source lease")
        self.assertEqual(error.exception.code, "source_in_use")

    def assert_lease_free(self, path):
        source = inspect_source(str(path), self.clip_hash)
        with VideoUseLeases().hold(source):
            pass

    def authorize(self):
        review = yield from self.video("review-area", edits=AREA)
        token = review["confirmation"]["token"]
        cancelled = yield from self.video("cancel-review", token)
        self.assertFalse(cancelled["region_authorized"], cancelled)
        self.assertNotIn("confirmation", cancelled)
        review = yield from self.video("review-area", edits=AREA)
        token = review["confirmation"]["token"]
        result = yield from self.video("confirm-review", token, edits=AREA)
        self.assertTrue(result["region_authorized"], result)

    def initial_session(self):
        yield from self.call("workspace_root_open", {"value": str(self.root), "confirmed": False})
        self.assertEqual((yield from self.studio("games"))["games"], [])
        yield from self.knowledge("new-game")
        review = yield from self.knowledge("save", edits={"game-name": "Synthetic A"})
        self.assertTrue(review["can_confirm"])
        yield from self.knowledge("cancel-review")
        yield from self.knowledge("discard")
        self.assertEqual((yield from self.studio("games"))["games"], [])
        self.game = yield from self.create_game("Synthetic A")
        self.assertRegex(self.game, r"^[0-9a-f]{32}$")
        yield from self.knowledge("new-field")
        review = yield from self.knowledge("save", edits={
            "field-key": "rarity", "field-label": "Rarity", "field-kind": "text", "required": "false"})
        yield from self.confirm_knowledge(review)
        self.object_id = yield from self.create_record("Synthetic object")
        yield from self.knowledge("section", "2")
        self.card_id = yield from self.create_record("Synthetic card")
        yield from self.knowledge("section", "1")
        yield from self.knowledge("new-profile")
        review = yield from self.knowledge("save", edits={"profile-name": "Synthetic profile"})
        yield from self.confirm_knowledge(review)
        yield from self.knowledge("new")
        review = yield from self.knowledge("save", edits={
            "binding-action": "Move", "strokes": json.dumps(STROKES)})
        result = yield from self.confirm_knowledge(review)
        self.binding_id = next(row["id"] for row in result["rows"] if row["title"] == "Move")
        history = yield from self.knowledge("section", "4")
        self.steps = history["steps"]
        self.assertGreaterEqual(len(self.steps), 5)
        self.assertEqual([int(row["id"]) for row in self.steps], list(range(len(self.steps), 0, -1)))

        added = yield from self.video("add-clip", edits={
            "video_path": str(self.clip), "clip_start": "0", "clip_end": "1000"},
            payload={"clip_sha256": self.clip_hash})
        self.assertEqual(added["clip_index"], 0)
        self.assertFalse(added["region_authorized"])
        yield from self.authorize()
        cancelled_job = (yield from self.video("analyze", edits=AREA))["job"]
        self.assert_lease_held(self.clip)
        cancelled = yield from self.video("cancel-job")
        self.assertTrue(cancelled["busy"], cancelled)
        self.assertEqual(cancelled["job_control"], {"job_id": cancelled_job["job_id"], "cancelled": True})
        self.assert_lease_held(self.clip)
        released = yield from self.video("cancel-job", cancelled_job["job_id"])
        self.assertEqual(released, {"released": True})
        self.assertFalse((yield from self.video("refresh"))["busy"])
        self.assert_lease_free(self.clip)
        job = (yield from self.video("analyze", edits=AREA))["job"]
        self.assert_lease_held(self.clip)
        frames = [{"at_ms": at, "luma": [30] * 64, "change_milli": 10, "dx": None, "dy": None}
                  for at in (100, 200)]
        batch = {**job, "complete": True, "processed_frames": 2, "frames": frames}
        self.assertEqual((yield from self.video("ingest", payload=batch))["ingested"], 2)
        self.assert_lease_free(self.clip)
        link = {"binding_id": self.binding_id, "object_id": self.object_id, "card_id": self.card_id}
        for at in ("100", "200"):
            yield from self.video("save-annotation", edits={"annotation_time": at,
                                                           "annotation_value": json.dumps(link)})
        yield from self.video("select-storage", "0")
        storage_review = yield from self.video("review-unlink", "0")
        confirmation = storage_review["confirmation"]
        self.assertEqual(confirmation["kind"], "review-unlink")
        self.assertEqual(confirmation["details"]["game_id"], self.game)
        self.assertEqual(confirmation["details"]["path"], str(self.clip))
        cancelled = yield from self.video("cancel-review", confirmation["token"])
        self.assertNotIn("confirmation", cancelled)
        self.assert_originals_unchanged()

        pending = yield from self.video("review-area", edits=AREA)
        stale_token = pending["confirmation"]["token"]
        self.assertEqual((yield from self.studio("revoke"))["status"], "revoked")
        yield from self.video("refresh", rejected=True)
        yield from self.studio("select", self.game)
        yield from self.video("select-clip", "0")
        stale = yield from self.video("confirm-review", stale_token, edits=AREA, allow_rejected=True)
        self.assert_inactive(stale)
        yield from self.studio("select", self.game)
        yield from self.video("select-clip", "0")
        yield from self.video("select-storage", "0")
        relinked = yield from self.video("relink", payload={
            "clip_sha256": self.clip_hash, "path": str(self.relinked)})
        self.assertFalse(relinked["region_authorized"])
        yield from self.video("select-clip", "0")
        yield from self.authorize()
        revoked_job = (yield from self.video("analyze", edits=AREA))["job"]
        self.assert_lease_held(self.relinked)
        # The host stops and joins the decoder before acknowledging its lease.
        stop = yield from self.video("cancel-job")
        self.assertEqual(stop["job_control"], {"job_id": revoked_job["job_id"], "cancelled": True})
        self.assertTrue(stop["busy"])
        self.assert_lease_held(self.relinked)
        self.assertEqual((yield from self.video("cancel-job", revoked_job["job_id"])), {"released": True})
        self.assertEqual((yield from self.studio("revoke"))["status"], "revoked")
        self.assert_lease_free(self.relinked)
        yield from self.studio("select", self.game)
        yield from self.video("select-clip", "0")
        stale_batch = {**revoked_job, "complete": True, "processed_frames": 1,
                       "frames": [{"at_ms": 300, "luma": [30] * 64, "change_milli": 10, "dx": None, "dy": None}]}
        stale = yield from self.video("ingest", payload=stale_batch, allow_rejected=True)
        if stale is not None:
            self.assertNotIn("ingested", stale)
            self.assert_inactive(stale)
        self.assert_originals_unchanged()

        self.other = yield from self.create_game("Synthetic B")
        self.assertNotEqual(self.game, self.other)
        other_video = yield from self.video("refresh", game=self.other)
        self.assertEqual(other_video["clips"], [])
        self.assertEqual(other_video["observations"], [])
        self.assert_inactive(other_video)
        yield from self.video("refresh", game=self.game, rejected=True)
        other_view = yield from self.knowledge("refresh")
        self.assertEqual(other_view["game_id"], self.other)
        self.assertEqual(other_view["rows"], [])
        yield from self.studio("select", self.game)
        self.assertFalse((yield from self.video("refresh"))["region_authorized"])
        self.assert_originals_unchanged()

    def reopened_session(self):
        yield from self.call("workspace_root_open", {"value": str(self.root), "confirmed": False})
        games = (yield from self.studio("games"))["games"]
        self.assertEqual({g["id"] for g in games}, {self.game, self.other})
        yield from self.studio("select", self.game)
        for language in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            result = yield from self.knowledge("refresh", language=language)
            self.assertEqual(result["game_id"], self.game)
            self.assertEqual([row["id"] for row in result["steps"]], [row["id"] for row in self.steps])
        result = yield from self.knowledge("section", "0")
        self.assertEqual(result["rows"][0]["id"], self.object_id)
        result = yield from self.knowledge("section", "2")
        self.assertEqual(result["rows"][0]["id"], self.card_id)
        result = yield from self.knowledge("section", "1")
        self.assertEqual(result["rows"][0]["id"], self.binding_id)
        view = yield from self.video("select-clip", "0")
        self.assertFalse(view["region_authorized"])
        self.assertEqual(len(view["observations"]), 2)
        self.assertNotIn("job", (yield from self.video("analyze", edits=AREA)))
        yield from self.studio("select", self.game)
        self.assert_originals_unchanged()

        # A stored path alone does not grant a fresh source lease.
        yield from self.video("select-storage", "0")
        yield from self.video("relink", payload={"clip_sha256": self.clip_hash, "path": str(self.relinked)})
        yield from self.video("select-clip", "0")
        yield from self.authorize()

        missing = self.root / "不存在的原片.avi"
        self.assertFalse(missing.exists())
        failed = yield from self.video("add-clip", edits={
            "video_path": str(missing), "clip_start": "0", "clip_end": "1000"},
            payload={"clip_sha256": self.clip_hash}, allow_rejected=True)
        self.assert_inactive(failed)
        yield from self.studio("select", self.game)
        result = yield from self.video("analyze", edits=AREA, allow_rejected=True)
        self.assert_inactive(result)
        self.assertFalse(missing.exists())
        yield from self.studio("select", self.game)
        yield from self.video("select-storage", "0")
        wrong_hash = yield from self.video("relink", payload={
            "clip_sha256": "0" * 64, "path": str(self.clip)}, allow_rejected=True)
        self.assert_inactive(wrong_hash)
        self.assert_originals_unchanged()

    def restore_game_session(self):
        source = self.root / "origin"
        destination = self.root / "destination"
        source.mkdir()
        destination.mkdir()
        yield from self.call("workspace_root_open", {"value": str(source), "confirmed": False})
        self.game = yield from self.create_game("Source game")
        yield from self.knowledge("new-field")
        review = yield from self.knowledge("save", edits={
            "field-key": "rarity", "field-label": "Rarity", "field-kind": "text", "required": "false"})
        yield from self.confirm_knowledge(review)
        personal = "Personal " + self.game
        yield from self.knowledge("new")
        review = yield from self.knowledge("save", edits={"name": personal, "rarity": self.game})
        result = yield from self.confirm_knowledge(review)
        object_id = next(row["id"] for row in result["rows"] if row["title"] == personal)
        yield from self.knowledge("select", object_id)
        review = yield from self.knowledge("save", edits={"cost": "2"})
        yield from self.confirm_knowledge(review)
        yield from self.knowledge("section", "2")
        card_id = yield from self.create_record("Catalogue card")
        yield from self.knowledge("section", "1")
        yield from self.knowledge("new-profile")
        review = yield from self.knowledge("save", edits={"profile-name": "Personal controls"})
        yield from self.confirm_knowledge(review)
        yield from self.knowledge("new")
        review = yield from self.knowledge("save", edits={
            "binding-action": "Move", "strokes": json.dumps(STROKES)})
        result = yield from self.confirm_knowledge(review)
        binding_id = next(row["id"] for row in result["rows"] if row["title"] == "Move")
        yield from self.knowledge("section", "0")
        backup = source / "knowledge.json"
        review = yield from self.knowledge("review-export", str(backup))
        self.assertTrue(review["can_confirm"])
        self.assertFalse(backup.exists())
        yield from self.confirm_knowledge(review)
        backup_bytes = backup.read_bytes()
        original = json.loads(backup_bytes)
        self.assertEqual(original["game_id"], self.game)
        self.assertEqual(original["manual"]["records"][0]["id"], object_id)
        self.assertEqual(original["manual"]["records"][0]["version"], 2)
        self.assertEqual(original["catalogue"]["records"][0]["id"], card_id)
        self.assertEqual(original["bindings"]["games"][0]["profiles"][0]["bindings"][0]["id"], binding_id)

        # A live source authorization must not become authority for the new game.
        added = yield from self.video("add-clip", edits={
            "video_path": str(self.clip), "clip_start": "0", "clip_end": "1000"},
            payload={"clip_sha256": self.clip_hash})
        self.assertEqual(added["clip_index"], 0)
        yield from self.authorize()
        source_db = source / ".shadowplayer-studio" / self.game / "learning.spdb"
        source_bytes = source_db.read_bytes()
        copied = destination / "knowledge.json"
        with copied.open("xb") as stream:
            self.assertEqual(stream.write(backup_bytes), len(backup_bytes))
        yield from self.call("workspace_root_open", {"value": str(destination), "confirmed": False})
        self.assertEqual((yield from self.studio("games"))["games"], [])
        yield from self.knowledge("restore-game")
        review = yield from self.knowledge("save", edits={
            "game-name": "Restored game", "restore-path": str(copied)})
        self.assertTrue(review["reviewing"] and review["can_confirm"], review)
        self.assertTrue(any(str(copied) in line for line in review["review_lines"]))
        cancelled = yield from self.knowledge("cancel-review")
        self.assertFalse(cancelled["reviewing"])
        self.assertEqual((yield from self.studio("games"))["games"], [])
        yield from self.knowledge("discard")
        yield from self.knowledge("restore-game")
        review = yield from self.knowledge("save", edits={
            "game-name": "Restored game", "restore-path": str(copied)})
        restored = yield from self.confirm_knowledge(review)
        new_id = restored["game_id"]
        self.assertRegex(new_id, r"^[0-9a-f]{32}$")
        self.assertNotEqual(new_id, self.game)
        self.assertTrue(any(line.endswith(" · " + new_id) for line in review["review_lines"]))
        self.assertEqual((yield from self.studio("games"))["games"],
                         [{"id": new_id, "name": "Restored game"}])
        history = yield from self.knowledge("section", "4")
        self.assertEqual([row["id"] for row in history["steps"]], ["1"])
        yield from self.knowledge("section", "0")
        exported = destination / "restored.json"
        review = yield from self.knowledge("review-export", str(exported))
        yield from self.confirm_knowledge(review)
        actual = json.loads(exported.read_bytes())

        # Rebind only schema-owned identifiers; retain personal text and nested history.
        from copy import deepcopy
        expected = deepcopy(original)
        expected["game_id"] = new_id
        for key in ("manual", "catalogue"):
            archive = expected[key]
            archive["game_id"] = new_id
            for step in archive["steps"]:
                if step["action"] in ("create_game", "set_fields", "restore_archive", "import_records"):
                    self.assertEqual(step["subject"], self.game)
                    step["subject"] = new_id
                    if step["action"] == "create_game":
                        self.assertEqual(step["after"], self.game)
                        step["after"] = new_id
        expected["bindings"]["games"][0]["game_id"] = new_id
        expected["steps"] = [{"number": 1, "action": "restore", "section": 0, "subject": ""}]
        self.assertEqual(json.dumps(actual, sort_keys=True, ensure_ascii=False, allow_nan=False),
                         json.dumps(expected, sort_keys=True, ensure_ascii=False, allow_nan=False))
        self.assertEqual(actual["manual"]["records"][0]["values"]["rarity"], self.game)
        self.assertEqual(actual["manual"]["records"][0]["values"]["name"], personal)
        self.assertEqual(source_db.read_bytes(), source_bytes)
        self.assertEqual(backup.read_bytes(), backup_bytes)
        self.assertEqual(copied.read_bytes(), backup_bytes)

        video = yield from self.video("refresh", game=new_id)
        self.assertEqual(video["clips"], [])
        self.assertEqual(video["observations"], [])
        self.assert_inactive(video)
        self.assert_inactive((yield from self.video("analyze", edits=AREA, game=new_id, allow_rejected=True)))
        yield from self.call("workspace_root_switch", {"value": "0", "confirmed": False})
        yield from self.studio("select", self.game)
        source_video = yield from self.video("refresh", game=self.game)
        self.assertFalse(source_video["region_authorized"])
        self.assertNotIn("job", source_video)
        yield from self.call("workspace_root_switch", {"value": "1", "confirmed": False})
        yield from self.studio("select", new_id)
        self.assert_inactive((yield from self.video("refresh", game=new_id)))
        self.assertEqual(source_db.read_bytes(), source_bytes)
        self.assert_originals_unchanged()

    # OpenAI-Codex_LanguageJourneyAA: Exercise localized views without committing drafts.
    def test_language_refresh_preserves_draft_and_pending_review(self):
        def scenario():
            yield from self.call("workspace_root_open", {"value": str(self.root), "confirmed": False})
            self.game = yield from self.create_game("Language journey")
            self.object_id = yield from self.create_record("Original name")
            added = yield from self.video("add-clip", edits={
                "video_path": str(self.clip), "clip_start": "0", "clip_end": "1000"},
                payload={"clip_sha256": self.clip_hash})
            self.assertFalse(added["region_authorized"])
            history = yield from self.knowledge("section", "4")
            original_steps = history["steps"]
            entries = yield from self.knowledge("section", "0")
            original = next(row for row in entries["rows"] if row["id"] == self.object_id)
            self.assertEqual(original["title"], "Original name")
            yield from self.knowledge("select", self.object_id)
            draft = "Unsaved name"
            edited = yield from self.knowledge("edit", edits={"name": draft})
            self.assertTrue(edited["dirty"])

            # These literals also distinguish the US and UK video spelling.
            languages = (
                ("en-US", "Name", "Save", "Not authorized"),
                ("en-GB", "Name", "Save", "Not authorised"),
                ("zh-HK", "名稱", "儲存", "尚未授權"),
                ("zh-TW", "名稱", "儲存", "尚未授權"),
                ("zh-CN", "名称", "保存", "尚未授权"),
                ("en-US", "Name", "Save", "Not authorized"),
            )
            token = None
            for reviewing in (False, True):
                if reviewing:
                    review = yield from self.knowledge("save")
                    self.assertTrue(review["reviewing"] and review["can_confirm"], review)
                    token = review["review_id"]
                    self.assertTrue(token)
                for language, name_label, save_label, video_status in languages:
                    view = yield from self.knowledge("refresh", language=language)
                    self.assertEqual(view["game_id"], self.game)
                    self.assertTrue(view["dirty"])
                    self.assertEqual(view["selected_id"], self.object_id)
                    name = next(field for field in view["fields"] if field["id"] == "name")
                    self.assertEqual((name["label"], name["kind"], name["value"]),
                                     (name_label, "text", draft))
                    self.assertEqual(view["reviewing"], reviewing)
                    self.assertEqual(view["review_id"], token or "")
                    if reviewing:
                        self.assertTrue(view["can_confirm"])
                        self.assertEqual(view["review_title"], save_label)
                        self.assertEqual(view["review_lines"], [f"{save_label} · {self.object_id}"])
                    video = yield from self.call("workspace_video", {
                        "action": "refresh", "value": "", "edits": {}, "payload": {},
                        "language": language, "game_id": self.game})
                    self.assertEqual(video["clips"][0]["status"], video_status)
                    self.assertEqual(video["clips"][0]["path"], str(self.clip))
                    self.assertFalse(video["region_authorized"])
                    self.assertNotIn("job", video)
                    self.assertNotIn("confirmation", video)
                    self.assert_originals_unchanged()

            cancelled = yield from self.knowledge("cancel-review")
            self.assertFalse(cancelled["reviewing"])
            self.assertTrue(cancelled["dirty"])
            discarded = yield from self.knowledge("discard")
            self.assertFalse(discarded["dirty"])
            restored = next(row for row in discarded["rows"] if row["id"] == self.object_id)
            self.assertEqual((restored["title"], restored["version"]),
                             (original["title"], original["version"]))
            history = yield from self.knowledge("section", "4")
            self.assertEqual(history["steps"], original_steps)
            self.assert_originals_unchanged()

        wire = _Wire(scenario())
        self.assertEqual(run_engine(wire, wire), 0)

    def test_restore_game_from_manual_backup(self):
        wire = _Wire(self.restore_game_session())
        self.assertEqual(run_engine(wire, wire), 0)

    def test_native_jsonl_studio_roundtrip(self):
        for scenario in (self.initial_session(), self.reopened_session()):
            wire = _Wire(scenario)
            self.assertEqual(run_engine(wire, wire), 0)


# OpenAI-Codex_studio_exchange_qa
# OpenAI-Codex_studio_service_e2e
if __name__ == "__main__":
    unittest.main()
