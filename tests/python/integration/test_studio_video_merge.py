"""Hosted synthetic service acceptance for merging independent video exports.

OpenAI-Codex_DualMergeAM
"""

from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app.native_video import NativeVideo
from shadowplayer_worker.learning.video_learning import FeatureEvidence, Frame, VideoModel
from shadowplayer_worker.workspace.game_bindings import Binding, BindingLibrary, Control, GameBindings, Stroke
from shadowplayer_worker.workspace.game_knowledge import GameKnowledge
from shadowplayer_worker.workspace.studio_repository import StudioRepository
from shadowplayer_worker.workspace.video_evidence import EvidenceBook


_HOSTED = (
    os.environ.get("GITHUB_ACTIONS") == "true"
    and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
    and os.environ.get("RUNNER_OS") in ("Windows", "Linux")
    and bool(os.environ.get("RUNNER_TEMP"))
)
_AREA = {"region_left": "0", "region_top": "0", "region_right": "100", "region_bottom": "100"}
_BINDING, _OBJECT, _CARD = "3" * 32, "4" * 32, "5" * 32
_LINK = {"binding_id": _BINDING, "object_id": _OBJECT, "card_id": _CARD}


def _repository(root, game):
    root.mkdir()
    repo = StudioRepository(root, registered_roots=(root,))
    manual, catalogue = GameKnowledge(game), GameKnowledge(game)
    bindings = GameBindings(game)
    initial = {
        "schema": "shadowplayer-knowledge-domain/1", "game_id": game,
        "manual": manual.to_dict(), "catalogue": catalogue.to_dict(),
        "bindings": json.loads(BindingLibrary((bindings,)).to_json()),
        "steps": [{"number": 1, "action": "create-game", "section": 0, "subject": game}],
    }
    if repo.create_game_with_knowledge("Synthetic game", game, initial) != game:
        raise AssertionError("merge_game")
    manual.create_record(_OBJECT, {"name": "Object"}, confirmed=True)
    catalogue.create_record(_CARD, {"name": "Card"}, confirmed=True)
    bindings, profile = bindings.create_profile("Main")
    binding = Binding(_BINDING, "Move", (Stroke((Control("keyboard", "A"),), 100),))
    bindings = bindings.edit_profile(profile, bindings=(binding,))
    populated = {
        **initial, "manual": manual.to_dict(), "catalogue": catalogue.to_dict(),
        "bindings": json.loads(BindingLibrary((bindings,)).to_json()),
        "steps": [*initial["steps"], {"number": 2, "action": "save", "section": 0, "subject": _OBJECT}],
    }
    if repo.write(game, "knowledge", 1, populated, "knowledge:save", expected_value=initial) != 2:
        raise AssertionError("merge_knowledge")
    return repo


def _call(video, repo, game, action, value="", edits=None, payload=None):
    return video.handle("workspace_video", {
        "action": action, "value": value, "edits": edits or {}, "payload": payload or {},
        "language": "en-US", "game_id": game,
    }, repository=repo)


def _book(state):
    return EvidenceBook.from_json(json.dumps(state["book"]))


def _model(state):
    features = tuple(FeatureEvidence(
        f["evidence_id"], f["clip_id"], f["clip_sha256"], f["scope_id"],
        tuple(tuple(r) for r in f["masks"]), Frame.from_dict(f["frame"]),
    ) for f in state["features"])
    return VideoModel(_book(state), features), features


@unittest.skipUnless(_HOSTED, "Hosted Windows/Linux synthetic acceptance only")
class StudioVideoMergeTests(unittest.TestCase):
    def _source(self, root, game, marker):
        repo = _repository(root, game)
        source = root / "source.mp4"
        source_bytes = b"\x00\x00\x00\x18ftypisom" + marker
        source.write_bytes(source_bytes)
        digest = sha256(source_bytes).hexdigest()
        video = NativeVideo()
        try:
            call = lambda action, value="", edits=None, payload=None: _call(
                video, repo, game, action, value, edits, payload)
            added = call("add-clip", edits={"video_path": str(source), "clip_start": "0", "clip_end": "1000"},
                         payload={"clip_sha256": digest})
            self.assertEqual(added["status_code"], "saved")
            self.assertFalse(added["region_authorized"])
            review = call("review-area", edits=_AREA)["confirmation"]
            authorized = call("confirm-review", review["token"], edits=_AREA)
            self.assertTrue(authorized["region_authorized"])
            job = call("analyze", edits=_AREA)["job"]
            frames = [{"at_ms": at, "luma": [30] * 64, "change_milli": 10, "dx": None, "dy": None}
                      for at in (100, 200)]
            ingested = call("ingest", payload={**job, "complete": True, "processed_frames": 2, "frames": frames})
            self.assertEqual(ingested["ingested"], 2)
            for at in ("100", "200"):
                self.assertEqual(call("save-annotation", edits={
                    "annotation_time": at, "annotation_value": json.dumps(_LINK),
                })["status_code"], "saved")
            # The next authorized batch produces suggestions, which remain unconfirmed.
            job = call("analyze", edits=_AREA)["job"]
            suggested = [{"at_ms": at, "luma": [30] * 64, "change_milli": 10, "dx": None, "dy": None}
                         for at in (300, 400)]
            self.assertEqual(call("ingest", payload={
                **job, "complete": True, "processed_frames": 2, "frames": suggested,
            })["ingested"], 2)
            rows = call("refresh")["observations"]
            pending_id = next(r["title"] for r in rows if r["detail"].startswith("400 ms · "))
            self.assertEqual(_book(repo.read(game, "video")[1]).review_status(pending_id), "pending")
            index, row = next((i, r) for i, r in enumerate(rows) if r["detail"].startswith("300 ms · "))
            selection = call("select-observation", str(index), payload={"proposal_id": row["title"]})
            selected = selection["selected_evidence"]
            self.assertIsNotNone(selected)
            rejected = call("reject-observation", str(index), payload={
                "proposal_id": selected["proposal_id"], "receipt": selected["receipt"],
            })
            self.assertEqual(rejected["status_code"], "saved")
            revision, state = repo.read(game, "video")
            book = _book(state)
            truths = book.confirmed_truths()
            self.assertEqual(len(truths), 2)
            self.assertEqual(book.review_status(row["title"]), "reject")
            self.assertNotIn(row["title"], {truth.proposal_id for truth in truths})
            export = root / "result.spvideo"
            self.assertEqual(call("export", edits={"transfer_path": str(export)})["status_code"], "saved")
            data = repo.read_import(str(export))
            self.assertNotIn(str(source).encode("utf-8"), data)
            self.assertEqual(repo.read(game, "video"), (revision, state))
            self.assertEqual(source.read_bytes(), source_bytes)
            return repo, export, data, digest, state
        finally:
            self.assertEqual(video.close(), [])

    def _adopt(self, video, repo, game, action, path):
        edits = {"transfer_path": str(path)}
        first = _call(video, repo, game, action, edits=edits)
        ticket = first["confirmation"]
        self.assertIs(ticket["requires_trust_reviews"], True)
        self.assertEqual(ticket["trusted_sha256"], sha256(repo.read_import(str(path))).hexdigest())
        return _call(video, repo, game, "confirm-review", ticket["token"], edits,
                     {"trusted_sha256": ticket["trusted_sha256"]})

    def test_merge_independent_exports_without_duplicate_support_or_steps(self):
        temp = Path(os.environ["RUNNER_TEMP"])
        self.assertTrue(temp.is_absolute(), "merge_temp")
        with TemporaryDirectory(prefix="shadowplayer-merge-", dir=temp) as directory:
            root = Path(directory)
            game = uuid4().hex
            left = self._source(root / "left", game, b"synthetic left")
            right = self._source(root / "right", game, b"synthetic right")
            self.assertNotEqual(left[3], right[3])
            self.assertNotEqual(left[4]["clips"][0]["id"], right[4]["clips"][0]["id"])
            self.assertNotEqual(left[2], right[2])
            combined = _repository(root / "combined", game)
            a, b = root / "combined" / "a.spvideo", root / "combined" / "b.spvideo"
            combined.write_export(str(a), left[2])
            combined.write_export(str(b), right[2])
            marker = root / "combined" / "unrelated.txt"
            marker.write_bytes(b"unrelated synthetic data")
            knowledge = combined.read(game, "knowledge")
            knowledge_history = combined.history(game, "knowledge")
            video = NativeVideo()
            try:
                self.assertEqual(self._adopt(video, combined, game, "reload", a)["status_code"], "saved")
                before = combined.read(game, "video")
                history = combined.history(game, "video")
                edits = {"transfer_path": str(b)}
                preview = _call(video, combined, game, "merge", edits=edits)["confirmation"]
                self.assertIs(preview["requires_trust_reviews"], True)
                self.assertEqual(preview["trusted_sha256"], sha256(right[2]).hexdigest())
                self.assertEqual(combined.read(game, "video"), before)
                self.assertEqual(combined.history(game, "video"), history)
                _call(video, combined, game, "cancel-review", preview["token"])
                self.assertEqual(combined.read(game, "video"), before)
                self.assertEqual(combined.history(game, "video"), history)
                stale = _call(video, combined, game, "confirm-review", preview["token"], edits,
                              {"trusted_sha256": preview["trusted_sha256"]})
                self.assertNotEqual(stale["status_code"], "saved")
                self.assertEqual(combined.read(game, "video"), before)
                self.assertEqual(self._adopt(video, combined, game, "merge", b)["status_code"], "saved")
                merged = combined.read(game, "video")
                merged_history = combined.history(game, "video")
                self.assertEqual(merged[0], before[0] + 1)
                self.assertEqual(len(merged_history), len(history) + 1)
                self.assertEqual(self._adopt(video, combined, game, "merge", b)["status_code"], "saved")
                self.assertEqual(combined.read(game, "video"), merged)
                self.assertEqual(combined.history(game, "video"), merged_history)

                # A corrupt archive must never issue a trust ticket or mutate the document.
                bad = root / "combined" / "bad.spvideo"
                envelope = json.loads(right[2])
                envelope["sha256"] = "0" * 64
                bad.write_bytes(json.dumps(envelope).encode("utf-8"))
                denied = _call(video, combined, game, "merge", edits={"transfer_path": str(bad)})
                self.assertNotIn("confirmation", denied)
                self.assertNotEqual(denied["status_code"], "saved")
                self.assertEqual(combined.read(game, "video"), merged)
                self.assertEqual(combined.history(game, "video"), merged_history)

                output = root / "combined" / "merged.spvideo"
                self.assertEqual(_call(video, combined, game, "export",
                                       edits={"transfer_path": str(output)})["status_code"], "saved")
                merged_bytes = combined.read_import(str(output))
                cold = _repository(root / "cold", game)
                cold_file = root / "cold" / "merged.spvideo"
                cold.write_export(str(cold_file), merged_bytes)
                reader = NativeVideo()
                try:
                    loaded = self._adopt(reader, cold, game, "reload", cold_file)
                    self.assertEqual(loaded["status_code"], "saved")
                    self.assertFalse(loaded["region_authorized"])
                    self.assertFalse(loaded["can_delete_original"])
                    _, state = cold.read(game, "video")
                    book = _book(state)
                    truths = book.confirmed_truths()
                    self.assertEqual(len(state["clips"]), 2)
                    self.assertEqual(len(state["features"]), 8)
                    self.assertEqual(len(truths), 4)
                    expected = {t.proposal_id for side in (left, right) for t in _book(side[4]).confirmed_truths()}
                    self.assertEqual({t.proposal_id for t in truths}, expected)
                    for truth in truths:
                        self.assertEqual(book.review_status(truth.proposal_id), "confirm")
                        self.assertEqual((truth.link.binding_id, truth.link.object_id, truth.link.card_id),
                                         (_BINDING, _OBJECT, _CARD))
                    rejected_ids = {r["proposal_id"] for r in state["book"]["reviews"] if r["decision"] == "reject"}
                    self.assertEqual(len(rejected_ids), 2)
                    self.assertTrue(rejected_ids.isdisjoint(expected))
                    pending_ids = {p["id"] for p in state["book"]["proposals"]
                                   if book.review_status(p["id"]) == "pending"}
                    self.assertEqual(len(pending_ids), 2)
                    self.assertTrue(pending_ids.isdisjoint(expected | rejected_ids))
                    model, features = _model(state)
                    for i, clip in enumerate(state["clips"]):
                        self.assertEqual(clip["path"], "")
                        self.assertIsNone(clip["area"])
                        selected = _call(reader, cold, game, "select-clip", str(i))
                        self.assertFalse(selected["region_authorized"])
                        feature = next(f for f in state["features"] if f["clip_id"] == clip["id"])
                        prediction = _call(reader, cold, game, "predict",
                                           payload={"evidence_id": feature["evidence_id"]})["prediction"]
                        self.assertEqual(prediction, {"status": "predicted",
                                                     "label": [_BINDING, _OBJECT, _CARD], "support": 4})
                        numeric = next(f for f in features if f.clip_id == clip["id"])
                        independent = model.predict(numeric.frame, book.get_scope(numeric.scope_id), numeric.masks)
                        self.assertEqual((independent.status, independent.label, independent.support),
                                         ("predicted", (_BINDING, _OBJECT, _CARD), 4))
                finally:
                    self.assertEqual(reader.close(), [])
                self.assertEqual(combined.read(game, "knowledge"), knowledge)
                self.assertEqual(combined.history(game, "knowledge"), knowledge_history)
                self.assertEqual(combined.read(game, "video"), merged)
                self.assertEqual(combined.history(game, "video"), merged_history)
                self.assertEqual(marker.read_bytes(), b"unrelated synthetic data")
                self.assertEqual(a.read_bytes(), left[2])
                self.assertEqual(b.read_bytes(), right[2])
                self.assertEqual(cold_file.read_bytes(), merged_bytes)
                self.assertEqual(output.read_bytes(), merged_bytes)
                for repo, export, data, _digest, state in (left, right):
                    self.assertEqual(repo.read(game, "video")[1], state)
                    self.assertEqual(repo.read_import(str(export)), data)
            finally:
                self.assertEqual(video.close(), [])
