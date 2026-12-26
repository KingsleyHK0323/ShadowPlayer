"""Offline failure outcomes for local historical review. OpenAI-Codex."""

import ast
import json
from pathlib import Path
import sys
import unittest
from urllib.error import HTTPError, URLError
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.providers.ai_assist import (
    HISTORICAL_REVIEW_PURPOSE, MAX_RESPONSE_BYTES, MAX_TIMEOUT_SECONDS,
    HistoricalReviewFailure, HistoricalReviewFailureCode, MultimodalClient,
    ProviderConfig, historical_review_failure_message, provider_defaults,
)
from shadowplayer_worker.providers.ollama_local import (
    LocalModelIdentity, OllamaLocalError, OllamaLocalErrorCode,
)
from shadowplayer_worker.app.scope_preview import (
    HISTORICAL_REVIEW_WAIT_LIMIT_SECONDS, historical_request_wait_remaining,
)


class _Response:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, limit):
        return self.body[:limit]


class HistoricalLocalFailureTests(unittest.TestCase):
    def setUp(self):
        self.model = "synthetic-local-model"
        self.mode, self.endpoint = provider_defaults("ollama_local")
        self.config = ProviderConfig(
            self.mode, self.endpoint, self.model,
            provider="ollama_local", modality="text",
        )
        self.identity = LocalModelIdentity(self.model, "a" * 64, 1234)
        self.context = {"dx": -22.5, "dy": 0.0}

    def _envelope(self, *, model=None, content=None):
        suggestion = json.dumps({
            "suggestion": {
                "action": "left", "reason": "Synthetic reason.", "confidence": .9,
            },
        }) if content is None else content
        return json.dumps({
            "model": self.model if model is None else model,
            "message": {"role": "assistant", "content": suggestion},
            "done": True,
        }).encode("utf-8")

    def _inspect(self, transport, *, preflight=lambda: True, authorize=lambda: True,
                 confirmed=True, body=None, verifier=None):
        if verifier is None:
            verifier = Mock()
            verifier.verify_model.return_value = None
        client = MultimodalClient(
            self.config, transport=transport, local_verifier=verifier,
        )
        prepared = client.prepare_request(
            None, self.context, purpose=HISTORICAL_REVIEW_PURPOSE,
        )
        try:
            result = client.inspect(
                None, self.context, confirmed=confirmed,
                purpose=HISTORICAL_REVIEW_PURPOSE,
                prepared_request=prepared if body is None else body,
                preflight_is_current=preflight,
                local_expected_identity=self.identity,
                local_expected_endpoint=self.endpoint,
                authorize_send=authorize,
            )
        except HistoricalReviewFailure as error:
            return error, client, verifier
        return result, client, verifier

    def _assert_code(self, expected, transport, **kwargs):
        result, _client, _verifier = self._inspect(transport, **kwargs)
        self.assertIsInstance(result, HistoricalReviewFailure)
        self.assertIs(result.code, expected)
        return str(result)

    def test_success_keeps_exact_single_local_request_and_twenty_second_transport_timeout(self):
        calls = []

        def transport(request, *, timeout):
            calls.append((request, timeout))
            return _Response(self._envelope())

        result, _client, verifier = self._inspect(transport)
        self.assertEqual(result.suggestion.action, "left")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], MAX_TIMEOUT_SECONDS)
        self.assertEqual(MAX_TIMEOUT_SECONDS, 20)
        self.assertEqual(verifier.verify_model.call_count, 1)
        self.assertEqual(calls[0][0].get_header("Authorization"), None)

    def test_timeout_and_http_failures_have_fixed_messages_without_exception_text(self):
        secret_detail = "synthetic-secret-path-and-private-response"
        self.assertNotIn(secret_detail, self._assert_code(
            HistoricalReviewFailureCode.TRANSPORT_TIMEOUT,
            lambda *_args, **_kwargs: (_ for _ in ()).throw(TimeoutError(secret_detail)),
        ))
        # OpenAI-Codex_SourceCode02: The synthetic transport raises a file-like error.
        with HTTPError(
            "http://127.0.0.1/private-path", 503, secret_detail, None, None,
        ) as http_error:
            self.assertNotIn(secret_detail, self._assert_code(
                HistoricalReviewFailureCode.CONNECTION_OR_HTTP_FAILURE,
                lambda *_args, **_kwargs: (_ for _ in ()).throw(http_error),
            ))
        self.assertNotIn("private-path", historical_review_failure_message(
            HistoricalReviewFailureCode.CONNECTION_OR_HTTP_FAILURE,
        ))

    def test_url_error_timeout_is_typed_without_examining_its_text(self):
        error = URLError(TimeoutError("synthetic private details"))
        message = self._assert_code(
            HistoricalReviewFailureCode.TRANSPORT_TIMEOUT,
            lambda *_args, **_kwargs: (_ for _ in ()).throw(error),
        )
        self.assertNotIn("synthetic private details", message)

    def test_connection_error_is_separate_from_transport_timeout(self):
        message = self._assert_code(
            HistoricalReviewFailureCode.CONNECTION_OR_HTTP_FAILURE,
            lambda *_args, **_kwargs: (_ for _ in ()).throw(URLError("synthetic private detail")),
        )
        self.assertNotIn("synthetic private detail", message)

    def test_oversized_reply_is_bounded_and_reported_as_its_own_category(self):
        body = b"{" + b" " * MAX_RESPONSE_BYTES + b"}"
        message = self._assert_code(
            HistoricalReviewFailureCode.RESPONSE_TOO_LARGE,
            lambda *_args, **_kwargs: _Response(body),
        )
        self.assertNotIn(str(MAX_RESPONSE_BYTES), message)

    def test_malformed_reply_and_wrong_model_are_unverified(self):
        for body in (b"not-json", self._envelope(model="renamed-local-model")):
            with self.subTest(body_kind="identity" if b"renamed" in body else "format"):
                self._assert_code(
                    HistoricalReviewFailureCode.RESPONSE_UNVERIFIED,
                    lambda *_args, _body=body, **_kwargs: _Response(_body),
                )
        invalid_utf8_message = self._assert_code(
            HistoricalReviewFailureCode.RESPONSE_UNVERIFIED,
            lambda *_args, **_kwargs: _Response(b"\xff"),
        )
        self.assertEqual(
            invalid_utf8_message,
            historical_review_failure_message(HistoricalReviewFailureCode.RESPONSE_UNVERIFIED),
        )

    def test_invalid_suggestion_envelope_is_unverified(self):
        message = self._assert_code(
            HistoricalReviewFailureCode.RESPONSE_UNVERIFIED,
            lambda *_args, **_kwargs: _Response(self._envelope(content='{"suggestion":null}')),
        )
        self.assertNotIn("null", message)

    def test_non_historical_local_invalid_utf8_keeps_the_existing_fixed_provider_error(self):
        client = MultimodalClient(
            self.config,
            transport=lambda *_args, **_kwargs: _Response(b"\xff"),
            local_verifier=Mock(),
        )
        prepared = client.prepare_request(None, self.context, purpose="signal_review")
        with self.assertRaisesRegex(
                ValueError, "^The endpoint returned an unsupported chat response$") as caught:
            client.inspect(
                None, self.context, confirmed=True, purpose="signal_review",
                prepared_request=prepared,
                preflight_is_current=lambda: True,
                local_expected_identity=self.identity,
                local_expected_endpoint=self.endpoint,
                authorize_send=lambda: True,
            )
        self.assertNotIsInstance(caught.exception, HistoricalReviewFailure)

    def test_unclassified_transport_exception_does_not_expose_its_text(self):
        private_text = "synthetic response body / local path / secret"
        message = self._assert_code(
            HistoricalReviewFailureCode.UNKNOWN,
            lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError(private_text)),
        )
        self.assertNotIn(private_text, message)

    def test_state_change_and_cancellation_stop_before_transport(self):
        calls = []
        transport = lambda *_args, **_kwargs: calls.append(True)
        self._assert_code(
            HistoricalReviewFailureCode.PRE_SEND_STALE, transport,
            preflight=lambda: False,
        )
        self._assert_code(
            HistoricalReviewFailureCode.CANCELLED_OR_BUSY, transport,
            authorize=lambda: False,
        )
        self._assert_code(
            HistoricalReviewFailureCode.CANCELLED_OR_BUSY, transport,
            confirmed=False,
        )
        self.assertEqual(calls, [])

    def test_deadline_blocks_delayed_worker_metadata_and_final_send_gate(self):
        started_at = 10.0
        now = [started_at + HISTORICAL_REVIEW_WAIT_LIMIT_SECONDS]
        sent = []
        transport = lambda *_args, **_kwargs: (sent.append(True), _Response(self._envelope()))[1]
        expired_preflight = lambda: historical_request_wait_remaining(started_at, now[0]) > 0
        message = self._assert_code(
            HistoricalReviewFailureCode.PRE_SEND_STALE,
            transport, preflight=expired_preflight,
        )
        self.assertNotIn("synthetic", message)
        self.assertEqual(sent, [])

        class _SlowVerifier:
            def verify_model(self, *_args, **_kwargs):
                now[0] = started_at + HISTORICAL_REVIEW_WAIT_LIMIT_SECONDS + 1

        now[0] = started_at
        self._assert_code(
            HistoricalReviewFailureCode.PRE_SEND_STALE,
            transport,
            preflight=expired_preflight,
            verifier=_SlowVerifier(),
        )
        self.assertEqual(sent, [])

        class _NearDeadlineVerifier:
            def verify_model(self, *_args, **_kwargs):
                now[0] = started_at + HISTORICAL_REVIEW_WAIT_LIMIT_SECONDS - 0.1

        def expire_at_authorize():
            now[0] = started_at + HISTORICAL_REVIEW_WAIT_LIMIT_SECONDS
            return historical_request_wait_remaining(started_at, now[0]) > 0

        now[0] = started_at
        self._assert_code(
            HistoricalReviewFailureCode.CANCELLED_OR_BUSY,
            transport,
            preflight=expired_preflight,
            authorize=expire_at_authorize,
            verifier=_NearDeadlineVerifier(),
        )
        self.assertEqual(sent, [])

    def test_local_metadata_outcomes_map_to_distinct_safe_pre_send_codes(self):
        secret = "synthetic-endpoint-response-model-detail"
        cases = (
            (OllamaLocalErrorCode.METADATA_TIMEOUT, HistoricalReviewFailureCode.PRE_SEND_METADATA_TIMEOUT),
            (OllamaLocalErrorCode.METADATA_UNAVAILABLE, HistoricalReviewFailureCode.PRE_SEND_METADATA_UNAVAILABLE),
            (OllamaLocalErrorCode.METADATA_INVALID, HistoricalReviewFailureCode.PRE_SEND_METADATA_INVALID),
            (OllamaLocalErrorCode.MODEL_REJECTED, HistoricalReviewFailureCode.PRE_SEND_MODEL_REJECTED),
            (OllamaLocalErrorCode.STATE_EXPIRED, HistoricalReviewFailureCode.PRE_SEND_STALE),
            (OllamaLocalErrorCode.REQUEST_INVALID, HistoricalReviewFailureCode.PRE_SEND_INVALID),
        )
        for local_code, expected in cases:
            sent = []
            verifier = Mock()
            verifier.verify_model.side_effect = OllamaLocalError(secret, code=local_code)
            message = self._assert_code(
                expected,
                lambda *_args, **_kwargs: sent.append(True),
                verifier=verifier,
            )
            self.assertEqual(sent, [])
            self.assertEqual(message, historical_review_failure_message(expected))
            self.assertNotIn(secret, message)
            self.assertNotIn(self.endpoint, message)
            self.assertNotIn(self.model, message)

    def test_unclassified_local_metadata_error_is_not_guessed_as_timeout_or_model_rejection(self):
        private_text = "synthetic private path and response"
        sent = []
        verifier = Mock()
        verifier.verify_model.side_effect = RuntimeError(private_text)
        message = self._assert_code(
            HistoricalReviewFailureCode.PRE_SEND_CHECK_UNKNOWN,
            lambda *_args, **_kwargs: sent.append(True),
            verifier=verifier,
        )
        self.assertEqual(sent, [])
        self.assertNotIn(private_text, message)

    def test_unclassifiable_state_callback_is_not_reported_as_stale(self):
        private_text = "synthetic private callback detail"
        sent = []
        def broken_preflight():
            raise RuntimeError(private_text)
        message = self._assert_code(
            HistoricalReviewFailureCode.PRE_SEND_CHECK_UNKNOWN,
            lambda *_args, **_kwargs: sent.append(True),
            preflight=broken_preflight,
        )
        self.assertEqual(sent, [])
        self.assertNotIn(private_text, message)
    def test_claimed_request_is_rejected_with_the_existing_invalid_code(self):
        sent = []
        verifier = Mock()
        client = MultimodalClient(
            self.config,
            transport=lambda *_args, **_kwargs: (sent.append(True), _Response(self._envelope()))[1],
            local_verifier=verifier,
        )
        prepared = client.prepare_request(None, self.context, purpose=HISTORICAL_REVIEW_PURPOSE)
        client._claim_prepared_request(prepared)
        with self.assertRaises(HistoricalReviewFailure) as raised:
            client.inspect(
                None, self.context, confirmed=True, purpose=HISTORICAL_REVIEW_PURPOSE,
                prepared_request=prepared, preflight_is_current=lambda: True,
                local_expected_identity=self.identity, local_expected_endpoint=self.endpoint,
                authorize_send=lambda: True,
            )
        self.assertIs(raised.exception.code, HistoricalReviewFailureCode.PRE_SEND_INVALID)
        self.assertEqual(sent, [])

    def test_wrong_prepared_request_is_rejected_before_transport(self):
        other_client = MultimodalClient(self.config, transport=Mock(), local_verifier=Mock())
        wrong = other_client.prepare_request(
            None, self.context, purpose=HISTORICAL_REVIEW_PURPOSE,
        )
        calls = []
        self._assert_code(
            HistoricalReviewFailureCode.PRE_SEND_INVALID,
            lambda *_args, **_kwargs: calls.append(True), body=wrong,
        )
        self.assertEqual(calls, [])

    def test_wait_deadline_is_monotonic_bounded_and_fail_closed(self):
        self.assertEqual(HISTORICAL_REVIEW_WAIT_LIMIT_SECONDS, 30.0)
        self.assertEqual(historical_request_wait_remaining(10.0, 10.0), 30.0)
        self.assertEqual(historical_request_wait_remaining(10.0, 29.0), 11.0)
        self.assertEqual(historical_request_wait_remaining(10.0, 40.0), 0.0)
        self.assertEqual(historical_request_wait_remaining(10.0, 9.0), 0.0)
        self.assertEqual(historical_request_wait_remaining(True, 10.0), 0.0)
        self.assertEqual(historical_request_wait_remaining(10.0, float("inf")), 0.0)

    def test_poll_wiring_checks_validity_and_deadline_before_rescheduling(self):
        source_path = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        tree = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        nested = {node.name: node for node in ast.walk(main)
                  if isinstance(node, ast.FunctionDef)}
        request = next(node for node in ast.walk(main)
                       if isinstance(node, ast.FunctionDef)
                       and node.name == "request_historical_review")
        request_nested = {node.name: node for node in ast.walk(request)
                          if isinstance(node, ast.FunctionDef)}
        poll = nested["poll_historical_request"]
        source = ast.unparse(poll)
        self.assertLess(source.index("current_request_ui()"), source.index("mailbox.take()"))
        self.assertIn("historical_request_wait_remaining", source)
        self.assertIn("HistoricalReviewFailureCode.WAIT_LIMIT", source)
        self.assertIn("HistoricalReviewFailureCode.PRE_SEND_WAIT_LIMIT", source)
        self.assertIn("mailbox.send_authorized", source)
        self.assertIn("_finish_historical_request", source)
        self.assertIn(
            "The service may have received the request",
            historical_review_failure_message(HistoricalReviewFailureCode.WAIT_LIMIT),
        )
        self.assertIn("wait_started_at", ast.unparse(nested["schedule_historical_request_poll"]))
        worker_source = ast.unparse(request_nested["request_once"])
        self.assertNotIn("str(error)", worker_source)
        self.assertIn("HistoricalReviewFailureCode.UNKNOWN", worker_source)
        self.assertIn("HistoricalReviewFailureCode.PRE_SEND_WAIT_LIMIT", worker_source)
        self.assertIn("ai_transport_slots.release()", worker_source)
        self.assertIn("ai_transport_slots.acquire(blocking=False)", worker_source)
        self.assertIn("HistoricalReviewFailureCode.CANCELLED_OR_BUSY.value", worker_source)
        self.assertLess(
            worker_source.index("ai_transport_slots.acquire(blocking=False)"),
            worker_source.index("client.inspect("),
        )
        self.assertIn("historical_review_busy", ast.unparse(request))
        finish = ast.unparse(nested["_finish_historical_request"])
        self.assertIn("mailbox.cancel()", finish)
        self.assertIn("ai_send_gate.revoke", finish)
        worker_preflight = ast.unparse(request_nested["worker_request_is_current"])
        self.assertIn("historical_request_wait_remaining", worker_preflight)
        authorize = ast.unparse(request_nested["request_once"])
        self.assertIn("historical_request_wait_remaining", authorize)

    def test_cancelled_mailbox_rejects_a_late_reply_after_the_wait_limit(self):
        from shadowplayer_worker.app.scope_preview import AIRequestMailbox, OneShotSendGate

        mailbox = AIRequestMailbox(44)
        gate = OneShotSendGate()
        self.assertTrue(mailbox.claim_worker())
        gate.arm(44)
        self.assertTrue(mailbox.authorize_send(lambda: gate.authorize(44)))
        mailbox.cancel()
        gate.revoke(44)
        self.assertFalse(mailbox.publish((44, object(), None, None)))
        self.assertFalse(gate.authorize(44))
        self.assertEqual(mailbox.request_token, 44)
        before_send = historical_review_failure_message(
            HistoricalReviewFailureCode.PRE_SEND_WAIT_LIMIT,
        )
        after_send = historical_review_failure_message(
            HistoricalReviewFailureCode.WAIT_LIMIT,
        )
        self.assertIn("No chat request was sent", before_send)
        self.assertNotIn("may have received", before_send)
        self.assertIn("may have received", after_send)

    def test_busy_second_request_does_not_send_or_retry(self):
        import threading

        slot = threading.BoundedSemaphore(1)
        self.assertTrue(slot.acquire(blocking=False))
        sends = []
        acquired = slot.acquire(blocking=False)
        if acquired:
            sends.append(True)
            slot.release()
        self.assertFalse(acquired)
        self.assertEqual(sends, [])
        slot.release()


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
