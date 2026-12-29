"""Synthetic protocol checks for the cold video verifier.

OpenAI-Codex_ColdBundleAN
"""

from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from . import verify_cold_video as cold
else:
    import verify_cold_video as cold


class Failure(Exception):
    pass


def require(condition, code):
    if not condition:
        raise Failure(code)


class Protocol:
    """A fixed transcript for testing verifier decisions, not a packaged engine."""

    def __init__(self, *, digest="a" * 64, grant=False, prediction=None, export_status="saved"):
        self.digest = digest
        self.grant = grant
        self.prediction = prediction or {"status": "predicted", "label": [None, "object", None], "support": 2}
        self.export_status = export_status
        self.calls = []

    def workspace(self, action, value):
        self.calls.append(("workspace", {"action": action, "value": value}))
        return {"root_index": 0, "workspace_path": value}

    def call(self, op, params):
        self.calls.append((op, params))
        if op == "workspace_studio":
            return {"status": "ready", "game_id": params["value"]}
        action = params["action"]
        view = {"region_authorized": self.grant, "can_delete_original": False, "can_analyze": False}
        if action == "reload":
            return dict(view, confirmation={"requires_trust_reviews": True, "trusted_sha256": self.digest,
                                            "token": "b" * 32})
        if action == "confirm-review":
            return dict(view, status_code="saved")
        if action == "select-clip":
            return dict(view, clips=[{"path": ""}])
        if action == "predict":
            return dict(view, prediction=self.prediction)
        if action == "export":
            return dict(view, status_code=self.export_status, status=(
                "Portable export saved and read back. No verifiable source binding is available. "
                "Reload this file to review it. This export grants no deletion permission."))
        raise AssertionError("unexpected action")


class ColdVideoTests(unittest.TestCase):
    def phase(self, engine, *, export=True):
        expected = {"status": "predicted", "label": [None, "object", None], "support": 2}
        cold._phase(engine, Path("root"), "game", Path("root/input.spvideo"), "a" * 64,
                    ("first", "second"), expected, require, Path("root/output.spvideo") if export else None)

    def test_confirm_predict_export_sequence(self):
        engine = Protocol()
        self.phase(engine)
        actions = [params["action"] for op, params in engine.calls if op == "workspace_video"]
        self.assertEqual(actions, ["reload", "confirm-review", "select-clip", "predict", "predict", "export"])
        confirm = engine.calls[3][1]
        self.assertEqual(confirm["value"], "b" * 32)
        self.assertEqual(confirm["payload"], {"trusted_sha256": "a" * 64})

    def test_wrong_digest_never_confirms(self):
        engine = Protocol(digest="c" * 64)
        with self.assertRaisesRegex(Failure, "cold_video_review"):
            self.phase(engine)
        self.assertEqual(engine.calls[-1][1]["action"], "reload")

    def test_grant_and_changed_prediction_fail(self):
        for engine, code in ((Protocol(grant=True), "cold_video_grant"),
                             (Protocol(prediction={"status": "unfamiliar"}), "cold_video_prediction")):
            with self.subTest(code=code), self.assertRaisesRegex(Failure, code):
                self.phase(engine)
            self.assertNotIn("export", [p["action"] for op, p in engine.calls if op == "workspace_video"])

    def test_unverified_export_status_is_rejected(self):
        with self.assertRaisesRegex(Failure, "cold_video_export"):
            self.phase(Protocol(export_status="save_uncertain"))

    def test_second_session_does_not_export(self):
        engine = Protocol()
        self.phase(engine, export=False)
        self.assertEqual(engine.calls[-1][1]["action"], "predict")

    def test_unexpected_errors_are_redacted(self):
        journey = SimpleNamespace(qa=SimpleNamespace(Failure=Failure))
        with patch.object(cold, "_verify_cold_video", side_effect=ValueError("private detail")):
            with self.assertRaisesRegex(Failure, "^cold_video_failure$"):
                cold.verify_cold_video(bundle=None, home=None, environment=None, system=None,
                                      deadline=0, journey=journey, evidence=None, engine_hash=None)
