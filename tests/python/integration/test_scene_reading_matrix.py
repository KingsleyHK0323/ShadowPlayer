"""Synthetic provider-to-UI scene-reading integration checks. OpenAI-Codex_Vision35"""

from __future__ import annotations

import base64
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw


_SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_SOURCE_ROOT / "src" / "python"))

from shadowplayer_worker.app.scope_preview import (
    AIRequestMailbox, format_ai_result, visual_response_contains_configured_secret,
)
from shadowplayer_worker.perception import observation_locator, scope_reading
from shadowplayer_worker.perception.scene_history import SceneHistorySession
from shadowplayer_worker.providers.ai_assist import MultimodalClient, ProviderConfig, ProviderError
from tests.python.app.test_scene_history_callbacks import _Image, _UIHarness


_MASK = (75, 75, 90, 90)
_ENDPOINT = "https://api.openai.com/v1/chat/completions"


class _FakeResponse:
    def __init__(self, body):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, limit):
        return self._body[:limit]


class _FakeTransport:
    def __init__(self, payloads):
        self._payloads = list(payloads)
        self.requests = []

    def __call__(self, request, timeout=None):
        self.requests.append((request, timeout))
        if not self._payloads:
            raise AssertionError("The synthetic transport has no queued reply")
        payload = self._payloads.pop(0)
        content = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        envelope = {"choices": [{"message": {"role": "assistant", "content": content}}]}
        body = json.dumps(envelope, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return _FakeResponse(body)


def _event(name, meaning, category, bounds, confidence, order):
    return {
        "name": name,
        "meaning": meaning,
        "kind": category,
        "bounds": list(bounds),
        "confidence": confidence,
        "order": order,
    }


def _scene_payload(category, score):
    return {
        "text": [
            {
                "text": f"Score {score}",
                "language": "en",
                "confidence": 0.99,
                "bounds": [0.05, 0.40, 0.18, 0.08],
                "value": score,
            },
            {
                "text": "Timer 0.0",
                "language": "en",
                "confidence": 0.98,
                "bounds": [0.30, 0.40, 0.18, 0.08],
                "value": 0.0,
            },
        ],
        "events": [
            _event(
                "primary gauge", "visible horizontal status indicator",
                category, [0.10, 0.10, 0.20, 0.20], 0.96, 0,
            ),
            _event(
                "unclassified marker", "visible marker needing review",
                "unknown", [0.50, 0.10, 0.10, 0.10], 0.95, 1,
            ),
            _event(
                "faint objective", "low-confidence visible target",
                "objective", [0.70, 0.10, 0.10, 0.10], 0.74, 2,
            ),
            _event(
                "same-box object claim", "visible object candidate",
                "object", [0.20, 0.60, 0.10, 0.10], 0.95, 3,
            ),
            _event(
                "same-box character claim", "visible character candidate",
                "character", [0.20, 0.60, 0.10, 0.10], 0.96, 4,
            ),
        ],
    }


def _prepared_masked_png(masks, *, side=100):
    image = Image.new("RGB", (side, side), (225, 225, 225))
    try:
        draw = ImageDraw.Draw(image)
        for left, top, right, bottom in masks:
            draw.rectangle((left, top, right - 1, bottom - 1), fill=(0, 0, 0))
        return scope_reading.prepare_masked_png(
            image, mask_applied=True, masks=masks, max_dimension=side,
        )
    finally:
        image.close()


def _client(payloads):
    config = ProviderConfig(
        "cloud",
        _ENDPOINT,
        "synthetic-vision-model",
        api_key="synthetic-openai-test-key",
        provider="openai",
        modality="vision",
    )
    transport = _FakeTransport(payloads)
    return MultimodalClient(config, transport), transport


def _inspect(client, prepared):
    return client.inspect(
        prepared.png_bytes, {}, confirmed=True, purpose="scope_reading",
    )


def _assert_transmitted_mask(test_case, request, masks):
    body = json.loads(request.data.decode("utf-8"))
    content = body["messages"][1]["content"]
    test_case.assertEqual(len(content), 2)
    image_part = content[1]
    test_case.assertEqual(image_part["type"], "image_url")
    image_url = image_part["image_url"]["url"]
    prefix = "data:image/png;base64,"
    test_case.assertTrue(image_url.startswith(prefix))
    png_bytes = base64.b64decode(image_url[len(prefix):], validate=True)

    with Image.open(BytesIO(png_bytes)) as transmitted:
        test_case.assertEqual(transmitted.format, "PNG")
        test_case.assertEqual(transmitted.size, (100, 100))
        rgb = transmitted.convert("RGB")
        try:
            for y in range(100):
                for x in range(100):
                    masked = any(
                        left <= x < right and top <= y < bottom
                        for left, top, right, bottom in masks
                    )
                    expected = (0, 0, 0) if masked else (225, 225, 225)
                    if rgb.getpixel((x, y)) != expected:
                        test_case.fail(
                            "The fake transport received pixels outside the exact synthetic mask"
                        )
        finally:
            rgb.close()


def _poll_result(harness, result, token, png_size, *, error_text=None):
    state = harness.state
    expected_scene_scope = (
        harness.callbacks["current_reading_scope_key"](),
        state["visual_scope_generation"],
        state["active_page"],
        id(state["ai_config"]),
    )
    state["scene_history_ticket"][0] = (
        token, state["scene_history_revision"][0], expected_scene_scope, object(),
    )
    request_scope = list(harness.request_scope())
    request_scope[11] = tuple(png_size)
    # OpenAI-Codex_SourceCode05: replay the post-confirmation lifecycle for the synthetic reply.
    mailbox = AIRequestMailbox(token, clock=harness.clock)
    mailbox.start_review_deadline()
    harness.send_gate.arm(token)
    if not mailbox.claim_worker():
        raise AssertionError("The synthetic worker could not claim its reply slot")
    if not mailbox.authorize_send(lambda: harness.send_gate.authorize(token)):
        raise AssertionError("The synthetic request could not consume its send permit")
    if not mailbox.publish((token, result, None, error_text)):
        raise AssertionError("The synthetic worker could not publish its reply")
    harness.set_state(
        ai_active_mailbox=mailbox,
        ai_worker_busy=True,
        ai_worker_token=token,
        ai_worker_scope=tuple(request_scope),
        ai_worker_after=None,
        ai_result_request_token=None,
        ai_inspection=None,
        ai_observation=None,
        ai_visual_verification=None,
        ai_reviewed=False,
        ai_signal_binding=None,
    )
    review_ticket = harness.review_epoch.begin()
    harness.callbacks["poll_ai"](
        mailbox, harness.review_session.generation, review_ticket,
    )
    return mailbox


def _set_next_frame(harness, frame_id, captured_at_ms):
    harness.set_state(
        frame=_Image(f"synthetic-frame-{frame_id}", size=(100, 100)),
        frame_timestamp=f"synthetic-capture-{frame_id}",
        visual_frame_id=frame_id,
        visual_frame_captured_at_ms=captured_at_ms,
        visual_frame_captured_at_monotonic=captured_at_ms / 1000,
    )


class SceneReadingMatrixIntegrationTests(unittest.TestCase):
    """Connect fake provider parsing, production verification, and real UI callbacks."""

    def test_parsed_scene_rows_flow_through_projection_and_ui_history(self):
        prepared = _prepared_masked_png((_MASK,))
        payloads = (_scene_payload("status_bar", 0), _scene_payload("object", 12))
        client, transport = _client(payloads)
        first = _inspect(client, prepared)
        self.assertEqual(first.modality, "scope_reading")
        self.assertEqual(first.text[0].value, 0)
        self.assertIs(type(first.text[0].value), int)
        self.assertEqual(first.text[1].value, 0.0)
        self.assertIs(type(first.text[1].value), float)
        self.assertEqual(first.events[0].scene_kind, "status_bar")
        self.assertEqual(len(transport.requests), 1)
        _assert_transmitted_mask(self, transport.requests[0][0], (_MASK,))

        harness = _UIHarness()
        harness.set_state(vision_masks=(_MASK,))
        _poll_result(harness, first, 101, (prepared.width, prepared.height))
        first_review = harness.rendered[-1][1]["scope_scene_review"]
        self.assertEqual(len(first_review.located), 1)
        primary = first_review.located[0]
        self.assertEqual(primary.source_box, (10, 10, 30, 30))
        self.assertEqual(primary.png_box, (10, 10, 30, 30))
        self.assertEqual(
            tuple(item.scene_kind for item in first_review.needs_review),
            ("unknown", "objective", "object", "character"),
        )
        self.assertIn("unknown-category", first_review.needs_review[0].reasons)
        self.assertIn("low-confidence", first_review.needs_review[1].reasons)
        self.assertTrue(all(
            "same-box-category-conflict" in item.reasons
            for item in first_review.needs_review[2:]
        ))
        self.assertNotIn("unknown", first_review.unreported_kinds)
        self.assertIn("interface", first_review.unreported_kinds)
        self.assertIn("Categories not reported:", harness.scene_text.get())
        self.assertIn("Unreported categories may still be visible.", harness.scene_text.get())
        self.assertNotIn("primary gauge", harness.scene_text.get())
        history_session = harness.state["scene_history_session"][0]

        # OpenAI-Codex_SourceCode03: use the evidence actually published to both UI consumers.
        verification = first_review.verification
        self.assertIs(harness.state["ai_visual_verification"], verification)
        legacy = scope_reading.verify_scope_reading(
            first.text, first.events, source_size=(100, 100), png_size=(100, 100), masks=(_MASK,),
        )
        formatted = format_ai_result(
            first, visual_verification=verification, source_size=(100, 100),
            png_size=(100, 100), scope_scene_review=first_review,
        )
        self.assertTrue(verification.evidence_sufficient)
        self.assertEqual(verification.observations[:2], legacy.observations[:2])
        for row in verification.observations[2:]:
            with self.subTest(event=row.index):
                location = observation_locator.ai_location(
                    verification, row, modality=first.modality, source_size=(100, 100), masks=(_MASK,),
                )
                self.assertEqual(location.box, row.source_box)
                description = observation_locator.describe_location(location)
                pixel_line, = (
                    line for line in formatted.splitlines()
                    if line.startswith(f"Event {row.index + 1} (")
                )
                if row.index == primary.index:
                    self.assertEqual(row, legacy.observations[row.index + 2])
                    self.assertIn("located evidence", pixel_line)
                    self.assertEqual(location.status, "model_reported")
                else:
                    scene_item = next(
                        item for item in first_review.needs_review if item.index == row.index
                    )
                    self.assertEqual(row.reasons, scene_item.reasons)
                    self.assertFalse(row.adoptable)
                    self.assertIn("manual review", pixel_line)
                    self.assertNotIn("located evidence", pixel_line)
                    self.assertIn("Check", description)
                    expected_status = "low_evidence" if row.index == 2 else "unconfirmed"
                    self.assertEqual(location.status, expected_status)

        generic_row = legacy.observations[3]
        self.assertTrue(generic_row.adoptable)
        self.assertEqual(generic_row.reasons, ())
        self.assertEqual(observation_locator.ai_location(
            legacy, generic_row, modality="vision", source_size=(100, 100), masks=(_MASK,),
        ).status, "model_reported")
        with self.assertRaisesRegex(ValueError, "not a general scope-reading response"):
            scope_reading.review_scope_reading_scene(
                replace(first, modality="vision"), source_size=(100, 100), png_size=(100, 100),
            )

        _set_next_frame(harness, 11, 1010)
        second = _inspect(client, prepared)
        self.assertEqual(second.events[0].scene_kind, "object")
        self.assertEqual(len(transport.requests), 2)
        _poll_result(harness, second, 102, (prepared.width, prepared.height))
        self.assertIs(harness.state["scene_history_session"][0], history_session)
        second_review = harness.rendered[-1][1]["scope_scene_review"]
        self.assertEqual(second_review.located[0].source_box, (10, 10, 30, 30))
        self.assertEqual(second_review.located[0].png_box, (10, 10, 30, 30))
        summary = harness.scene_text.get()
        self.assertIn("Frames 10 → 11 were captured at 1000 → 1010 ms", summary)
        self.assertIn("report changed from status_bar to object. Recheck this region.", summary)
        self.assertIn("Response-array order does not show event timing.", summary)
        self.assertIn("Unreported categories may still be visible.", summary)
        self.assertNotIn("same-box object claim", summary)

    def test_png_box_conflict_stays_reviewable_and_duplicate_category_keeps_history_rule(self):
        # Use known source and encoded PNG dimensions with the same projected mask.
        prepared = _prepared_masked_png(((3, 3, 5, 5),), side=5)
        payload = {"text": [], "events": [
            _event("object", "visible shape", "object", (.10, .10, .20, .20), .95, 0),
            _event("person", "visible shape", "character", (.12, .12, .20, .20), .95, 1),
            _event("menu A", "visible options", "menu", (.60, .10, .20, .20), .95, 2),
            _event("menu B", "visible options", "menu", (.60, .10, .20, .20), .95, 3),
            _event("icon", "visible symbol", "icon", (.10, .55, .10, .15), .95, 4),
        ]}
        client, transport = _client((payload,))
        result = _inspect(client, prepared)
        harness = _UIHarness()
        harness.set_state(vision_masks=(_MASK,))
        _poll_result(harness, result, 105, (prepared.width, prepared.height))
        self.assertEqual(len(transport.requests), 1)
        review = harness.rendered[-1][1]["scope_scene_review"]
        verification = review.verification
        self.assertEqual(tuple(item.index for item in review.needs_review), (0, 1))
        self.assertEqual(tuple(item.index for item in review.located), (2, 3, 4))
        first, second = verification.observations[:2]
        self.assertNotEqual(first.source_box, second.source_box)
        self.assertEqual(first.png_box, second.png_box)
        for item in (first, second):
            self.assertFalse(item.adoptable)
            self.assertEqual(item.reasons, ("same-box-category-conflict",))
        self.assertIn("review needed. Current=menu (2).", harness.scene_text.get())
        self.assertIn("current frame reported icon.", harness.scene_text.get())

        unresolved = scope_reading.review_scope_reading_scene(
            replace(result, events=result.events[:2]), source_size=(100, 100),
            png_size=(5, 5), masks=(_MASK,),
        )
        self.assertFalse(unresolved.verification.evidence_sufficient)
        self.assertEqual(unresolved.located, ())
        self.assertEqual(unresolved.needs_review, review.needs_review)

        location = observation_locator.ai_location(
            verification, first, modality=result.modality, source_size=(100, 100),
            masks=(_MASK,),
        )
        self.assertEqual(location.status, "unconfirmed")
        self.assertEqual(location.box, (10, 10, 30, 30))
        with Image.new("RGB", (100, 100), (225, 225, 225)) as image:
            rendered = observation_locator.render_location(image, location)
            try:
                self.assertEqual(rendered.viewport, (0, 0, 100, 100))
                self.assertFalse(rendered.partial)
                self.assertEqual(rendered.image.getpixel((10, 10)), (255, 220, 0))
                self.assertEqual(rendered.image.getpixel((80, 80)), (0, 0, 0))
            finally:
                rendered.close()

    def test_numeric_conflict_prevents_an_otherwise_located_scene_row(self):
        prepared = _prepared_masked_png((_MASK,))
        payload = {
            "text": [
                {
                    "text": "Score 10",
                    "language": "en",
                    "confidence": 0.99,
                    "bounds": [0.30, 0.40, 0.20, 0.08],
                    "value": 10,
                },
                {
                    "text": "Score 11",
                    "language": "en",
                    "confidence": 0.99,
                    "bounds": [0.30, 0.40, 0.20, 0.08],
                    "value": 11,
                },
            ],
            "events": [
                _event(
                    "visible icon", "clear interface icon",
                    "icon", [0.10, 0.10, 0.20, 0.20], 0.96, 0,
                ),
            ],
        }
        client, transport = _client((payload,))
        result = _inspect(client, prepared)
        harness = _UIHarness()
        _poll_result(harness, result, 201, (prepared.width, prepared.height))

        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(len(result.text), 2)
        self.assertEqual(len(harness.rendered), 1)
        review = harness.rendered[0][1]["scope_scene_review"]
        self.assertEqual(review.verification.conflicts, (scope_reading.NumericConflict(0, 1),))
        self.assertEqual(review.located, ())
        self.assertEqual(len(review.needs_review), 1)
        self.assertIn("numeric-conflict-blocks-positive-review", review.needs_review[0].reasons)
        text_rows = review.verification.observations[:2]
        self.assertTrue(all(row.reasons == ("numeric-conflict",) for row in text_rows))
        event = review.verification.observations[-1]
        self.assertFalse(event.adoptable)
        self.assertEqual(event.reasons, review.needs_review[0].reasons)
        self.assertIn("Human review is needed for 1 reported region(s).", harness.scene_text.get())
        self.assertNotIn("current frame reported icon", harness.scene_text.get())

    def test_missing_scope_arrays_are_rejected_before_scene_history(self):
        # OpenAI-Codex_SourceCode03
        prepared = _prepared_masked_png((_MASK,))
        png_size = (prepared.width, prepared.height)
        for payload in ({}, {"text": []}, {"events": []}):
            with (
                self.subTest(payload=payload),
                patch.object(SceneHistorySession, "review", autospec=True,
                             side_effect=SceneHistorySession.review) as review_history,
                patch.object(SceneHistorySession, "clear", autospec=True,
                             side_effect=SceneHistorySession.clear) as clear_history,
            ):
                client, transport = _client((_scene_payload("interface", 0), payload))
                harness = _UIHarness()
                harness.set_state(vision_masks=(_MASK,))
                _poll_result(harness, _inspect(client, prepared), 211, png_size)
                previous_history = harness.state["scene_history_session"][0]
                self.assertIsInstance(previous_history, SceneHistorySession)
                review_history.assert_called_once()
                self.assertIs(review_history.call_args.args[0], previous_history)
                self.assertEqual(review_history.call_args.kwargs["frame_id"], 10)
                clear_history.assert_not_called()
                self.assertEqual(len(harness.rendered), 1)

                _set_next_frame(harness, 11, 1010)
                with self.assertRaisesRegex(ProviderError, "^The model response has an unsupported schema$") as rejected:
                    _inspect(client, prepared)
                error = rejected.exception
                error_text = f"{type(error).__name__}: {error}"
                _poll_result(harness, None, 212, png_size, error_text=error_text)

                self.assertEqual(len(transport.requests), 2)
                self.assertEqual(len(harness.rendered), 1)
                review_history.assert_called_once()
                clear_history.assert_called_once_with(previous_history)
                self.assertIsNone(harness.state["scene_history_session"][0])
                self.assertIsNone(harness.state["scene_history_ticket"][0])
                self.assertIsNone(harness.state["scene_history_expiry"][0])
                self.assertIsNone(harness.state["ai_result_request_token"])
                self.assertIsNone(harness.state["ai_active_mailbox"])
                self.assertEqual(harness.scene_text.get(), "")
                self.assertEqual(harness.ai_text.get(), f"AI request failed closed: {error_text}")

    def test_explicit_empty_scope_arrays_reach_the_read_only_scene_review(self):
        prepared = _prepared_masked_png((_MASK,))
        client, transport = _client(({"text": [], "events": []},))
        result = _inspect(client, prepared)
        harness = _UIHarness()
        harness.set_state(vision_masks=(_MASK,))
        _poll_result(harness, result, 221, (prepared.width, prepared.height))

        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(len(harness.rendered), 1)
        review = harness.rendered[0][1]["scope_scene_review"]
        self.assertEqual(review.located, ())
        self.assertEqual(review.needs_review, ())
        self.assertFalse(review.verification.evidence_sufficient)
        self.assertIsNone(result.suggestion)

    # OpenAI-Codex_SourceCode03: check display boundaries after real response parsing.
    def test_scope_reading_displays_hidden_whitespace_as_one_space(self):
        separators = ("\r", "\n", "\r\n", "\t", "\v", "\f", "\u0085", "\u2028", "\u2029", "\r\n\t")
        raw_text = tuple(f"HP  12{separator}3  OK" for separator in separators)
        raw_text += ("manual\u202ereview\x1b", "\r\n\t\u2028\u2029\u202e")
        payload = {
            "text": [
                {"text": text, "language": "en", "confidence": 0.98,
                 "bounds": [0.1, 0.1, 0.2, 0.2]}
                for text in raw_text
            ],
            "events": [
                _event("Status\r\nmarker", "Top\u0085bottom", "status_bar",
                       (0.4, 0.1, 0.2, 0.2), 0.98, 0),
            ],
        }
        payload["text"][0]["value"] = "4\t5"
        prepared = _prepared_masked_png((_MASK,))
        client, transport = _client((payload,))
        result = _inspect(client, prepared)
        png_size = (prepared.width, prepared.height)
        review = scope_reading.review_scope_reading_scene(
            result, source_size=(100, 100), png_size=png_size, masks=(_MASK,),
        )
        rendered = format_ai_result(
            result, source_size=(100, 100), png_size=png_size,
            visual_verification=review.verification, scope_scene_review=review,
        )

        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(rendered.count("• HP  12 3  OK [en,"), len(separators))
        self.assertNotIn("HP  123", rendered)
        self.assertIn("= 4 5", rendered)
        self.assertIn("• manualreview [en,", rendered)
        self.assertIn("• [No visible text] [en,", rendered)
        self.assertIn("UI event #1: Status marker — Top bottom", rendered)
        self.assertEqual(tuple(row.text for row in result.text), raw_text)
        self.assertEqual(result.text[0].value, "4\t5")
        self.assertEqual((result.events[0].name, result.events[0].meaning),
                         ("Status\r\nmarker", "Top\u0085bottom"))
        self.assertEqual(review.verification.conflicts, ())

    def test_scope_display_secret_checks_keep_raw_compact_and_visible_forms(self):
        payload = {
            "text": [
                {"text": "fixture-\r\nmarker", "language": "en", "confidence": 0.98,
                 "bounds": [0.1, 0.1, 0.2, 0.2]},
            ],
            "events": [],
        }
        client, _transport = _client((payload,))
        result = _inspect(client, _prepared_masked_png(()))
        for synthetic_marker in ("fixture-\r\nmarker", "fixture-marker", "fixture- marker"):
            with self.subTest(synthetic_marker=synthetic_marker):
                self.assertTrue(visual_response_contains_configured_secret(result, (synthetic_marker,)))
        self.assertFalse(visual_response_contains_configured_secret(result, ("other-marker",)))

    def test_mask_intersection_discards_parsed_result_before_history(self):
        prepared = _prepared_masked_png((_MASK,))
        payload = {
            "text": [],
            "events": [
                _event(
                    "masked indicator", "claim inside masked pixels",
                    "event", [0.75, 0.75, 0.10, 0.10], 0.99, 0,
                ),
            ],
        }
        client, transport = _client((payload,))
        result = _inspect(client, prepared)
        harness = _UIHarness()
        harness.set_state(vision_masks=(_MASK,))

        _poll_result(harness, result, 301, (prepared.width, prepared.height))

        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(harness.rendered, [])
        self.assertIsNone(harness.state["ai_inspection"])
        self.assertIsNone(harness.state["ai_visual_verification"])
        self.assertIsNone(harness.state["scene_history_session"][0])
        self.assertEqual(harness.scene_text.get(), "")

    def test_source_invalidation_discards_already_parsed_result(self):
        prepared = _prepared_masked_png((_MASK,))
        client, transport = _client((_scene_payload("interface", 0),))
        result = _inspect(client, prepared)
        harness = _UIHarness()
        harness.scope_current = False

        _poll_result(harness, result, 401, (prepared.width, prepared.height))

        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(harness.rendered, [])
        self.assertIsNone(harness.state["ai_inspection"])
        self.assertIsNone(harness.state["ai_visual_verification"])
        self.assertIsNone(harness.state["scene_history_session"][0])
        self.assertIsNone(harness.state["scene_history_ticket"][0])
        self.assertEqual(harness.scene_text.get(), "")


# OpenAI-Codex_Vision35
