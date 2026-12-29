"""Hosted synthetic end-to-end acceptance for video storage ownership.

OpenAI-Codex_storage_wire_qa
OpenAI-Codex_PostRemoveExportAA
OpenAI-Codex_SavedResultWireAB
OpenAI-Codex_SavedResultWireAC
OpenAI-Codex_ColdEngineAE
OpenAI-Codex_ColdUnboundAG
OpenAI-Codex_RelinkJourneyAI
"""

from hashlib import sha256
import json
import math
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import unittest

# OpenAI-Codex_SourceCode03
# OpenAI-Codex_ColdSyntaxAJ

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


# OpenAI-Codex_ColdEngineAE: Only this hosted fixture may start a local engine.
_ENGINE_CWD = Path(__file__).resolve().parents[3] / "src" / "python"
_COLD_LIMIT = 10 * 1024 * 1024
_COLD_OPS = frozenset({"workspace_root_open", "workspace_studio", "workspace_video", "stop"})


def _cold_file(path):
    try:
        with path.open("rb") as stream:
            data = stream.read(8 * 1024 * 1024 + 1)
    except OSError:
        raise RuntimeError("cold_engine_file") from None
    if not 0 < len(data) <= 8 * 1024 * 1024:
        raise RuntimeError("cold_engine_file")
    return data


def _cold_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("cold_engine_json")
        result[key] = value
    return result


def _cold_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("cold_engine_json")
    return number


def _cold_constant(_value):
    raise ValueError("cold_engine_json")


class _ColdEngine:
    """A bounded, sequential JSONL client for one independently started engine."""

    def __init__(self, root):
        self._root = root
        self._process = None
        self._reader = None
        self._id = 0
        self.exited = False

    def __enter__(self):
        if not _HOSTED or not Path(sys.executable).is_absolute():
            raise RuntimeError("cold_engine_scope")
        env = {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONNOUSERSITE": "1",
               "TEMP": str(self._root), "TMP": str(self._root)}
        if os.name == "nt":
            for key in ("SystemRoot", "WINDIR"):
                if key in os.environ:
                    env[key] = os.environ[key]
        try:
            self._process = subprocess.Popen(
                [sys.executable, "-B", "-m", "shadowplayer_worker.app.native_engine", "--native-engine"],
                cwd=str(_ENGINE_CWD), env=env, shell=False, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except (OSError, ValueError):
            raise RuntimeError("cold_engine_start") from None
        return self

    def handle(self, op, params, *, expected_error=None):
        if op not in _COLD_OPS or type(params) is not dict or self._process is None:
            raise RuntimeError("cold_engine_request")
        self._id += 1
        identifier = self._id
        try:
            request = json.dumps({"id": identifier, "op": op, "params": params},
                                 ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8") + b"\n"
        except (ValueError, TypeError, UnicodeError, RecursionError):
            raise RuntimeError("cold_engine_request") from None
        if len(request) > 65536:
            raise RuntimeError("cold_engine_request")
        replies = queue.Queue(maxsize=1)
        process = self._process

        # Bound both pipe writes and reads. Never include child output in an error.
        def exchange():
            try:
                if process.stdin.write(request) != len(request):
                    replies.put(None)
                    return
                process.stdin.flush()
                replies.put(process.stdout.readline(_COLD_LIMIT + 2))
            except (OSError, ValueError):
                replies.put(None)

        self._reader = threading.Thread(target=exchange, daemon=True)
        self._reader.start()
        try:
            raw = replies.get(timeout=20)
        except queue.Empty:
            self._close()
            raise RuntimeError("cold_engine_timeout") from None
        self._reader.join(timeout=2)
        if self._reader.is_alive():
            self._close()
            raise RuntimeError("cold_engine_timeout")
        if type(raw) is not bytes or len(raw) > _COLD_LIMIT + 1 or not raw.endswith(b"\n"):
            raise RuntimeError("cold_engine_frame")
        try:
            reply = json.loads(raw[:-1].decode("utf-8", errors="strict"), object_pairs_hook=_cold_pairs,
                               parse_float=_cold_float, parse_constant=_cold_constant)
        except (ValueError, UnicodeError, RecursionError, OverflowError):
            raise RuntimeError("cold_engine_json") from None
        if type(reply) is not dict or type(reply.get("id")) is not int or reply["id"] != identifier:
            raise RuntimeError("cold_engine_reply")
        if expected_error is not None:
            if (expected_error != "delegate_error" or set(reply) != {"id", "ok", "error"}
                    or reply["ok"] is not False or reply["error"] != expected_error):
                raise RuntimeError("cold_engine_reply")
            return None
        if (set(reply) != {"id", "ok", "result"} or reply["ok"] is not True
                or type(reply["result"]) is not dict):
            raise RuntimeError("cold_engine_reply")
        return reply["result"]

    def _close(self):
        process = self._process
        if process is None:
            return
        try:
            if process.poll() is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
            process.wait(timeout=10)
            if self._reader is not None:
                self._reader.join(timeout=10)
                if self._reader.is_alive():
                    raise RuntimeError("cold_engine_cleanup")
            for stream in (process.stdin, process.stdout):
                if stream is not None:
                    stream.close()
        except (OSError, subprocess.TimeoutExpired):
            raise RuntimeError("cold_engine_cleanup") from None
        finally:
            self._process = None

    def __exit__(self, exc_type, _exc, _traceback):
        try:
            if exc_type is None:
                if self.handle("stop", {}) != {}:
                    raise RuntimeError("cold_engine_stop")
                self._process.stdin.close()
                try:
                    code = self._process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    raise RuntimeError("cold_engine_stop") from None
                if code != 0 or self._process.stdout.read(1) != b"":
                    raise RuntimeError("cold_engine_stop")
                self.exited = True
        finally:
            self._close()
        return False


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

                # The verified portable export remains usable after the last source is removed.
                original_export = archive.read_bytes()
                review = video("reload", edits={"transfer_path": str(archive)})["confirmation"]
                reloaded = video("confirm-review", review["token"],
                                 edits={"transfer_path": str(archive)},
                                 payload={"trusted_sha256": review["trusted_sha256"]})
                self.assertEqual(reloaded["status_code"], "saved", reloaded)
                self.assertFalse(reloaded["region_authorized"])
                self.assertFalse(reloaded["can_delete_original"])
                self.assertEqual(archive.read_bytes(), original_export)

                portable = root / "after-removal.spvideo"
                exported = video("export", edits={"transfer_path": str(portable)})
                self.assertEqual(exported["status_code"], "saved", exported)
                self.assertEqual(exported["status"], "Portable export saved and read back. No verifiable source binding is available. Reload this file to review it. This export grants no deletion permission.")
                self.assertFalse(exported["region_authorized"])
                self.assertFalse(exported["can_delete_original"])
                portable_bytes = portable.read_bytes()
                self.assertTrue(portable_bytes)
                self.assertFalse(source.exists())

                review = video("reload", edits={"transfer_path": str(portable)})["confirmation"]
                self.assertEqual(review["trusted_sha256"], sha256(portable_bytes).hexdigest())
                reloaded = video("confirm-review", review["token"],
                                 edits={"transfer_path": str(portable)},
                                 payload={"trusted_sha256": review["trusted_sha256"]})
                self.assertEqual(reloaded["status_code"], "saved", reloaded)
                self.assertFalse(reloaded["region_authorized"])
                video("select-clip", "0")
                prediction_after = video("predict", payload={"evidence_id": evidence})["prediction"]
                self.assertEqual(prediction_after, prediction)
                video("select-storage", "0")
                self.assertFalse(video("refresh")["can_delete_original"])
                denied = video("review-delete", "0")
                self.assertNotIn("confirmation", denied)
                self.assertEqual(denied["status_code"], "changed")
                self.assertFalse(denied["can_delete_original"])
                self.assertFalse(denied["region_authorized"])
                # A changed result revokes the Studio video session.
                with self.assertRaisesRegex(ValueError, "^workspace_studio$"):
                    video("refresh")
                selected = studio("select", game)
                self.assertEqual((selected["status"], selected["game_id"]), ("ready", game))
                selected_clip = video("select-clip", "0")
                self.assertFalse(selected_clip["region_authorized"])
                self.assertFalse(selected_clip["can_delete_original"])
                self.assertEqual(portable.read_bytes(), portable_bytes)
                self.assertEqual(archive.read_bytes(), original_export)
                self.assertFalse(source.exists())


                # OpenAI-Codex_SavedResultWireAB: Imported evidence is readable without a source grant.
                repository = workspace._studio._repository
                video_before = repository.read(game, "video")
                knowledge_before = repository.read(game, "knowledge")
                rows = video("refresh")["observations"]
                self.assertEqual(len(rows), 2)
                matching = [i for i, row in enumerate(rows)
                            if row["detail"].startswith(f"{feature.frame.at_ms} ms · ")]
                self.assertEqual(len(matching), 1)
                index = matching[0]
                proposal_id = rows[index]["title"]
                selected_view = video("select-observation", str(index), payload={"proposal_id": proposal_id})
                self.assertFalse(selected_view["region_authorized"])
                self.assertFalse(selected_view["can_delete_original"])
                selected = selected_view["selected_evidence"]
                self.assertEqual(selected["proposal_id"], proposal_id)
                self.assertEqual(selected["clip_id"], job["clip_id"])
                self.assertRegex(selected["receipt"], r"^[0-9a-f]{64}$")
                self.assertIs(selected["can_confirm"], False)
                self.assertIs(selected["can_correct"], False)
                lines = selected["description"].splitlines()
                replay = [line for line in lines if line.startswith("Saved replay")]
                other = [line for line in lines if line.startswith("Other sources")]
                self.assertEqual(len(replay), 1)
                self.assertEqual(len(other), 1)
                self.assertTrue(other[0].startswith("Other sources · insufficient"))
                names = ("Move", "Synthetic object", "Synthetic card")
                for ident, name in zip(prediction["label"], names):
                    self.assertTrue(ident in replay[0] or name in replay[0])
                self.assertRegex(replay[0], rf"(?<!\w){prediction['support']}(?!\w)")

                cleared = video("clear-observation")
                self.assertIsNone(cleared["selected_evidence"])
                self.assertEqual(cleared["observation_index"], -1)
                self.assertFalse(cleared["region_authorized"])
                self.assertFalse(cleared["can_delete_original"])
                self.assertEqual(video("predict", payload={"evidence_id": evidence})["prediction"], prediction)
                self.assertEqual(repository.read(game, "video"), video_before)
                self.assertEqual(repository.read(game, "knowledge"), knowledge_before)
                self.assertEqual(portable.read_bytes(), portable_bytes)
                self.assertEqual(archive.read_bytes(), original_export)
                self.assertFalse(source.exists())

                # A changed synthetic source cannot be authorized using its old digest.
                changed = root / "changed.mp4"
                changed.write_bytes(_SYNTHETIC)
                added = video("add-clip", edits={"video_path": str(changed), "clip_start": "0",
                              "clip_end": "1000"}, payload={"clip_sha256": digest})
                self.assertEqual(added["status_code"], "saved")
                self.assertFalse(added["region_authorized"])
                changed.write_bytes(_SYNTHETIC + b"changed")
                video("select-storage", "1")
                rejected = video("relink", payload={"clip_sha256": digest, "path": str(changed)})
                self.assertEqual(rejected["status_code"], "changed")
                self.assertNotIn("confirmation", rejected)
                self.assertFalse(rejected["region_authorized"])
                self.assertFalse(rejected["can_delete_original"])
                # Re-selecting the game does not rebind or authorize the changed file.
                with self.assertRaisesRegex(ValueError, "^workspace_studio$"):
                    video("select-clip", "1")
                selected = studio("select", game)
                self.assertEqual((selected["status"], selected["game_id"]), ("ready", game))
                video("select-storage", "1")
                rejected = video("relink", payload={"clip_sha256": digest, "path": str(changed)})
                self.assertEqual(rejected["status_code"], "changed")
                self.assertNotIn("confirmation", rejected)
                self.assertFalse(rejected["region_authorized"])
                self.assertFalse(rejected["can_delete_original"])
                with self.assertRaisesRegex(ValueError, "^workspace_studio$"):
                    video("select-clip", "1")
                selected = studio("select", game)
                self.assertEqual((selected["status"], selected["game_id"]), ("ready", game))
                video("select-clip", "1")
                denied = video("review-area", edits=_AREA)
                self.assertNotIn("confirmation", denied)
                self.assertFalse(denied["region_authorized"])
                self.assertFalse(denied["can_delete_original"])
                self.assertEqual(denied["status_code"], "source_required")
                self.assertTrue(changed.exists())
                self.assertEqual(changed.read_bytes(), _SYNTHETIC + b"changed")
            finally:
                workspace.close()

            # OpenAI-Codex_ColdStorageAD: Start a new session after closing the original.
            def open_game(session):
                opened = session.handle("workspace_root_open", {"value": str(root), "confirmed": False})
                self.assertTrue(opened.get("root_index") == 0 and opened.get("workspace_path") == str(root),
                                "cold_engine_root")
                selected = session.handle("workspace_studio", {
                    "action": "select", "value": game, "confirmed": False})
                self.assertTrue(selected.get("status") == "ready" and selected.get("game_id") == game,
                                "cold_engine_game")

            def cold_video(session, action, value="", edits=None, payload=None):
                return session.handle("workspace_video", {
                    "action": action, "value": value, "edits": edits or {},
                    "payload": payload or {}, "language": "en-US", "game_id": game})

            # OpenAI-Codex_ColdUnboundAG
# OpenAI-Codex_RelinkJourneyAI: A remaining registered path requires independent verification.
            unbound_notice = ("Export saved and read back. Independent source binding could not be verified. "
                              "Keep the export and inspect the source before managing it.")

            def reload_export(session, path, expected_bytes):
                review = cold_video(session, "reload", edits={"transfer_path": str(path)})["confirmation"]
                self.assertIs(review["requires_trust_reviews"], True)
                self.assertEqual(review["trusted_sha256"], sha256(expected_bytes).hexdigest())
                loaded = cold_video(session, "confirm-review", review["token"],
                                    edits={"transfer_path": str(path)},
                                    payload={"trusted_sha256": review["trusted_sha256"]})
                self.assertEqual(loaded["status_code"], "saved", loaded)
                self.assertFalse(loaded["region_authorized"])
                self.assertFalse(loaded["can_delete_original"])
                self.assertNotIn("confirmation", loaded)
                selected = cold_video(session, "select-clip", "0")
                self.assertFalse(selected["region_authorized"])
                self.assertFalse(selected["can_delete_original"])
                self.assertEqual(cold_video(session, "predict", payload={"evidence_id": evidence})["prediction"],
                                 prediction)

            # OpenAI-Codex_ColdPathAF: Stored paths are metadata, not live source grants.
            def check_cold_selection(view, index):
                items = view["storage_items"]
                self.assertTrue(len(items) == 2 and items[0]["title"] == job["clip_id"]
                                and items[0]["title"] != items[1]["title"]
                                and items[0]["clip_sha256"] == digest
                                and items[1]["clip_sha256"] == digest, "cold_engine_clips")
                # Deleting the first source cleared its persisted path. The later
                # changed clip retains its path but has no binding in this session.
                self.assertTrue(items[0]["path"] == "" and items[1]["path"] == str(changed)
                                and view["clips"][0]["path"] == ""
                                and view["clips"][1]["path"] == str(changed)
                                and view["clip_index"] == index, "cold_engine_metadata")
                self.assertTrue(view["moments"] == [] and not view["region_authorized"]
                                and not view["can_delete_original"], "cold_engine_grant")
                self.assertFalse(source.exists())

            # Check the portable model on its own, since reload can merge with workspace data.
            def check_portable_model(data):
                body = json.loads(data)["body"]
                self.assertEqual(body["game_id"], game)
                self.assertTrue(all(not c["path"] and c["area"] is None for c in body["state"]["clips"]))
                state = native_video._state(body["state"])
                book, features, model = native_video._model(state)
                self.assertEqual(sha256(model.to_bytes()).hexdigest(), body["model_sha256"])
                item = next(f for f in features if f.evidence_id == evidence)
                result = model.predict(item.frame, book.get_scope(item.scope_id), item.masks)
                self.assertEqual({"status": result.status, "label": list(result.label) if result.label else None,
                                  "support": result.support}, prediction)

            check_portable_model(original_export)
            cold_export = root / "cold-export.spvideo"
            self.assertFalse(cold_export.exists())
            cold = NativeWorkspace()
            try:
                open_game(cold)
                selected = cold_video(cold, "select-clip", "0")
                check_cold_selection(selected, 0)
                denied = cold_video(cold, "review-area", edits=_AREA)
                self.assertNotIn("confirmation", denied)
                self.assertEqual(denied["status_code"], "invalid")
                self.assertFalse(denied["region_authorized"])
                self.assertFalse(denied["can_delete_original"])
                # An empty persisted path is invalid and revokes the Studio session.
                with self.assertRaisesRegex(ValueError, "^workspace_studio$"):
                    cold_video(cold, "refresh")
                open_game(cold)
                selected = cold_video(cold, "select-clip", "1")
                check_cold_selection(selected, 1)
                denied = cold_video(cold, "review-area", edits=_AREA)
                self.assertNotIn("confirmation", denied)
                self.assertEqual(denied["status_code"], "source_required")
                self.assertFalse(denied["region_authorized"])
                self.assertFalse(denied["can_delete_original"])
                # A stored path without a binding does not revoke Studio.
                check_cold_selection(cold_video(cold, "refresh"), 1)
                revoked = cold.handle("workspace_studio", {
                    "action": "revoke", "value": "", "confirmed": False})
                self.assertEqual(revoked["status"], "revoked")
                with self.assertRaisesRegex(ValueError, "^workspace_studio$"):
                    cold_video(cold, "refresh")
                open_game(cold)
                cold_video(cold, "select-storage", "0")
                denied = cold_video(cold, "review-delete", "0")
                self.assertNotIn("confirmation", denied)
                self.assertEqual(denied["status_code"], "changed")
                self.assertFalse(denied["region_authorized"])
                self.assertFalse(denied["can_delete_original"])
                with self.assertRaisesRegex(ValueError, "^workspace_studio$"):
                    cold_video(cold, "refresh")
                open_game(cold)
                check_cold_selection(cold_video(cold, "select-clip", "0"), 0)
                reload_export(cold, archive, original_export)
                check_cold_selection(cold_video(cold, "refresh"), 0)
                self.assertEqual(changed.read_bytes(), _SYNTHETIC + b"changed")
                exported = cold_video(cold, "export", edits={"transfer_path": str(cold_export)})
                self.assertEqual(exported["status_code"], "export_unbound")
                self.assertEqual(exported["status"], unbound_notice)
                self.assertFalse(exported["region_authorized"])
                self.assertFalse(exported["can_delete_original"])
                cold_bytes = cold_export.read_bytes()
                self.assertTrue(cold_bytes)
                check_portable_model(cold_bytes)
            finally:
                cold.close()

            reopened = NativeWorkspace()
            try:
                open_game(reopened)
                reload_export(reopened, cold_export, cold_bytes)
            finally:
                reopened.close()
            self.assertEqual(cold_export.read_bytes(), cold_bytes)
            self.assertEqual(archive.read_bytes(), original_export)
            self.assertFalse(source.exists())

            # OpenAI-Codex_ColdEngineAE: Exercise two fresh processes after the original was removed.
            process_export = root / "process-cold-export.spvideo"
            self.assertTrue(not process_export.exists() and not source.exists(), "cold_engine_fixture")

            def process_open(engine):
                opened = engine.handle("workspace_root_open", {"value": str(root), "confirmed": False})
                self.assertTrue(opened.get("root_index") == 0 and opened.get("workspace_path") == str(root),
                                "cold_engine_root")
                selected = engine.handle("workspace_studio", {
                    "action": "select", "value": game, "confirmed": False})
                self.assertTrue(selected.get("status") == "ready" and selected.get("game_id") == game,
                                "cold_engine_game")

            def no_grant(view):
                self.assertTrue(view.get("region_authorized") is False
                                and view.get("can_delete_original") is False, "cold_engine_grant")

            def process_reload(engine, path, data):
                preview = cold_video(engine, "reload", edits={"transfer_path": str(path)})
                review = preview.get("confirmation")
                self.assertTrue(type(review) is dict and review.get("requires_trust_reviews") is True
                                and review.get("trusted_sha256") == sha256(data).hexdigest(),
                                "cold_engine_review")
                loaded = cold_video(engine, "confirm-review", review["token"],
                                    edits={"transfer_path": str(path)},
                                    payload={"trusted_sha256": review["trusted_sha256"]})
                self.assertTrue(loaded.get("status_code") == "saved" and "confirmation" not in loaded,
                                "cold_engine_reload")
                no_grant(loaded)
                selected = cold_video(engine, "select-clip", "0")
                no_grant(selected)
                result = cold_video(engine, "predict", payload={"evidence_id": evidence})
                self.assertTrue(result.get("prediction") == prediction, "cold_engine_prediction")

            def process_revoked(engine):
                engine.handle("workspace_video", {
                    "action": "refresh", "value": "", "edits": {}, "payload": {},
                    "language": "en-US", "game_id": game}, expected_error="delegate_error")

            def process_denied(engine):
                selected = cold_video(engine, "select-clip", "0")
                check_cold_selection(selected, 0)
                denied = cold_video(engine, "review-area", edits=_AREA)
                self.assertTrue("confirmation" not in denied and denied.get("status_code") == "invalid",
                                "cold_engine_empty_path")
                no_grant(denied)
                process_revoked(engine)
                process_open(engine)
                selected = cold_video(engine, "select-clip", "1")
                check_cold_selection(selected, 1)
                denied = cold_video(engine, "review-area", edits=_AREA)
                self.assertTrue("confirmation" not in denied and denied.get("status_code") == "source_required",
                                "cold_engine_unbound")
                no_grant(denied)
                check_cold_selection(cold_video(engine, "refresh"), 1)
                revoked = engine.handle("workspace_studio", {
                    "action": "revoke", "value": "", "confirmed": False})
                self.assertTrue(revoked.get("status") == "revoked", "cold_engine_revoke")
                process_revoked(engine)
                process_open(engine)
                cold_video(engine, "select-storage", "0")
                denied = cold_video(engine, "review-delete", "0")
                self.assertTrue("confirmation" not in denied and denied.get("status_code") == "changed",
                                "cold_engine_delete")
                no_grant(denied)
                process_revoked(engine)
                process_open(engine)
                check_cold_selection(cold_video(engine, "select-clip", "0"), 0)

            with _ColdEngine(root) as first_engine:
                process_open(first_engine)
                selected = cold_video(first_engine, "select-clip", "0")
                no_grant(selected)
                process_denied(first_engine)
                process_reload(first_engine, archive, original_export)
                # The remaining stored path is not a live binding in this process.
                check_cold_selection(cold_video(first_engine, "refresh"), 0)
                self.assertEqual(changed.read_bytes(), _SYNTHETIC + b"changed")
                self.assertTrue(not process_export.exists(), "cold_engine_destination")
                exported = cold_video(first_engine, "export", edits={"transfer_path": str(process_export)})
                self.assertTrue(exported.get("status_code") == "export_unbound"
                                and exported.get("status") == unbound_notice, "cold_engine_export")
                no_grant(exported)
                process_bytes = _cold_file(process_export)
                try:
                    check_portable_model(process_bytes)
                except (AssertionError, ValueError, KeyError, TypeError, StopIteration):
                    raise RuntimeError("cold_engine_model") from None
            self.assertTrue(first_engine.exited, "cold_engine_stop")

            with _ColdEngine(root) as second_engine:
                process_open(second_engine)
                process_reload(second_engine, process_export, process_bytes)
                process_denied(second_engine)
                # OpenAI-Codex_RelinkJourneyAI: A new path requires an explicit relink.
                # Only the synthetic bytes created by this hosted fixture are used.
                replacement = root / "relinked-synthetic.mp4"
                self.assertTrue(not replacement.exists(), "relink_destination")
                with replacement.open("xb") as stream:
                    self.assertEqual(stream.write(_SYNTHETIC), len(_SYNTHETIC))
                self.assertTrue(sha256(_cold_file(replacement)).hexdigest() == digest, "relink_fixture")
                before = cold_video(second_engine, "select-storage", "0")
                no_grant(before)
                self.assertTrue(before["storage_items"][0]["title"] == job["clip_id"]
                                and before["storage_items"][0]["path"] == "", "relink_selection")
                linked = cold_video(second_engine, "relink",
                                    payload={"clip_sha256": digest, "path": str(replacement)})
                self.assertTrue(linked.get("status_code") == "saved" and "confirmation" not in linked,
                                "relink_saved")
                no_grant(linked)
                selected = cold_video(second_engine, "select-clip", "0")
                no_grant(selected)
                item = selected["storage_items"][0]
                self.assertTrue(item["title"] == job["clip_id"] and item["clip_sha256"] == digest
                                and item["path"] == str(replacement)
                                and selected["clips"][0]["path"] == str(replacement), "relink_identity")
                self.assertTrue(selected["moments"] == [] and selected["can_analyze"] is False
                                and selected["observations"] == before["observations"], "relink_no_grant")
                result = cold_video(second_engine, "predict", payload={"evidence_id": evidence})
                self.assertTrue(result.get("prediction") == prediction, "relink_prediction")
                seek = cold_video(second_engine, "seek", "0.5", edits=_AREA)
                no_grant(seek)
                self.assertTrue("preview_job" not in seek and "job" not in seek, "relink_no_preview")
                cold_video(second_engine, "select-storage", "0")
                denied = cold_video(second_engine, "review-delete", "0")
                self.assertTrue("confirmation" not in denied and denied["can_delete_original"] is False,
                                "relink_no_delete")
                no_grant(denied)
                self.assertTrue(_cold_file(replacement) == _SYNTHETIC and not source.exists(),
                                "relink_source_unchanged")
            self.assertTrue(second_engine.exited, "cold_engine_stop")
            self.assertTrue(_cold_file(process_export) == process_bytes
                            and _cold_file(archive) == original_export
                            and _cold_file(portable) == portable_bytes and not source.exists()
                            and _cold_file(changed) == _SYNTHETIC + b"changed",
                            "cold_engine_sources_unchanged")


# OpenAI-Codex_InventoryJourneyY
@unittest.skipUnless(_HOSTED, "requires GitHub-hosted Windows or Linux")
class SharedReferenceJourneyTests(unittest.TestCase):
    def test_two_games_inventory_and_independent_review(self):
        # The only media paths used here are synthetic files inside the hosted fixture.
        with tempfile.TemporaryDirectory(prefix="shadowplayer-reference-wire-",
                                         dir=os.environ["RUNNER_TEMP"]) as temporary:
            root = Path(temporary).resolve(strict=True)
            source_a, source_b = root / "a.mp4", root / "b.mp4"
            source_a.write_bytes(_SYNTHETIC + b"A")
            source_b.write_bytes(_SYNTHETIC + b"B")
            digest_a = sha256(source_a.read_bytes()).hexdigest()
            digest_b = sha256(source_b.read_bytes()).hexdigest()
            archive = root / "b-reviewed.spvideo"
            workspace = NativeWorkspace()
            game = ""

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

            def video(action, value="", edits=None, payload=None, target=None):
                return workspace.handle("workspace_video", {
                    "action": action, "value": value, "edits": edits or {},
                    "payload": payload or {}, "language": "en-US",
                    "game_id": game if target is None else target})

            def add(source, digest):
                view = video("add-clip", edits={"video_path": str(source),
                             "clip_start": "0", "clip_end": "1000"},
                             payload={"clip_sha256": digest})
                self.assertEqual(view["status_code"], "saved", view)
                self.assertFalse(view["region_authorized"])

            # OpenAI-Codex_InventoryJourneyY: The registered digest stays in storage.
            def reference(path):
                return video("check-reference", edits={"transfer_path": str(path)},
                             payload={"path": str(path)})

            def record(name):
                knowledge("new")
                result = confirm_knowledge(knowledge("save", edits={"name": name}))
                return next(row["id"] for row in result["rows"] if row["title"] == name)

            try:
                workspace.handle("workspace_root_open", {"value": str(root), "confirmed": False})
                knowledge("new-game")
                game_a = confirm_knowledge(knowledge("save", edits={"game-name": "Game A"}))["game_id"]
                game = game_a
                add(source_a, digest_a)
                video("select-clip", "0")
                review = video("review-area", edits=_AREA)["confirmation"]
                self.assertTrue(video("confirm-review", review["token"], edits=_AREA)["region_authorized"])

                knowledge("new-game")
                game_b = confirm_knowledge(knowledge("save", edits={"game-name": "Game B"}))["game_id"]
                self.assertNotEqual(game_a, game_b)
                game = game_b
                with self.assertRaisesRegex(ValueError, "^workspace_studio$"):
                    video("refresh", target=game_a)
                obj = record("B object")
                knowledge("section", "2")
                card = record("B card")
                knowledge("section", "1")
                knowledge("new-profile")
                confirm_knowledge(knowledge("save", edits={"profile-name": "B profile"}))
                knowledge("new")
                strokes = [{"duration_ms": 100, "controls": [
                    {"source": "keyboard", "code": "A", "slot": None}]}]
                result = confirm_knowledge(knowledge("save", edits={
                    "binding-action": "Move", "strokes": json.dumps(strokes)}))
                binding = next(row["id"] for row in result["rows"] if row["title"] == "Move")
                link = {"binding_id": binding, "object_id": obj, "card_id": card}

                add(source_b, digest_b)
                video("select-storage", "0")
                before = video("refresh")
                self.assertFalse(before["region_authorized"])
                self.assertEqual(before["reference_pending"], 1)
                self.assertEqual(before["reference_suggestion"], source_a.name)
                checked = reference(source_a)
                self.assertEqual(checked["status_code"], "ready")
                self.assertEqual(before["reference_pending"] - checked["reference_pending"], 1)
                self.assertEqual(checked["reference_suggestion"], "")
                self.assertEqual(checked["storage_items"][0]["references"], "1")
                for key in ("confirmation", "job", "preview_job", "size_job"):
                    self.assertNotIn(key, checked)
                self.assertFalse(checked["region_authorized"])
                self.assertFalse(checked["can_delete_original"])

                # Explicitly adding A to B creates a shared reference, not a second file.
                add(source_a, digest_a)
                video("select-storage", "1")
                before = video("refresh")
                self.assertEqual(before["reference_pending"], 1)
                shared = reference(source_a)
                self.assertEqual(shared["status_code"], "ready")
                self.assertEqual(before["reference_pending"] - shared["reference_pending"], 1)
                self.assertEqual(shared["storage_items"][1]["references"], "2")
                self.assertFalse(shared["can_delete_original"])
                self.assertTrue(source_a.is_file())

                video("select-storage", "0")
                video("select-clip", "0")
                review = video("review-area", edits=_AREA)["confirmation"]
                self.assertTrue(video("confirm-review", review["token"], edits=_AREA)["region_authorized"])
                job = video("analyze", edits=_AREA)["job"]
                frames = [{"at_ms": at, "luma": [30] * 64, "change_milli": 10,
                           "dx": None, "dy": None} for at in (100, 200)]
                ingested = video("ingest", payload={**job, "complete": True,
                                 "processed_frames": 2, "frames": frames})
                self.assertEqual(ingested["ingested"], 2)
                for at in ("100", "200"):
                    view = video("save-annotation", edits={
                        "annotation_time": at, "annotation_value": json.dumps(link)})
                    self.assertEqual(view["review_stage"], 0)
                video("select-storage", "0")
                before = video("refresh")
                self.assertEqual(before["reference_pending"], 1)
                checked = reference(source_a)
                self.assertEqual(checked["status_code"], "ready")
                self.assertEqual(before["reference_pending"] - checked["reference_pending"], 1)
                self.assertEqual(checked["reference_pending"], 0)
                exported = video("export", edits={"transfer_path": str(archive)})
                self.assertEqual(exported["status_code"], "saved", exported)
                data = archive.read_bytes()
                outer = json.loads(data)
                body = outer["body"]
                self.assertEqual((body["format"], body["game_id"]), ("shadowplayer-video-v1", game_b))
                canonical = json.dumps(body, sort_keys=True, separators=(",", ":"),
                                       ensure_ascii=True, allow_nan=False).encode("utf-8")
                self.assertEqual(outer["sha256"], sha256(canonical).hexdigest())
                self.assertTrue(all(not clip["path"] and clip["area"] is None
                                    for clip in body["state"]["clips"]))
                checked = video("refresh")
                self.assertEqual(checked["reference_pending"], 0)
                self.assertTrue(checked["can_delete_original"], checked)
                first = video("review-delete", "0")["confirmation"]
                self.assertEqual(first["details"]["stage"], 1)
                video("cancel-review", first["token"])
                self.assertEqual(source_b.read_bytes(), _SYNTHETIC + b"B")
                first = video("review-delete", "0")["confirmation"]
                second = video("confirm-review", first["token"])["confirmation"]
                self.assertEqual(second["details"]["stage"], 2)
                self.assertNotEqual(first["token"], second["token"])
                video("cancel-review", second["token"])
                self.assertEqual(source_b.read_bytes(), _SYNTHETIC + b"B")
                first = video("review-delete", "0")["confirmation"]
                second = video("confirm-review", first["token"])["confirmation"]
                self.assertTrue(source_b.is_file())
                done = video("confirm-review", second["token"])
                self.assertEqual(done["status_code"], "saved", done)
                self.assertFalse(source_b.exists())
                self.assertEqual(source_a.read_bytes(), _SYNTHETIC + b"A")
                self.assertEqual(archive.read_bytes(), data)

                # Read the independent export through the public reload review.
                review = video("reload", edits={"transfer_path": str(archive)})["confirmation"]
                self.assertEqual(review["trusted_sha256"], sha256(data).hexdigest())
                reloaded = video("confirm-review", review["token"],
                                 edits={"transfer_path": str(archive)},
                                 payload={"trusted_sha256": review["trusted_sha256"]})
                self.assertNotIn("confirmation", reloaded)
                self.assertEqual(reloaded["status_code"], "saved", reloaded)
                self.assertFalse(reloaded["region_authorized"])
                self.assertEqual(archive.read_bytes(), data)

                self.assertEqual(studio("select", game_a)["game_id"], game_a)
                game = game_a
                video("select-storage", "0")
                view = video("refresh")
                self.assertFalse(view["region_authorized"])
                denied = video("review-area", edits=_AREA)
                self.assertNotIn("confirmation", denied)
                self.assertFalse(denied["region_authorized"])
            finally:
                workspace.close()

    def test_reference_replacement_and_revocation_do_not_bind(self):
        with tempfile.TemporaryDirectory(prefix="shadowplayer-reference-stale-",
                                         dir=os.environ["RUNNER_TEMP"]) as temporary:
            root = Path(temporary).resolve(strict=True)
            a, b = root / "a.mp4", root / "b.mp4"
            a.write_bytes(_SYNTHETIC + b"A")
            b.write_bytes(_SYNTHETIC + b"B")
            digest_a = sha256(a.read_bytes()).hexdigest()
            digest_b = sha256(b.read_bytes()).hexdigest()
            workspace = NativeWorkspace()

            def studio(action, value=""):
                return workspace.handle("workspace_studio", {
                    "action": action, "value": value, "confirmed": False})

            def new_game(name):
                def request(action, edits=None, value=""):
                    return workspace.handle("workspace_knowledge", {
                        "action": action, "value": value, "edits": edits or {},
                        "query": "", "filter": 0, "language": "en-US"})
                request("new-game")
                review = request("save", {"game-name": name})
                self.assertTrue(review["reviewing"] and review["can_confirm"])
                return request("confirm", value=review["review_id"])["game_id"]

            def video(game, action, value="", edits=None, payload=None):
                return workspace.handle("workspace_video", {
                    "action": action, "value": value, "edits": edits or {},
                    "payload": payload or {}, "language": "en-US", "game_id": game})

            def add(game, path, digest):
                view = video(game, "add-clip", edits={"video_path": str(path),
                             "clip_start": "0", "clip_end": "1000"},
                             payload={"clip_sha256": digest})
                self.assertEqual(view["status_code"], "saved", view)

            # OpenAI-Codex_InventoryJourneyY: The request cannot supply a digest.
            def check(game, path):
                return video(game, "check-reference", edits={"transfer_path": str(path)},
                             payload={"path": str(path)})

            def rebind_b(game):
                self.assertEqual(studio("revoke")["status"], "revoked")
                self.assertEqual(studio("select", game)["game_id"], game)
                video(game, "select-storage", "0")
                relinked = video(game, "relink", payload={"path": str(b), "clip_sha256": digest_b})
                self.assertEqual(relinked["status_code"], "saved", relinked)

            try:
                workspace.handle("workspace_root_open", {"value": str(root), "confirmed": False})
                game_a = new_game("Source A")
                add(game_a, a, digest_a)
                game_b = new_game("Source B")
                add(game_b, b, digest_b)
                video(game_b, "select-storage", "0")
                # An unregistered copy must not be inspected, even with identical bytes.
                from unittest.mock import patch
                unregistered = root / "unregistered.mp4"
                unregistered.write_bytes(_SYNTHETIC + b"A")
                for path, payload in (
                        (unregistered, {"path": str(unregistered)}),
                        (a, {"path": str(a), "clip_sha256": digest_a})):
                    with patch("shadowplayer_worker.app.native_video_storage.inspect_source") as inspect:
                        denied = video(game_b, "check-reference", edits={"transfer_path": str(path)},
                                       payload=payload)
                        inspect.assert_not_called()
                    self.assertNotEqual(denied["status_code"], "ready")
                    self.assertNotIn("confirmation", denied)
                    self.assertFalse(denied["region_authorized"])
                    rebind_b(game_b)
                # A second explicit binding makes the original shared across games.
                add(game_b, a, digest_a)
                video(game_b, "select-storage", "0")
                before = video(game_b, "refresh")
                checked = check(game_b, a)
                self.assertEqual(checked["status_code"], "ready")
                self.assertEqual(before["reference_pending"] - checked["reference_pending"], 1)
                video(game_b, "select-storage", "1")
                # OpenAI-Codex_InventoryJourneyZ: Selection clears inventory evidence.
                unverified = video(game_b, "refresh")
                self.assertEqual(unverified["reference_pending"], 1)
                self.assertFalse(unverified["can_delete_original"])
                first_shared = check(game_b, a)
                self.assertEqual(first_shared["status_code"], "ready")
                self.assertEqual(first_shared["reference_pending"], 0)
                self.assertEqual(first_shared["storage_items"][1]["references"], "2")
                self.assertFalse(first_shared["can_delete_original"])
                video(game_b, "select-storage", "0")
                switched = video(game_b, "refresh")
                self.assertEqual(switched["reference_pending"], 1)
                self.assertFalse(switched["region_authorized"])
                self.assertFalse(switched["can_delete_original"])
                video(game_b, "select-storage", "1")
                unverified = video(game_b, "refresh")
                self.assertEqual(unverified["reference_pending"], 1)
                self.assertFalse(unverified["can_delete_original"])
                shared = check(game_b, a)
                self.assertEqual(shared["status_code"], "ready")
                self.assertEqual(shared["reference_pending"], 0)
                self.assertEqual(shared["storage_items"][1]["references"], "2")
                self.assertFalse(shared["can_delete_original"])
                denied_shared = video(game_b, "review-delete", "1")
                self.assertNotIn("confirmation", denied_shared)
                self.assertEqual(a.read_bytes(), _SYNTHETIC + b"A")
                self.assertEqual(studio("revoke")["status"], "revoked")
                self.assertEqual(studio("select", game_b)["game_id"], game_b)
                video(game_b, "select-storage", "0")
                unbound = video(game_b, "refresh")
                self.assertFalse(unbound["region_authorized"])
                self.assertFalse(unbound["can_delete_original"])
                self.assertNotEqual(unbound["reference_pending"], 0)
                denied = check(game_b, a)
                self.assertNotEqual(denied["reference_pending"], 0)
                self.assertNotIn("confirmation", denied)

                studio("select", game_b)
                video(game_b, "select-storage", "0")
                relinked = video(game_b, "relink", payload={"path": str(b), "clip_sha256": digest_b})
                self.assertEqual(relinked["status_code"], "saved", relinked)
                self.assertEqual(check(game_b, a)["reference_pending"], 0)
                replacement = root / "replacement.mp4"
                replacement.write_bytes(_SYNTHETIC + b"replacement")
                os.replace(replacement, a)
                denied = check(game_b, a)
                self.assertNotEqual(denied["reference_pending"], 0)
                self.assertNotIn("confirmation", denied)
                self.assertFalse(denied["region_authorized"])
                self.assertFalse(denied["can_delete_original"])
                self.assertEqual(a.read_bytes(), _SYNTHETIC + b"replacement")
                self.assertEqual(b.read_bytes(), _SYNTHETIC + b"B")
            finally:
                workspace.close()


    # OpenAI-Codex_InventoryJourneyY: One physical original remains shared after rebinding.
    def test_one_original_shared_across_games_never_allows_removal(self):
        with tempfile.TemporaryDirectory(prefix="shadowplayer-reference-shared-",
                                         dir=os.environ["RUNNER_TEMP"]) as temporary:
            root = Path(temporary).resolve(strict=True)
            source = root / "shared.mp4"
            source.write_bytes(_SYNTHETIC)
            digest = sha256(source.read_bytes()).hexdigest()
            workspace = NativeWorkspace()

            def studio(action, value=""):
                return workspace.handle("workspace_studio", {
                    "action": action, "value": value, "confirmed": False})

            def game(name):
                def request(action, value="", edits=None):
                    return workspace.handle("workspace_knowledge", {
                        "action": action, "value": value, "edits": edits or {},
                        "query": "", "filter": 0, "language": "en-US"})
                request("new-game")
                review = request("save", edits={"game-name": name})
                self.assertTrue(review["reviewing"] and review["can_confirm"])
                return request("confirm", review["review_id"])["game_id"]

            def video(game_id, action, value="", edits=None, payload=None):
                return workspace.handle("workspace_video", {
                    "action": action, "value": value, "edits": edits or {},
                    "payload": payload or {}, "language": "en-US", "game_id": game_id})

            def check(game_id):
                return video(game_id, "check-reference", edits={"transfer_path": str(source)},
                             payload={"path": str(source)})

            def add(game_id):
                result = video(game_id, "add-clip", edits={
                    "video_path": str(source), "clip_start": "0", "clip_end": "1000"},
                    payload={"clip_sha256": digest})
                self.assertEqual(result["status_code"], "saved", result)

            def assert_shared(game_id):
                video(game_id, "select-storage", "0")
                before = video(game_id, "refresh")
                self.assertEqual(before["reference_pending"], 1)
                checked = check(game_id)
                self.assertEqual(checked["status_code"], "ready")
                self.assertEqual(checked["reference_pending"], 0)
                self.assertEqual(checked["storage_items"][0]["references"], "2")
                self.assertFalse(checked["can_delete_original"])
                self.assertFalse(checked["region_authorized"])
                denied = video(game_id, "review-delete", "0")
                self.assertNotIn("confirmation", denied)
                self.assertEqual(source.read_bytes(), _SYNTHETIC)

            try:
                workspace.handle("workspace_root_open", {"value": str(root), "confirmed": False})
                game_a = game("Shared A")
                add(game_a)
                game_b = game("Shared B")
                self.assertNotEqual(game_a, game_b)
                add(game_b)
                assert_shared(game_b)
                self.assertEqual(studio("revoke")["status"], "revoked")
                self.assertEqual(studio("select", game_a)["game_id"], game_a)
                video(game_a, "select-storage", "0")
                rebound = video(game_a, "relink", payload={"path": str(source), "clip_sha256": digest})
                self.assertEqual(rebound["status_code"], "saved", rebound)
                assert_shared(game_a)
            finally:
                workspace.close()


# OpenAI-Codex_EvidenceTripletAP: Exercise explicit input times through the public video service.
# OpenAI-Codex_TripletClockAQ: Keep frame, proposed input and reviewed input distinct.
@unittest.skipUnless(_HOSTED, "Video evidence integration requires a GitHub-hosted runner")
class EvidenceTripletJourneyTests(unittest.TestCase):
    def test_reviewed_triplets_survive_independent_portable_reload(self):
        from shadowplayer_worker.workspace.studio_repository import StudioRepository

        with tempfile.TemporaryDirectory(prefix="shadowplayer-triplet-",
                                         dir=os.environ["RUNNER_TEMP"]) as temporary:
            root = Path(temporary).resolve(strict=True)
            cold_root = root / "independent"
            cold_root.mkdir()
            source = root / "synthetic.mp4"
            with source.open("xb") as stream:
                stream.write(_SYNTHETIC)
            archive = root / "triplet.spvideo"
            workspace = NativeWorkspace()
            cold = NativeWorkspace()
            game = None
            try:
                def knowledge(action, value="", edits=None):
                    return workspace.handle("workspace_knowledge", {
                        "action": action, "value": value, "edits": edits or {},
                        "query": "", "filter": 0, "language": "en-US"})

                def confirm_knowledge(view):
                    self.assertTrue(view["reviewing"] and view["can_confirm"], view)
                    result = knowledge("confirm", view["review_id"])
                    self.assertFalse(result["reviewing"], result)
                    return result

                def record(name):
                    knowledge("new")
                    result = confirm_knowledge(knowledge("save", edits={"name": name}))
                    return next(row["id"] for row in result["rows"] if row["title"] == name)

                def video(session, action, value="", edits=None, payload=None):
                    return session.handle("workspace_video", {
                        "action": action, "value": value, "edits": edits or {},
                        "payload": payload or {}, "language": "en-US", "game_id": game})

                def ingest(times):
                    job = video(workspace, "analyze", edits=_AREA)["job"]
                    frames = [{"at_ms": at, "luma": [30] * 64, "change_milli": 10,
                               "dx": None, "dy": None} for at in times]
                    result = video(workspace, "ingest", payload={
                        **job, "complete": True, "processed_frames": len(frames), "frames": frames})
                    self.assertEqual(result["ingested"], len(times), result)

                workspace.handle("workspace_root_open", {"value": str(root), "confirmed": False})
                knowledge("new-game")
                game = confirm_knowledge(knowledge("save", edits={"game-name": "Triplet fixture"}))["game_id"]
                object_id = record("Triplet object")
                knowledge("section", "2")
                card_id = record("Triplet card")
                knowledge("section", "1")
                knowledge("new-profile")
                confirm_knowledge(knowledge("save", edits={"profile-name": "Triplet profile"}))
                knowledge("new")
                strokes = [{"duration_ms": 100, "controls": [
                    {"source": "keyboard", "code": "A", "slot": None}]}]
                bindings = confirm_knowledge(knowledge("save", edits={
                    "binding-action": "Move", "strokes": json.dumps(strokes)}))
                binding_id = next(row["id"] for row in bindings["rows"] if row["title"] == "Move")
                link = {"binding_id": binding_id, "object_id": object_id, "card_id": card_id}
                added = video(workspace, "add-clip", edits={
                    "video_path": str(source), "clip_start": "0", "clip_end": "1000"},
                    payload={"clip_sha256": sha256(_SYNTHETIC).hexdigest()})
                self.assertFalse(added["region_authorized"])
                review = video(workspace, "review-area", edits=_AREA)["confirmation"]
                authorized = video(workspace, "confirm-review", review["token"], edits=_AREA)
                self.assertTrue(authorized["region_authorized"], authorized)
                ingest((100, 200))
                for frame, input_time in ((100, 112), (200, 216)):
                    saved = video(workspace, "save-annotation", edits={
                        "annotation_time": str(frame), "annotation_input_time": str(input_time),
                        "annotation_value": json.dumps(link)})
                    self.assertEqual(saved["status_code"], "saved", saved)

                # These predictions are proposals. They are not reviewed training truth.
                ingest((500, 600, 700))
                repository = workspace._studio._repository
                _, original_state = repository.read(game, "video")
                book, features, _ = native_video._model(original_state)
                by_time = {f.frame.at_ms: f.evidence_id for f in features}
                self.assertEqual(set(by_time), {100, 200, 500, 600, 700})
                proposals = {p["evidence_id"]: p["id"] for p in original_state["book"]["proposals"]}
                self.assertEqual(set(proposals), set(by_time.values()))
                self.assertEqual({t.evidence_id for t in book.confirmed_truths()},
                                 {by_time[100], by_time[200]})
                self.assertEqual(book.review_status(proposals[by_time[700]]), "pending")

                def select(frame):
                    rows = video(workspace, "refresh")["observations"]
                    pid = proposals[by_time[frame]]
                    index = next(i for i, row in enumerate(rows) if row["title"] == pid)
                    view = video(workspace, "select-observation", str(index), payload={"proposal_id": pid})
                    selected = view["selected_evidence"]
                    self.assertEqual(selected["proposal_id"], pid)
                    return str(index), {"proposal_id": pid, "receipt": selected["receipt"]}, selected

                index, receipt, selected = select(500)
                self.assertTrue(selected["can_correct"])
                corrected = video(workspace, "correct-observation", index, edits={
                    "annotation_time": "500", "annotation_input_time": "512",
                    "annotation_value": json.dumps(link)}, payload=receipt)
                self.assertEqual(corrected["status_code"], "saved", corrected)
                index, receipt, _ = select(600)
                rejected = video(workspace, "reject-observation", index, payload=receipt)
                self.assertEqual(rejected["status_code"], "saved", rejected)

                revision, state = repository.read(game, "video")
                book, features, original_model = native_video._model(state)
                expected = {by_time[100]: 112, by_time[200]: 216, by_time[500]: 512}
                # Review time follows the chosen input, including the rejection's original link.
                review_times = {100: 112, 200: 216, 500: 512, 600: 600, 700: None}
                expected_features = {f.evidence_id: f for f in features}

                def check_truth(candidate, candidate_features):
                    self.assertEqual({f.evidence_id: f for f in candidate_features}, expected_features)
                    truths = candidate.confirmed_truths()
                    actual = {t.evidence_id: (t.link.binding_id, t.link.object_id,
                                              t.link.card_id, t.link.input_ms) for t in truths}
                    self.assertEqual(actual, {eid: (binding_id, object_id, card_id, at)
                                              for eid, at in expected.items()})
                    self.assertEqual([t.review_sequence for t in truths], [1, 2, 3])
                    self.assertEqual(candidate.review_status(proposals[by_time[600]]), "reject")
                    self.assertEqual(candidate.review_status(proposals[by_time[700]]), "pending")
                    for frame in (100, 200, 500, 600, 700):
                        proposal = candidate.get_proposal(proposals[by_time[frame]])
                        self.assertEqual(proposal.evidence_id, by_time[frame])
                        self.assertEqual(proposal.model_id, "manual" if frame < 500 else "local_model")
                        self.assertEqual((proposal.link.binding_id, proposal.link.object_id,
                                          proposal.link.card_id, proposal.link.input_ms),
                                         (binding_id, object_id, card_id, {100: 112, 200: 216}.get(frame, frame)))
                        history = candidate.review_history(proposals[by_time[frame]])
                        if history:
                            self.assertEqual(history[0].reviewer_id, "local_user")
                            self.assertEqual(history[0].reviewed_at_ms, review_times[frame])
                        self.assertEqual([r.decision for r in history],
                                         {100: ["confirm"], 200: ["confirm"], 500: ["correct"],
                                          600: ["reject"], 700: []}[frame])
                        if frame == 500:
                            self.assertEqual(expected_features[by_time[frame]].frame.at_ms, 500)
                            self.assertEqual(proposal.link.input_ms, 500)
                            self.assertEqual(history[0].reviewed_at_ms, 512)
                            self.assertEqual(history[0].replacement.input_ms, 512)
                            self.assertEqual(history[0].replacement.binding_id, binding_id)
                            self.assertEqual(history[0].replacement.object_id, object_id)
                            self.assertEqual(history[0].replacement.card_id, card_id)

                check_truth(book, features)
                predictions = {}
                for frame, eid in by_time.items():
                    predictions[frame] = video(workspace, "predict", payload={"evidence_id": eid})["prediction"]
                    self.assertEqual(predictions[frame]["status"], "predicted")
                    self.assertGreaterEqual(predictions[frame]["support"], 2)
                    self.assertEqual(predictions[frame]["label"], [binding_id, object_id, card_id])
                exported = video(workspace, "export", edits={"transfer_path": str(archive)})
                self.assertEqual(exported["status_code"], "saved", exported)
                portable = archive.read_bytes()
                envelope = json.loads(portable)
                body = envelope["body"]
                canonical = json.dumps(body, ensure_ascii=True, allow_nan=False,
                                       separators=(",", ":"), sort_keys=True).encode("ascii")
                self.assertEqual(envelope["sha256"], sha256(canonical).hexdigest())
                self.assertEqual(body["game_id"], game)
                self.assertTrue(all(c["path"] == "" and c["area"] is None for c in body["state"]["clips"]))
                portable_book, portable_features, portable_model = native_video._model(body["state"])
                check_truth(portable_book, portable_features)
                self.assertEqual(portable_model.to_bytes(), original_model.to_bytes())
                self.assertEqual(body["model_sha256"], sha256(portable_model.to_bytes()).hexdigest())
                self.assertEqual(repository.read(game, "video"), (revision, state))

                # Seed only manual knowledge in a separate root. Import must supply all video evidence.
                _, knowledge_state = repository.read(game, "knowledge")
                seed = json.loads(json.dumps(knowledge_state))
                seed["steps"] = [{"number": 1, "action": "restore", "section": 0, "subject": ""}]
                cold_repository = StudioRepository(cold_root, registered_roots=(cold_root,))
                self.assertEqual(cold_repository.create_game_from_knowledge("Triplet fixture", game, seed), game)
                self.assertEqual(cold_repository.read(game, "video"), (0, None))
                cold_archive = cold_root / "portable.spvideo"
                with cold_archive.open("xb") as stream:
                    stream.write(portable)
                cold.handle("workspace_root_open", {"value": str(cold_root), "confirmed": False})
                cold.handle("workspace_studio", {"action": "select", "value": game, "confirmed": False})
                review = video(cold, "reload", edits={"transfer_path": str(cold_archive)})["confirmation"]
                self.assertEqual(review["trusted_sha256"], sha256(portable).hexdigest())
                self.assertEqual(cold_repository.read(game, "video"), (0, None))
                loaded = video(cold, "confirm-review", review["token"], edits={"transfer_path": str(cold_archive)},
                               payload={"trusted_sha256": review["trusted_sha256"]})
                self.assertEqual(loaded["status_code"], "saved", loaded)
                self.assertFalse(loaded["region_authorized"])
                self.assertFalse(loaded["can_delete_original"])
                _, loaded_state = cold._studio._repository.read(game, "video")
                loaded_book, loaded_features, loaded_model = native_video._model(loaded_state)
                check_truth(loaded_book, loaded_features)
                self.assertEqual(loaded_model.to_bytes(), portable_model.to_bytes())
                self.assertEqual({f.frame.at_ms: f.evidence_id for f in loaded_features}, by_time)
                self.assertEqual(loaded_state["book"], body["state"]["book"])
                video(cold, "select-clip", "0")
                for frame, eid in by_time.items():
                    self.assertEqual(video(cold, "predict", payload={"evidence_id": eid})["prediction"],
                                     predictions[frame])
                self.assertEqual(source.read_bytes(), _SYNTHETIC)
                self.assertEqual(archive.read_bytes(), portable)
                self.assertEqual(cold_archive.read_bytes(), portable)
            finally:
                cold.close()
                workspace.close()

if __name__ == "__main__":
    unittest.main()
