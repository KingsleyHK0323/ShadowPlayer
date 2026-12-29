"""Hosted synthetic end-to-end acceptance for video storage ownership.

OpenAI-Codex_storage_wire_qa
"""

from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

# OpenAI-Codex_SourceCode03

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app.native_workspace import NativeWorkspace
from shadowplayer_worker.app import native_video
from shadowplayer_worker.workspace.learning_store_v2 import LearningStore


_HOSTED = (
    os.environ.get("GITHUB_ACTIONS") == "true"
    and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
    and os.environ.get("RUNNER_OS") in ("Windows", "Linux")
    and bool(os.environ.get("RUNNER_TEMP"))
)
_AREA = {"region_left": "0", "region_top": "0", "region_right": "100", "region_bottom": "100"}
_SYNTHETIC = b"\x00\x00\x00\x18ftypisom" + b"synthetic storage wire fixture"


@unittest.skipUnless(_HOSTED, "requires GitHub-hosted Windows or Linux")
class StudioStorageWireTests(unittest.TestCase):
    def test_reviewed_game_export_and_confirmed_source_removal(self):
        # All paths and bytes are created inside this test's isolated hosted directory.
        with tempfile.TemporaryDirectory(prefix="shadowplayer-storage-wire-",
                                         dir=os.environ["RUNNER_TEMP"]) as temporary:
            root = Path(temporary).resolve(strict=True)
            source = root / "synthetic.mp4"
            archive = root / "reviewed.spvideo"
            source.write_bytes(_SYNTHETIC)
            digest = sha256(_SYNTHETIC).hexdigest()
            workspace = NativeWorkspace()
            try:
                def studio(action, value=""):
                    return workspace.handle("workspace_studio", {
                        "action": action, "value": value, "confirmed": False})

                def knowledge(action, value="", edits=None):
                    return workspace.handle("workspace_knowledge", {
                        "action": action, "value": value, "edits": edits or {},
                        "query": "", "filter": 0, "language": "en-US"})

                def confirm_knowledge(review):
                    self.assertTrue(review["reviewing"] and review["can_confirm"], review)
                    result = knowledge("confirm", review["review_id"])
                    self.assertFalse(result["reviewing"], result)
                    return result

                def record(name):
                    knowledge("new")
                    result = confirm_knowledge(knowledge("save", edits={"name": name}))
                    return next(row["id"] for row in result["rows"] if row["title"] == name)

                game = None

                def video(action, value="", edits=None, payload=None):
                    return workspace.handle("workspace_video", {
                        "action": action, "value": value, "edits": edits or {},
                        "payload": payload or {}, "language": "en-US", "game_id": game})

                def authorize():
                    review = video("review-area", edits=_AREA)["confirmation"]
                    view = video("confirm-review", review["token"], edits=_AREA)
                    self.assertTrue(view["region_authorized"], view)

                def delete_review():
                    return video("review-delete", "0")["confirmation"]

                def assert_no_delete(view):
                    self.assertNotIn("confirmation", view)
                    self.assertTrue(source.exists())

                workspace.handle("workspace_root_open", {"value": str(root), "confirmed": False})
                knowledge("new-game")
                game = confirm_knowledge(knowledge("save", edits={"game-name": "Synthetic wire"}))["game_id"]
                object_id = record("Synthetic object")
                knowledge("section", "2")
                card_id = record("Synthetic card")
                knowledge("section", "1")
                knowledge("new-profile")
                confirm_knowledge(knowledge("save", edits={"profile-name": "Synthetic profile"}))
                knowledge("new")
                strokes = [{"duration_ms": 100, "controls": [
                    {"source": "keyboard", "code": "A", "slot": None}]}]
                result = confirm_knowledge(knowledge("save", edits={
                    "binding-action": "Move", "strokes": json.dumps(strokes)}))
                binding_id = next(row["id"] for row in result["rows"] if row["title"] == "Move")
                link = {"binding_id": binding_id, "object_id": object_id, "card_id": card_id}

                added = video("add-clip", edits={"video_path": str(source), "clip_start": "0",
                              "clip_end": "1000"}, payload={"clip_sha256": digest})
                self.assertFalse(added["region_authorized"])
                pending = video("review-area", edits=_AREA)["confirmation"]["token"]
                self.assertEqual(studio("revoke")["status"], "revoked")
                studio("select", game)
                video("select-clip", "0")
                stale = video("confirm-review", pending, edits=_AREA)
                self.assertFalse(stale["region_authorized"])
                # A revoked session requires an explicit source binding again.
                studio("select", game)
                video("select-storage", "0")
                video("relink", payload={"clip_sha256": digest, "path": str(source)})
                video("select-clip", "0")
                authorize()

                job = video("analyze", edits=_AREA)["job"]
                frames = [{"at_ms": at, "luma": [30] * 64, "change_milli": 10,
                           "dx": None, "dy": None} for at in (100, 200)]
                ingested = video("ingest", payload={**job, "complete": True,
                                 "processed_frames": 2, "frames": frames})
                self.assertEqual(ingested["ingested"], 2)
                for at in ("100", "200"):
                    view = video("save-annotation", edits={"annotation_time": at,
                                                          "annotation_value": json.dumps(link)})
                    self.assertEqual(view["review_stage"], 0)
                video("select-storage", "0")
                self.assertFalse(video("refresh")["can_delete_original"])
                video("export", edits={"transfer_path": str(archive)})
                self.assertTrue(archive.is_file())
                ready = video("refresh")
                self.assertTrue(ready["can_delete_original"], ready)
                self.assertEqual(ready["storage_items"][0]["clip_sha256"], digest)

                # An active analysis or preview must retain its lease until the host joins.
                active = video("analyze", edits=_AREA)["job"]
                blocked = video("review-delete", "0")
                assert_no_delete(blocked)
                self.assertEqual(blocked["status_code"], "busy", blocked)
                self.assertFalse(blocked["can_delete_original"])
                video("cancel-job")
                video("cancel-job", active["job_id"])
                preview = video("seek", "0.5", edits=_AREA)["preview_job"]
                blocked = video("review-delete", "0")
                assert_no_delete(blocked)
                self.assertEqual(blocked["status_code"], "busy", blocked)
                self.assertFalse(blocked["can_delete_original"])
                video("finish-preview", preview["job_id"])

                first = delete_review()
                self.assertEqual(first["kind"], "review-delete")
                self.assertEqual(first["details"], {"game_id": game, "clip_id": job["clip_id"],
                                 "path": str(source), "index": 0, "stage": 1})
                self.assertRegex(first["token"], r"^[0-9a-f]{32}$")
                video("cancel-review", first["token"])
                self.assertTrue(source.exists())
                first = delete_review()
                second = video("confirm-review", first["token"])["confirmation"]
                self.assertEqual(second["details"]["stage"], 2)
                self.assertNotEqual(first["token"], second["token"])
                video("cancel-review", second["token"])
                self.assertTrue(source.exists())

                first = delete_review()
                second = video("confirm-review", first["token"])["confirmation"]
                self.assertTrue(source.exists())
                done = video("confirm-review", second["token"])
                self.assertNotIn("confirmation", done)
                # Report only a bounded status when the hosted deletion fails.
                self.assertEqual(done.get("status_code") if done.get("status_code") in
                                 ("saved", "changed", "invalid", "busy", "unbound", "ready")
                                 else "other", "saved")
                self.assertFalse(source.exists())
                self.assertTrue(archive.is_file())

                # Reopen the independently written SQLite snapshot without the source.
                snapshots = list((root / ".shadowplayer-studio" / game).glob("video-result-*.spdb"))
                self.assertEqual(len(snapshots), 1)
                store = LearningStore.from_bytes(snapshots[0].read_bytes(), game)
                try:
                    _, state = store.read_document("video")
                    book, features, model = native_video._model(state)
                    feature = next(f for f in features if f.clip_id == job["clip_id"])
                    prediction = model.predict(feature.frame, book.get_scope(feature.scope_id), feature.masks)
                    self.assertEqual(prediction.status, "predicted")
                    self.assertEqual(tuple(prediction.label), (binding_id, object_id, card_id))
                    self.assertGreaterEqual(prediction.support, 2)
                finally:
                    store.close()
                video("select-clip", "0")
                evidence = feature.evidence_id
                prediction = video("predict", payload={"evidence_id": evidence})["prediction"]
                self.assertEqual(prediction["status"], "predicted")
                self.assertEqual(prediction["label"], [binding_id, object_id, card_id])

                # A changed synthetic source cannot be authorized using its old digest.
                changed = root / "changed.mp4"
                changed.write_bytes(_SYNTHETIC)
                video("add-clip", edits={"video_path": str(changed), "clip_start": "0",
                      "clip_end": "1000"}, payload={"clip_sha256": digest})
                changed.write_bytes(_SYNTHETIC + b"changed")
                video("select-storage", "1")
                rejected = video("relink", payload={"clip_sha256": digest, "path": str(changed)})
                self.assertEqual(rejected.get("status_code") if rejected.get("status_code") in
                                 ("changed", "invalid", "saved", "source_required") else "other", "changed")
                # A changed source revokes the Studio video session.
                with self.assertRaisesRegex(ValueError, "^workspace_studio$"):
                    video("select-clip", "1")
                selected = studio("select", game)
                self.assertEqual((selected["status"], selected["game_id"]), ("ready", game))
                video("select-storage", "1")
                rejected = video("relink", payload={"clip_sha256": digest, "path": str(changed)})
                self.assertEqual(rejected.get("status_code") if rejected.get("status_code") in
                                 ("changed", "invalid", "saved", "source_required") else "other", "changed")
                with self.assertRaisesRegex(ValueError, "^workspace_studio$"):
                    video("select-clip", "1")
                self.assertEqual(studio("select", game)["status"], "ready")
                video("select-clip", "1")
                denied = video("review-area", edits=_AREA)
                self.assertNotIn("confirmation", denied)
                self.assertFalse(denied["region_authorized"])
                self.assertEqual(denied.get("status_code") if denied.get("status_code") in
                                 ("source_required", "changed", "invalid") else "other", "source_required")
                self.assertTrue(changed.exists())
                self.assertEqual(changed.read_bytes(), _SYNTHETIC + b"changed")
            finally:
                workspace.close()


if __name__ == "__main__":
    unittest.main()
