"""Headless provider-to-review regression. OpenAI-Codex_SourceCode02."""

import ast
import base64
from dataclasses import replace
import inspect
from io import BytesIO
import json
from os import getpid
from pathlib import Path
from random import Random
import sys
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import display_language
from shadowplayer_worker.app import scope_preview as scope
from shadowplayer_worker.perception.scope_reading import (
    ScopeMaskIntersectionError, prepare_masked_png, review_scope_reading_scene,
)
from shadowplayer_worker.providers.ai_assist import MultimodalClient, ProviderConfig
from shadowplayer_worker.providers.ai_request_preview import ReviewEpoch


SOURCE_SIZE = (128, 96)
SOURCE_RECT = (340, 220, 468, 316)
MASKS = ((96, 64, 128, 96),)
SOURCE_LABEL = "Primary display selection"
CAPTURED_TIME = "synthetic capture time"


def _event(name, kind, confidence, bounds, order):
    return {
        "name": name, "meaning": "Synthetic visible element",
        "kind": kind, "confidence": confidence, "bounds": bounds, "order": order,
    }


class AIReviewResultFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Execute the actual callbacks. Only replace their closure bindings for the headless fixture.
        main = ast.parse(inspect.getsource(scope.main)).body[0]
        callbacks = {node.name: node for node in main.body if isinstance(node, ast.FunctionDef)}
        nodes = []
        # Keep the deadline, provenance and invalidation checks in the real callbacks.
        for name in ("finish_ai_request", "expire_ai_review", "poll_ai", "render_ai_result",
                     "current_signal_evidence", "sync_ai_detail", "_request_visual_source_is_current",
                     # OpenAI-Codex_SourceCode05: execute the real signal cancellation.
                     "cancel_signal_analysis", "invalidate_analysis"):
            node = callbacks[name]
            node.body = [
                ast.copy_location(ast.Global(names=statement.names), statement)
                if isinstance(statement, ast.Nonlocal) else statement
                for statement in node.body
            ]
            nodes.append(node)
        tree = ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[]))
        cls.callback_code = compile(tree, scope.__file__, "exec")

    def setUp(self):
        width, height = SOURCE_SIZE
        pixels = Random(718).randbytes(width * height * 3)
        self.frame = Image.frombytes("RGB", SOURCE_SIZE, pixels)
        self.addCleanup(self.frame.close)
        with scope.apply_exclusion_masks(self.frame, MASKS) as masked:
            self.prepared = prepare_masked_png(masked, mask_applied=True, masks=MASKS, max_bytes=2048)
        self.assertTrue(self.prepared.resized)

    def _pending_reading(self, events, text=(), *, clock=None):
        config = ProviderConfig(
            "local", "http://127.0.0.1:11434/v1/chat/completions", "synthetic-vision",
            provider="custom", modality="vision",
        )
        reply = {"text": list(text), "events": list(events)}
        envelope = {"choices": [{"message": {"content": json.dumps(reply)}, "finish_reason": "stop"}]}
        transport = Mock(return_value=BytesIO(json.dumps(envelope).encode("utf-8")))
        client = MultimodalClient(config, transport)
        prepared = client.prepare_request(self.prepared.png_bytes, {}, purpose="scope_reading")

        session = scope.AnalysisSession()
        epoch = ReviewEpoch()
        ticket = epoch.begin()
        if clock is None:
            clock = Mock(return_value=500.0)
        mailbox = scope.AIRequestMailbox(7, clock=clock)
        mailbox.start_review_deadline()
        self.assertTrue(mailbox.claim_worker())
        gate = scope.OneShotSendGate()
        gate.arm(mailbox.request_token)

        screen_size, dpi_window = (1024, 768), 11
        geometry = SimpleNamespace(primary_size=screen_size)
        api = SimpleNamespace(
            foreground_pid=getpid, primary_size=lambda: screen_size,
            display_geometry=Mock(return_value=geometry),
            same_display_geometry=lambda expected, current: expected is current,
        )

        def source_current():
            return scope.authorized_visual_source_is_current(
                api, None, SOURCE_LABEL, geometry, screen_size, dpi_window,
            )

        def authorize():
            return mailbox.authorize_send(lambda: scope.authorize_ai_transport(
                gate, mailbox.request_token, api, None, SOURCE_LABEL,
                source_is_current=source_current,
            ))

        result = client.inspect(
            self.prepared.png_bytes, {}, confirmed=True, purpose="scope_reading",
            prepared_request=prepared, authorize_send=authorize,
        )
        transport.assert_called_once()
        self.assertTrue(mailbox.send_authorized)
        self.assertFalse(gate.authorize(mailbox.request_token))
        sent_body = transport.call_args.args[0].data
        self.assertEqual(sent_body, prepared.body)
        user_parts = json.loads(sent_body)["messages"][1]["content"]
        image_urls = [part["image_url"]["url"] for part in user_parts if part["type"] == "image_url"]
        self.assertEqual(image_urls, [
            "data:image/png;base64," + base64.b64encode(self.prepared.png_bytes).decode("ascii"),
        ])
        self.assertTrue(mailbox.publish((mailbox.request_token, result, None, None)))

        sent_size = self.prepared.width, self.prepared.height
        request_scope = (
            None, SOURCE_LABEL, self.frame, SOURCE_RECT, screen_size, geometry, dpi_window,
            SOURCE_SIZE, MASKS, config, "scope_reading", sent_size, CAPTURED_TIME, None,
            9, 900, 0, None, None, False, None, None,
        )
        state = dict(vars(scope))
        state.update(
            signal_analysis_job=None, analysis_text=Mock(), tk=tk,
            session=session, api=api, target=None, source_label=SOURCE_LABEL,
            source_rect=SOURCE_RECT, source_size=screen_size, frame=self.frame,
            frame_timestamp="different current caption", vision_masks=MASKS,
            mask_mode=False, visual_scope_display_geometry=geometry,
            primary_display_dpi_window=[dpi_window],
            ai_config=config, active_page="ai_assist", visual_scope_generation=1,
            # OpenAI-Codex_SourceCode03: the real detail callback now reads empty-state settings.
            ai_local_model_proof=None, ai_model_selection_needed=[False],
            language=SimpleNamespace(text=lambda message: display_language.text(message, "en-US")),
            visual_frame_id=9, visual_frame_captured_at_ms=900, reading_baseline_revision=0,
            ai_active_mailbox=mailbox, ai_worker_token=mailbox.request_token,
            ai_worker_scope=request_scope, ai_worker_busy=True, ai_worker_after=None,
            ai_inspection=None, ai_observation=None, ai_reviewed=False, ai_result_request_token=None,
            ai_visual_verification=None, ai_location_context=None, ai_signal_binding=None,
            ai_review_epoch=epoch, ai_send_gate=gate,
            ai_text=Mock(), ai_detail_text=Mock(), ai_result_text=Mock(),
            numeric_history_text=Mock(get=Mock(return_value="")),
            scene_category_history_text=Mock(get=Mock(return_value="")),
            numeric_reading_ticket=[None], scene_history_ticket=[None],
            root=Mock(), status=Mock(), clear=Mock(), update_ai_buttons=Mock(),
            discard_scene_history_request=Mock(), discard_numeric_reading_request=Mock(),
            stage_numeric_confirmation=Mock(), ai_location_fingerprint=Mock(return_value=()),
            refresh_ai_location_choices=Mock(),
            ScopeMaskIntersectionError=ScopeMaskIntersectionError,
            review_scope_reading_scene=review_scope_reading_scene,
        )
        exec(self.callback_code, state)

        def publish_text(value):
            state["ai_text"].get.return_value = value
            state["sync_ai_detail"]()

        state["ai_text"].set.side_effect = publish_text
        return state, mailbox, session.generation, ticket, result

    def _visible_review(self, state):
        widget = state["ai_result_text"]
        widget.insert.assert_called_once()
        review = widget.insert.call_args.args[1]
        self.assertEqual(widget.mock_calls, [
            call.configure(state="normal"), call.delete("1.0", "end"),
            call.insert("1.0", review), call.configure(state="disabled"),
        ])
        self.assertEqual(state["ai_detail_text"].mock_calls, widget.mock_calls)
        return review

    def test_ai_detail_empty_state_uses_settings_and_never_replaces_a_result_or_history(self):
        state, *_ = self._pending_reading((
            _event("Synthetic current marker", "objective", 0.95, (0, 0, 0.25, 0.25), 0),
        ))
        original_empty = "No AI result. Configure a provider and explicitly confirm each request."
        ready_empty = "No AI result yet. Review the current frame and confirm each request."
        select_model = "Choose a model in Configure AI… before requesting a review."
        configured = state["ai_config"]
        configured_text = replace(configured, modality="text")
        history = "Synthetic prior confirmed history"
        state["numeric_history_text"].get.return_value = history
        history_suffix = "\n\n" + history
        widgets = (state["ai_detail_text"], state["ai_result_text"])
        cases = (
            (None, False, original_empty),
            (None, True, select_model),
            (configured, False, ready_empty),
            (configured_text, False, ready_empty),
            (configured_text, True, ready_empty),
        )

        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            state["language"] = SimpleNamespace(text=lambda message: display_language.text(message, code))
            for config, needs_model, expected in cases:
                with self.subTest(code=code, mode=getattr(config, "modality", None), needs_model=needs_model):
                    state["ai_config"] = config
                    state["ai_model_selection_needed"][0] = needs_model
                    state["ai_text"].set("")
                    localized = display_language.text(expected, code)
                    if code.startswith("zh-"):
                        self.assertNotEqual(localized, expected)
                    for widget in widgets:
                        widget.insert.assert_called_with("1.0", localized + history_suffix)

            for existing in ("Synthetic existing review result", "Synthetic existing review error"):
                with self.subTest(code=code, existing=existing):
                    state["ai_text"].set(existing)
                    for widget in widgets:
                        widget.insert.assert_called_with("1.0", existing + history_suffix)

    def test_parsed_scene_evidence_reaches_read_only_view_with_conflicts_and_pixel_spaces(self):
        state, mailbox, generation, ticket, result = self._pending_reading((
            _event("Goal marker", "objective", 0.75, (0, 0, 0.25, 0.25), 0),
            _event("Exit icon", "icon", 0.95, (0.25, 0.5, 0.25, 0.25), 1),
            _event("Exit menu", "menu", 0.91, (0.25, 0.5, 0.25, 0.25), 2),
            _event("Dim corner", "event", 0.7499, (0.5, 0, 0.25, 0.25), 3),
        ), text=({"text": "Route", "language": "en", "confidence": 0.9,
                  "bounds": (0, 0.25, 0.25, 0.125)},))
        state["poll_ai"](mailbox, generation, ticket)
        review = self._visible_review(state)
        self.assertIs(state["ai_inspection"], result)
        self.assertIsNone(result.suggestion)
        self.assertIsNone(state["ai_signal_binding"])
        self.assertFalse(scope.visual_action_review_is_allowed(result, state["ai_visual_verification"]))
        state["stage_numeric_confirmation"].assert_not_called()
        self.assertIn("Read-only general image interpretation.", review)
        self.assertIn(f"Captured source-frame time: {CAPTURED_TIME}.", review)
        self.assertIn(f"Authorized source pixels: {SOURCE_RECT}.", review)
        self.assertIn("Original selected crop 128×96: 1,024 masked pixels", review)
        width, height = self.prepared.width, self.prepared.height
        self.assertIn(f"PNG sent to the provider {width}×{height}:", review)
        quarter_png = (0, 0, (width + 3) // 4, (height + 3) // 4)
        self.assertIn(
            f"Event 1 (Goal marker): source pixels (0, 0, 32, 24); sent-PNG pixels {quarter_png}; "
            "model-reported confidence 0.75; located evidence.",
            review,
        )
        self.assertIn("Text row 1: source pixels (0, 24, 32, 36);", review)
        located, manual = review.split("Located with sufficient evidence at confidence 0.75 or higher:", 1)[1].split(
            "Needs manual review:", 1,
        )
        self.assertIn("Objective · Goal marker", located)
        for name in ("Exit icon", "Exit menu", "Dim corner"):
            self.assertNotIn(name, located)
            self.assertIn(name, manual)
        self.assertEqual(manual.count("same image region has conflicting categories"), 2)
        self.assertIn("model-reported confidence 0.7499", manual)
        self.assertIn("Model-reported confidence is below 0.75.", manual)
        self.assertIn("Unreported categories may still be present.", review)

    def test_mask_overlap_never_displays_even_the_valid_part_of_the_reply(self):
        state, mailbox, generation, ticket, _ = self._pending_reading((
            _event("Unmasked marker", "objective", 0.95, (0, 0, 0.25, 0.25), 0),
            _event("Masked observation", "object", 0.95, (0.875, 0.875, 0.125, 0.125), 1),
        ))
        with Image.open(BytesIO(self.prepared.png_bytes)) as png:
            self.assertEqual(png.getpixel((png.width - 1, png.height - 1))[:3], (0, 0, 0))
        state["poll_ai"](mailbox, generation, ticket)
        review = self._visible_review(state)
        self.assertIn("The entire vision response was discarded", review)
        self.assertIn("overlapped masked pixels", review)
        self.assertNotIn("Unmasked marker", review)
        self.assertNotIn("Masked observation", review)
        self.assertIsNone(state["ai_inspection"])
        self.assertIsNone(state["ai_visual_verification"])
        self.assertIsNone(state["ai_result_request_token"])
        state["refresh_ai_location_choices"].assert_not_called()
        state["root"].after.assert_not_called()

    def test_late_reply_for_changed_frame_or_scope_never_reaches_the_view(self):
        for field, changed, reason in (
            ("visual_frame_id", 10, "AI result discarded because its captured frame is no longer current."),
            ("vision_masks", (), "AI result discarded because foreground, source, or request scope changed."),
            ("mask_mode", True, "AI result discarded because foreground, source, or request scope changed."),
        ):
            with self.subTest(field=field):
                state, mailbox, generation, ticket, _ = self._pending_reading((
                    _event("Late marker", "objective", 0.95, (0, 0, 0.25, 0.25), 0),
                ))
                state[field] = changed
                state["poll_ai"](mailbox, generation, ticket)
                state["clear"].assert_called_once_with(reason)
                state["ai_text"].set.assert_not_called()
                state["ai_result_text"].insert.assert_not_called()
                state["discard_numeric_reading_request"].assert_called_once_with(mailbox.request_token)
                self.assertIsNone(state["ai_inspection"])
                self.assertIsNone(state["ai_visual_verification"])
                self.assertIsNone(state["ai_result_request_token"])
                self.assertIsNone(state["ai_active_mailbox"])

    # OpenAI-Codex_SourceCode02: cover expiry after a real result leaves the mailbox.
    def test_source_recheck_respects_the_exact_deadline_for_an_already_queued_reply(self):
        timeout = (
            "ShadowPlayer stopped waiting for the AI review. The provider may have received this request. "
            "Late replies will be ignored."
        )
        for recheck_finished in (529.999, 530.0):
            with self.subTest(recheck_finished=recheck_finished):
                clock = Mock(return_value=500.0)
                state, mailbox, generation, ticket, result = self._pending_reading((
                    _event("Deadline marker", "objective", 0.95, (0, 0, 0.25, 0.25), 0),
                ), clock=clock)
                geometry_query = state["api"].display_geometry
                geometry_query.reset_mock()

                def finish_source_query(_window):
                    clock.return_value = recheck_finished
                    return state["visual_scope_display_geometry"]

                clock.return_value = 529.0
                geometry_query.side_effect = finish_source_query
                state["poll_ai"](mailbox, generation, ticket)
                self.assertIsNone(state["ai_active_mailbox"])
                state["root"].after.assert_not_called()
                if recheck_finished < 530.0:
                    self.assertIs(state["ai_inspection"], result)
                    self.assertIn("Deadline marker", self._visible_review(state))
                else:
                    geometry_query.assert_called_once_with(11)
                    self.assertIsNone(state["ai_inspection"])
                    self.assertIsNone(state["ai_result_request_token"])
                    state["discard_scene_history_request"].assert_called_once_with(mailbox.request_token)
                    state["poll_ai"](mailbox, generation, ticket)
                    state["ai_text"].set.assert_called_once_with(timeout)
                    state["status"].set.assert_called_once_with(timeout)
                    self.assertEqual(self._visible_review(state), timeout)

    def test_scope_revocation_stops_review_and_keeps_the_post_send_notice(self):
        state, mailbox, generation, ticket, _ = self._pending_reading((
            _event("Stopped marker", "objective", 0.95, (0, 0, 0.25, 0.25), 0),
        ))
        state.update(
            ai_worker_after="pending-poll", ai_review_token=None,
            clear_scene_history=Mock(), clear_historical_candidate=Mock(),
            clear_numeric_confirmation=Mock(), clear_location_preview=Mock(),
            vision_scope_reviewed=Mock(), analysis_text=Mock(),
        )
        state["invalidate_analysis"]()
        state["poll_ai"](mailbox, generation, ticket)
        notice = (
            "Scope or model configuration changed. A request was authorized for sending and may have reached "
            "the provider; any late response will be discarded."
        )
        state["root"].after_cancel.assert_called_once_with("pending-poll")
        state["root"].after.assert_not_called()
        state["ai_text"].set.assert_called_once_with(notice)
        self.assertEqual(self._visible_review(state), notice)
        self.assertIsNone(state["ai_active_mailbox"])
        self.assertIsNone(state["ai_inspection"])
        self.assertIsNone(state["ai_result_request_token"])
        self.assertFalse(state["session"].accepts_result(generation))
        self.assertFalse(state["ai_review_epoch"].current(ticket))
