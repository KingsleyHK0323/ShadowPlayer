"""Offline contract tests for local/cloud multimodal assistance. OpenAI-Codex integration. OpenAI-Codex."""

import json
import hashlib
from dataclasses import replace
from http.client import HTTPMessage, HTTPResponse, IncompleteRead, RemoteDisconnected
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch
from urllib.error import HTTPError
from urllib.parse import urlsplit

_REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_REPOSITORY_ROOT / "src" / "python"))

# OpenAI-Codex

from shadowplayer_worker.providers.ai_assist import (
    ALLOWED_ACTIONS,
    ActionSuggestion,
    MultimodalClient as _MultimodalClient,
    HistoricalReviewFailure,
    HistoricalReviewFailureCode,
    LOCAL_SIGNAL_EXTENDED_APP_WAIT_SECONDS,
    LOCAL_SIGNAL_EXTENDED_TRANSPORT_TIMEOUT_SECONDS,
    LocalSignalWaitSelection,
    MAX_RESPONSE_BYTES,
    ProviderConfig,
    ProviderError,
    PROVIDER_DEFAULTS,
    ReviewLedger,
    add_accepted_action_label,
    payload_preview,
    provider_defaults,
    default_model_selection, model_selection_display, model_selection_value,
)
from shadowplayer_worker.providers.ollama_local import (
    LocalModelIdentity, OllamaLocalClient, OllamaLocalError, VerifiedLocalModel,
)
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.app.scope_preview import AnalysisSession, OneShotSendGate
from shadowplayer_worker.privacy import verified_storage

try:
    from PIL import Image
except ImportError:
    Image = None


class FakeResponse:
    def __init__(self, body):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, limit):
        return self._body[:limit]


def png(size=(480, 300), color="#102030"):
    from io import BytesIO

    output = BytesIO()
    Image.new("RGB", size, color).save(output, format="PNG")
    return output.getvalue()


def envelope(content):
    return json.dumps({"choices": [{"message": {"content": json.dumps(content)}}]}).encode()


class FakeLocalModelVerifier:
    def __init__(self, failure=None):
        self.calls = []
        self.failure = failure

    def verify_model(self, endpoint, model, modality, *, expected_identity=None, is_current=None):
        self.calls.append((endpoint, model, modality, expected_identity))
        if is_current is not None and is_current() is not True:
            raise OllamaLocalError("The local model check became outdated. No model request was sent.")
        if self.failure is not None:
            raise self.failure
        return object()


class MultimodalClient(_MultimodalClient):
    """Provide explicit synthetic local proof and consent in provider tests."""

    def __init__(self, config, transport=None, *, local_verifier=None):
        if config.provider == "ollama_local" and local_verifier is None:
            local_verifier = FakeLocalModelVerifier()
        super().__init__(config, transport, local_verifier=local_verifier)

    def inspect(self, *args, **kwargs):
        if self.config.provider == "ollama_local":
            kwargs.setdefault("preflight_is_current", lambda: True)
            kwargs.setdefault(
                "local_expected_identity",
                LocalModelIdentity(self.config.model, "a" * 64, 1),
            )
            kwargs.setdefault("local_expected_endpoint", self.config.endpoint)
            kwargs.setdefault("authorize_send", lambda: True)
        return super().inspect(*args, **kwargs)


class DisabledAITransportTests(unittest.TestCase):
    # OpenAI-Codex_SourceCode02: Prepared data remains readable without a real send.
    def test_default_chat_is_blocked_without_opening_transport(self):
        from shadowplayer_worker.providers import AI_ASSIST_AVAILABLE

        self.assertIs(AI_ASSIST_AVAILABLE, False)
        providers = ("deepseek", "anthropic", "openai", "openrouter", "moonshot",
                     "ollama_cloud", "ollama_local", "custom")
        for provider in providers:
            with self.subTest(provider=provider):
                mode, endpoint = PROVIDER_DEFAULTS[provider]
                config = ProviderConfig(
                    mode, endpoint, "offline:latest" if provider == "ollama_local" else "offline",
                    api_key="synthetic-offline-key" if mode == "cloud" else "", provider=provider,
                )
                transport, verifier = Mock(), Mock()
                authorize, preflight = Mock(return_value=True), Mock(return_value=True)
                with patch("shadowplayer_worker.providers.ai_assist.build_opener",
                           return_value=Mock(open=transport)):
                    client = _MultimodalClient(config, local_verifier=verifier)
                context = {"dx": 0, "dy": 1}
                prepared = client.prepare_request(None, context)
                self.assertFalse(prepared.preview()["image_sent"])
                with self.assertRaisesRegex(ProviderError, "AI assist is not available"):
                    client.inspect(
                        None, context, confirmed=True, prepared_request=prepared,
                        authorize_send=authorize, preflight_is_current=preflight,
                        local_expected_identity=LocalModelIdentity(config.model, "a" * 64, 1),
                        local_expected_endpoint=endpoint,
                    )
                verifier.verify_model.assert_not_called()
                transport.assert_not_called()
                preflight.assert_not_called()
                authorize.assert_not_called()


class ModelSelectionTests(unittest.TestCase):
    def test_defaults_and_explicit_models_never_fall_back(self):
        providers = ("deepseek", "anthropic", "openai", "openrouter", "moonshot",
                     "ollama_cloud", "ollama_local", "custom")
        for provider in providers:
            with self.subTest(provider=provider):
                expected = "openrouter/free" if provider == "openrouter" else ""
                self.assertEqual(default_model_selection(provider), expected)
                display = model_selection_display(provider, expected)
                self.assertEqual(model_selection_value(provider, display), expected)
                self.assertEqual(model_selection_value(provider, ""), "")
                self.assertEqual(model_selection_value(provider, "vendor/manual"), "vendor/manual")
                mode, endpoint = provider_defaults(provider)
                key = "offline-test-key" if mode == "cloud" else ""
                transport = Mock()
                with self.assertRaises(ProviderError):
                    MultimodalClient(ProviderConfig(mode, endpoint, "", key, provider), transport)
                transport.assert_not_called()
                model = expected or "vendor/manual"
                config = ProviderConfig(mode, endpoint, model, key, provider)
                client = MultimodalClient(config, transport)
                prepared = client.prepare_request(None, {"dx": 0, "dy": 1})
                self.assertEqual(json.loads(prepared.body)["model"], model)
                transport.assert_not_called()
                manual = ProviderConfig(mode, endpoint, "vendor/manual", key, provider)
                prepared = MultimodalClient(manual, transport).prepare_request(None, {"dx": 0, "dy": 1})
                self.assertEqual(json.loads(prepared.body)["model"], "vendor/manual")
                transport.assert_not_called()

    def test_text_signal_prompt_uses_numeric_direction_contract_without_sending(self):
        # OpenAI-Codex
        mode, endpoint = provider_defaults("openrouter")
        model = default_model_selection("openrouter")
        transport = Mock()
        client = MultimodalClient(
            ProviderConfig(
                mode, endpoint, model, "offline-test-key",
                provider="openrouter", modality="text",
            ),
            transport,
        )
        context = {"dx": 12.5, "dy": 7}
        prepared = client.prepare_request(None, context)
        body = json.loads(prepared.body)
        self.assertEqual(prepared.model, "openrouter/free")
        self.assertEqual(body["model"], "openrouter/free")
        self.assertEqual(body["provider"], {"require_parameters": True})
        self.assertEqual(
            body["response_format"],
            {
                "type": "json_schema",
                "json_schema": {
                    "name": "shadowplayer_signal_review",
                    "strict": True,
                    "schema": {
                        "type": "object",
                        "properties": {
                            "suggestion": {
                                "type": "object",
                                "properties": {
                                    "action": {
                                        "type": "string",
                                        "enum": ["left", "stay", "right", "unknown"],
                                    },
                                    "reason": {
                                        "type": "string",
                                    },
                                    "confidence": {
                                        "type": "number",
                                    },
                                },
                                "required": ["action", "reason", "confidence"],
                                "additionalProperties": False,
                            },
                        },
                        "required": ["suggestion"],
                        "additionalProperties": False,
                    },
                },
            },
        )
        self.assertEqual(prepared.context_json, '{"dx":12.5,"dy":7.0}')
        self.assertEqual(prepared.image_bytes, 0)
        self.assertEqual(
            body["messages"][1]["content"],
            "Current bounded observation JSON: " + prepared.context_json,
        )
        prompt = body["messages"][0]["content"]
        for required in (
                "dx = signal_x minus paddle_x in pixels",
                "positive dx means the signal is to the right of the paddle",
                "dy = max(0, paddle_y minus signal_y) in pixels",
                "align the paddle horizontally with the signal",
                "from the paddle's perspective",
                "Use unknown when data is missing or ambiguous",
                "Do not infer unseen speed",
                "exactly one top-level suggestion object",
                "Its action must be left, stay, right, or unknown",
                "Its reason must be a short non-empty string",
                "Its confidence must be a number from 0 to 1",
                "Do not include Markdown",
        ):
            with self.subTest(required=required):
                self.assertIn(required, prompt)
        self.assertNotIn("0.75", prompt)
        self.assertNotIn("expected action", prompt)
        self.assertNotIn("image_url", body)

        with self.assertRaises(ProviderError):
            client.prepare_request(None, context, purpose="historical_review")
        transport.assert_not_called()

        local_mode, local_endpoint = provider_defaults("ollama_local")
        local_transport = Mock()
        local_client = MultimodalClient(
            ProviderConfig(
                local_mode, local_endpoint, "offline-model", "",
                provider="ollama_local", modality="text",
            ),
            local_transport,
        )
        historical = local_client.prepare_request(None, context, purpose="historical_review")
        historical_body = json.loads(historical.body)
        self.assertEqual(historical.purpose, "historical_review")
        self.assertEqual(
            historical_body["messages"][0]["content"],
            _MultimodalClient.HISTORICAL_REVIEW_SYSTEM_PROMPT,
        )
        self.assertNotEqual(historical_body["messages"][0]["content"], prompt)
        self.assertTrue(
            historical_body["messages"][1]["content"].startswith("Historical Teach position JSON: ")
        )
        transport.assert_not_called()
        local_transport.assert_not_called()

    def test_openrouter_free_schema_is_limited_to_default_text_signal_review(self):
        mode, endpoint = provider_defaults("openrouter")
        free_model = default_model_selection("openrouter")
        configurations = (
            ProviderConfig(mode, endpoint, "manual-model", "offline-test-key",
                           provider="openrouter", modality="text"),
            ProviderConfig(mode, "https://example.invalid/v1/chat/completions",
                           free_model, "offline-test-key", provider="openrouter",
                           modality="text"),
            ProviderConfig("cloud", provider_defaults("openai")[1], "manual-model",
                           "offline-test-key", provider="openai", modality="text"),
        )
        for config in configurations:
            with self.subTest(provider=config.provider, model=config.model,
                              endpoint=config.endpoint):
                prepared = MultimodalClient(config, Mock()).prepare_request(
                    None, {"dx": 0, "dy": 0},
                )
                body = json.loads(prepared.body)
                self.assertNotIn("response_format", body)
                self.assertNotIn("provider", body)

        if Image is None:
            self.skipTest("Pillow is required for the existing synthetic PNG helper")
        vision_client = MultimodalClient(
            ProviderConfig(mode, endpoint, free_model, "offline-test-key",
                           provider="openrouter", modality="vision"),
            Mock(),
        )
        prepared_vision = vision_client.prepare_request(
            png(), {}, purpose="signal_review",
        )
        self.assertNotIn("response_format", json.loads(prepared_vision.body))
        prepared_scope = vision_client.prepare_request(
            png(), {}, purpose="scope_reading",
        )
        self.assertNotIn("response_format", json.loads(prepared_scope.body))

    def test_openrouter_free_mock_responses_remain_one_shot_and_review_gated(self):
        mode, endpoint = provider_defaults("openrouter")
        config = ProviderConfig(
            mode, endpoint, default_model_selection("openrouter"), "offline-test-key",
            provider="openrouter", modality="text",
        )
        context = {"dx": 0, "dy": 0}
        cases = (
            ({"action": "stay", "reason": "The horizontal positions match.",
              "confidence": 0}, None, 0),
            ({"action": "unknown", "reason": "The observation is unclear.",
              "confidence": .95}, None, .95),
            ({"action": "right", "reason": "The signal is to the right.",
              "confidence": .95}, "right", .95),
        )
        for suggestion, expected_action, expected_confidence in cases:
            with self.subTest(action=suggestion["action"],
                              confidence=suggestion["confidence"]):
                transport = Mock(return_value=FakeResponse(envelope({"suggestion": suggestion})))
                client = MultimodalClient(config, transport)
                prepared = client.prepare_request(None, context)
                result = client.inspect(
                    None, context, confirmed=True, prepared_request=prepared,
                )
                self.assertEqual(prepared.context_json, '{"dx":0.0,"dy":0.0}')
                self.assertEqual(result.suggestion.action, expected_action)
                self.assertEqual(result.suggestion.confidence, expected_confidence)
                self.assertEqual(transport.call_args.args[0].data, prepared.body)
                transport.assert_called_once()

        vectors = ((-100.0, "left", -1), (0.0, "stay", 0), (100.0, "right", 1))
        for dx, action, expected_integer in vectors:
            with self.subTest(dx=dx, action=action):
                vector_context = {"dx": dx, "dy": 60.0}
                suggestion = {
                    "action": action,
                    "reason": "The signal position supports this direction.",
                    "confidence": .95,
                }
                transport = Mock(return_value=FakeResponse(envelope({"suggestion": suggestion})))
                client = MultimodalClient(config, transport)
                prepared = client.prepare_request(None, vector_context)
                result = client.inspect(
                    None, vector_context, confirmed=True, prepared_request=prepared,
                )
                mapped_action = ALLOWED_ACTIONS[result.suggestion.action]
                self.assertEqual(type(mapped_action), int)
                self.assertEqual(mapped_action, expected_integer)
                self.assertEqual(prepared.context_json, f'{{"dx":{dx},"dy":60.0}}')
                transport.assert_called_once()

        invalid_responses = (
            b'{"choices":[',
            json.dumps({
                "choices": [{
                    "finish_reason": "length",
                    "message": {"content": json.dumps({"suggestion": {
                        "action": "stay", "reason": "The positions match.",
                        "confidence": .95,
                    }})},
                }],
            }).encode("utf-8"),
            envelope({"suggestion": {
                "action": "stay", "reason": "   ", "confidence": .95,
            }}),
            envelope({"suggestion": {
                "action": "stay", "reason": "The positions match.", "confidence": 1.1,
            }}),
        )
        for raw in invalid_responses:
            with self.subTest(response_prefix=raw[:20]):
                transport = Mock(return_value=FakeResponse(raw))
                client = MultimodalClient(config, transport)
                prepared = client.prepare_request(None, context)
                with self.assertRaises(ProviderError):
                    client.inspect(
                        None, context, confirmed=True, prepared_request=prepared,
                    )
                transport.assert_called_once()

    def test_local_client_defaults_to_production_metadata_verifier(self):
        config = ProviderConfig("local", PROVIDER_DEFAULTS["ollama_local"][1],
                                "llava:7b", provider="ollama_local")
        client = _MultimodalClient(config, Mock())
        self.assertIsInstance(client._local_verifier, OllamaLocalClient)

    def test_metadata_check_precedes_the_one_shot_chat_gate(self):
        events = []

        class Verifier:
            def verify_model(self, endpoint, model, modality, *, expected_identity=None, is_current=None):
                events.append("metadata")
                self.assert_current = is_current
                if is_current is not None and is_current() is not True:
                    raise OllamaLocalError("The local model check became outdated. No model request was sent.")

        config = ProviderConfig("local", PROVIDER_DEFAULTS["ollama_local"][1],
                                "llava:7b", provider="ollama_local")
        response = {"message": {"role": "assistant", "content": json.dumps({
            "suggestion": {"action": "stay", "reason": "Synthetic local response.", "confidence": .9},
        })}}
        transport = Mock(return_value=FakeResponse(json.dumps(response).encode()))
        client = _MultimodalClient(config, transport, local_verifier=Verifier())
        image = None
        context = {"dx": 0, "dy": 1}
        prepared = client.prepare_request(image, context)
        result = client.inspect(
            image, context, confirmed=True, prepared_request=prepared,
            preflight_is_current=lambda: True,
            local_expected_identity=LocalModelIdentity("llava:7b", "a" * 64, 1),
            local_expected_endpoint=config.endpoint,
            authorize_send=lambda: events.append("gate") or True,
        )
        self.assertEqual(events, ["metadata", "gate"])
        self.assertEqual(result.suggestion.action, "stay")
        self.assertEqual(transport.call_count, 1)
        request = transport.call_args.args[0]
        self.assertEqual(request.data, prepared.body)

    def test_local_ollama_general_purposes_accept_exact_and_legacy_model_fields(self):
        suggestion = {"suggestion": {
            "action": "stay", "reason": "Synthetic bounded response.", "confidence": .9,
        }}
        cases = (
            ("signal_review", "text", None, {"dx": 0, "dy": 1}, suggestion),
            ("signal_review", "text", "llava:7b", {"dx": 0, "dy": 1}, suggestion),
            ("scope_reading", "vision", None, {}, {"text": [], "events": []}),
            ("scope_reading", "vision", "llava:7b", {}, {"text": [], "events": []}),
        )
        for purpose, modality, response_model, context, content in cases:
            with self.subTest(purpose=purpose, response_model=response_model):
                config = ProviderConfig(
                    "local", PROVIDER_DEFAULTS["ollama_local"][1], "llava:7b",
                    provider="ollama_local", modality=modality,
                )
                response = {"message": {"role": "assistant", "content": json.dumps(content)}}
                if response_model is not None:
                    response["model"] = response_model
                transport = Mock(return_value=FakeResponse(json.dumps(response).encode("utf-8")))
                client = MultimodalClient(config, transport)
                image = png() if modality == "vision" else None
                prepared = client.prepare_request(image, context, purpose=purpose)
                result = client.inspect(
                    image, context, confirmed=True, prepared_request=prepared, purpose=purpose,
                )
                self.assertEqual(result.modality, "scope_reading" if purpose == "scope_reading" else modality)
                transport.assert_called_once()

    def test_local_ollama_general_purposes_reject_bad_identity_and_nested_remote_markers(self):
        suggestion = {"suggestion": {
            "action": "stay", "reason": "Synthetic bounded response.", "confidence": .9,
        }}
        invalid_fields = (
            {"model": "different:7b"},
            {"model": None},
            {"model": 7},
            {"metadata": {"Remote-Host": "synthetic-private-host"}},
        )
        cases = (
            ("signal_review", "text", {"dx": 0, "dy": 1}, None),
            ("scope_reading", "vision", {}, png()),
        )
        for purpose, modality, context, image in cases:
            for invalid in invalid_fields:
                with self.subTest(purpose=purpose, invalid=invalid):
                    config = ProviderConfig(
                        "local", PROVIDER_DEFAULTS["ollama_local"][1], "llava:7b",
                        provider="ollama_local", modality=modality,
                    )
                    response = {"model": "llava:7b", "message": {
                        "role": "assistant", "content": json.dumps(
                            suggestion if purpose == "signal_review" else {"text": [], "events": []},
                        ),
                    }}
                    response.update(invalid)
                    transport = Mock(return_value=FakeResponse(json.dumps(response).encode("utf-8")))
                    client = MultimodalClient(config, transport)
                    prepared = client.prepare_request(image, context, purpose=purpose)
                    with self.assertRaisesRegex(
                            ProviderError, "The selected local model response could not be verified") as raised:
                        client.inspect(
                            image, context, confirmed=True, prepared_request=prepared, purpose=purpose,
                        )
                    self.assertNotIn("different:7b", str(raised.exception))
                    self.assertNotIn("synthetic-private-host", str(raised.exception))
                    transport.assert_called_once()

    # OpenAI-Codex_SourceCode05
    def test_historical_local_review_still_requires_exact_response_model(self):
        config = ProviderConfig(
            "local", PROVIDER_DEFAULTS["ollama_local"][1], "llava:7b",
            provider="ollama_local", modality="text",
        )
        content = {"suggestion": {
            "action": "unknown", "reason": "Synthetic response needs review.", "confidence": .8,
        }}
        context = {"dx": 0, "dy": 1}
        cases = (
            ({}, False),
            ({"model": None}, False),
            ({"model": "different:7b"}, False),
            ({"model": "llava:7b"}, True),
        )
        for identity_fields, accepted in cases:
            with self.subTest(identity_fields=identity_fields):
                response = {
                    **identity_fields,
                    "message": {"role": "assistant", "content": json.dumps(content)},
                }
                transport = Mock(return_value=FakeResponse(json.dumps(response).encode("utf-8")))
                client = MultimodalClient(config, transport)
                prepared = client.prepare_request(None, context, purpose="historical_review")
                if accepted:
                    result = client.inspect(
                        None, context, confirmed=True, prepared_request=prepared,
                        purpose="historical_review",
                    )
                    self.assertIsNotNone(result.suggestion)
                    self.assertIsNone(result.suggestion.action)
                    self.assertEqual(
                        result.suggestion.reason, content["suggestion"]["reason"],
                    )
                    self.assertEqual(result.suggestion.confidence, .8)
                else:
                    with self.assertRaises(HistoricalReviewFailure) as raised:
                        client.inspect(
                            None, context, confirmed=True, prepared_request=prepared,
                            purpose="historical_review",
                        )
                    self.assertIs(
                        raised.exception.code, HistoricalReviewFailureCode.RESPONSE_UNVERIFIED,
                    )
                    self.assertNotIn("different:7b", str(raised.exception))
                transport.assert_called_once()

    def test_ollama_cloud_response_identity_is_not_checked_as_local(self):
        config = ProviderConfig(
            "cloud", PROVIDER_DEFAULTS["ollama_cloud"][1], "chosen-cloud-model", "offline-test-key",
            provider="ollama_cloud", modality="text",
        )
        response = {
            "model": "provider-reported-cloud-model",
            "message": {"role": "assistant", "content": json.dumps({"suggestion": {
                "action": "stay", "reason": "Synthetic cloud response.", "confidence": .9,
            }})},
        }
        transport = Mock(return_value=FakeResponse(json.dumps(response).encode("utf-8")))
        client = MultimodalClient(config, transport)
        result = client.inspect(None, {"dx": 0, "dy": 1}, confirmed=True)
        self.assertEqual(result.suggestion.action, "stay")
        transport.assert_called_once()

    def test_local_metadata_failure_or_stale_scope_never_consumes_send_gate(self):
        config = ProviderConfig("local", PROVIDER_DEFAULTS["ollama_local"][1],
                                "llava:7b", provider="ollama_local")
        image = None
        context = {"dx": 0, "dy": 1}
        for verifier, current in (
            (FakeLocalModelVerifier(OllamaLocalError("The model is not installed.")), lambda: True),
            (FakeLocalModelVerifier(), lambda: False),
        ):
            with self.subTest(verifier=type(verifier).__name__, current=current()):
                transport = Mock()
                gate = Mock(return_value=True)
                client = _MultimodalClient(config, transport, local_verifier=verifier)
                prepared = client.prepare_request(image, context)
                with self.assertRaises((ProviderError, PermissionError)):
                    client.inspect(
                        image, context, confirmed=True, prepared_request=prepared,
                        local_expected_identity=LocalModelIdentity("llava:7b", "a" * 64, 1),
                        local_expected_endpoint=config.endpoint,
                        preflight_is_current=current, authorize_send=gate,
                    )
                gate.assert_not_called()
                transport.assert_not_called()

    def test_local_request_requires_current_scope_identity_and_post_metadata_gate(self):
        config = ProviderConfig("local", PROVIDER_DEFAULTS["ollama_local"][1],
                                "llava:7b", provider="ollama_local")
        image = None
        context = {"dx": 0, "dy": 1}
        identity = LocalModelIdentity("llava:7b", "a" * 64, 1024)
        verifier = FakeLocalModelVerifier()
        transport = Mock()
        client = _MultimodalClient(config, transport, local_verifier=verifier)
        prepared = client.prepare_request(image, context)
        with self.assertRaises(ProviderError):
            client.inspect(image, context, confirmed=True, prepared_request=prepared,
                           authorize_send=Mock(return_value=True))
        with self.assertRaises(ProviderError):
            client.inspect(image, context, confirmed=True, prepared_request=prepared,
                           preflight_is_current=lambda: True,
                           local_expected_identity=identity,
                           authorize_send=Mock(return_value=True))
        self.assertEqual(verifier.calls, [])
        self.assertEqual(transport.call_count, 0)

        events = []
        with self.assertRaises(PermissionError):
            client.inspect(
                image, context, confirmed=True, prepared_request=prepared,
                preflight_is_current=lambda: False,
                local_expected_identity=identity,
                local_expected_endpoint=config.endpoint,
                authorize_send=lambda: events.append("gate") or True,
            )
        self.assertEqual(events, [])
        self.assertEqual(verifier.calls, [])

        response = FakeResponse(json.dumps({
            "message": {"role": "assistant", "content": json.dumps({"text": [], "events": []})},
        }).encode())
        transport.return_value = response
        with self.assertRaises(PermissionError):
            client.inspect(
                image, context, confirmed=True, prepared_request=prepared,
                preflight_is_current=lambda: True,
                local_expected_identity=identity,
                local_expected_endpoint=config.endpoint,
                authorize_send=lambda: events.append("gate") or False,
            )
        self.assertEqual([entry[0] for entry in verifier.calls], [config.endpoint])
        self.assertEqual(events, ["gate"])
        transport.assert_not_called()


@unittest.skipIf(Image is None, "Image checks require Pillow")
class ProviderTests(unittest.TestCase):
    def test_explicit_models_in_text_and_vision_do_not_retry_on_failure(self):
        for provider in ("openrouter", "ollama_cloud", "ollama_local"):
            mode, endpoint = provider_defaults(provider)
            key = "offline-test-key" if mode == "cloud" else ""
            for modality in ("text", "vision"):
                for model in ((default_model_selection(provider), "vendor/manual")
                              if provider == "openrouter" else ("vendor/manual",)):
                    with self.subTest(provider=provider, modality=modality, model=model):
                        transport = Mock(side_effect=RuntimeError("synthetic failure"))
                        client = MultimodalClient(ProviderConfig(
                            mode, endpoint, model, key, provider, modality,
                        ), transport)
                        image = png() if modality == "vision" else None
                        prepared = client.prepare_request(image, {"dx": 0, "dy": 1})
                        with self.assertRaises(RuntimeError):
                            client.inspect(image, {"dx": 0, "dy": 1}, confirmed=True,
                                           prepared_request=prepared)
                        transport.assert_called_once()
                        request = transport.call_args.args[0]
                        self.assertEqual(json.loads(request.data)["model"], model)
                        self.assertEqual(request.full_url, endpoint)
                        self.assertEqual(request.data, prepared.body)

    def test_seven_provider_protocols_use_offline_fake_responses(self):
        suggestion = {"suggestion": {
            "action": "right", "reason": "The bounded signal offset is positive.", "confidence": .9,
        }}
        vision_cases = {
            "anthropic": ("cloud", "vision"),
            "openai": ("cloud", "vision"),
            "openrouter": ("cloud", "vision"),
            "moonshot": ("cloud", "vision"),
            "ollama_cloud": ("cloud", "vision"),
            "ollama_local": ("local", "vision"),
        }
        cases = {"deepseek": ("cloud", "text"), **vision_cases}
        for provider, (mode, modality) in cases.items():
            with self.subTest(provider=provider):
                _default_mode, endpoint = provider_defaults(provider)
                key = "offline-test-key" if mode == "cloud" else ""
                model = "vision-model" if modality == "vision" else "text-model"
                if provider == "ollama_local":
                    model = "llava:7b"
                config = ProviderConfig(
                    mode, endpoint, model, key, provider=provider, modality=modality,
                )
                if provider == "anthropic":
                    response_body = {"content": [{"type": "text", "text": json.dumps(suggestion)}]}
                elif provider in ("ollama_cloud", "ollama_local"):
                    response_body = {"message": {"role": "assistant", "content": json.dumps(suggestion)}}
                else:
                    response_body = {"choices": [{"message": {"content": json.dumps(suggestion)}}]}
                transport = Mock(return_value=FakeResponse(json.dumps(response_body).encode("utf-8")))
                image = png() if modality == "vision" else None
                client = MultimodalClient(config, transport)
                context = {"dx": 14.125, "dy": 72.0625}
                prepared = client.prepare_request(image, context)
                preview = prepared.preview()
                result = client.inspect(
                    image, context, confirmed=True, prepared_request=prepared,
                )
                request = transport.call_args.args[0]
                body = json.loads(request.data)
                self.assertEqual(request.full_url, endpoint)
                self.assertEqual(request.data, prepared.body)
                self.assertEqual(len(request.data), preview["body_bytes"])
                self.assertEqual(hashlib.sha256(request.data).hexdigest(), preview["body_sha256"])
                self.assertEqual(preview["context_json"], '{"dx":14.125,"dy":72.0625}')
                self.assertEqual(preview["endpoint"], endpoint)
                self.assertEqual(preview["model"], model)
                self.assertEqual(body["model"], model)
                self.assertEqual(result.suggestion.action, "right")
                self.assertEqual(result.modality, modality)
                header_names = {name.casefold(): value for name, value in request.header_items()}
                if mode == "cloud":
                    if provider == "anthropic":
                        self.assertEqual(header_names["x-api-key"], key)
                        self.assertEqual(header_names["anthropic-version"], "2023-06-01")
                    else:
                        self.assertEqual(header_names["authorization"], "Bearer " + key)
                    self.assertNotIn(key.encode("ascii"), request.data)
                if provider == "anthropic":
                    self.assertIn("system", body)
                    self.assertEqual(body["max_tokens"], 1200)
                    self.assertNotIn("temperature", body)
                    self.assertEqual(body["messages"][0]["role"], "user")
                    self.assertEqual(body["messages"][0]["content"][1]["type"], "image")
                    self.assertEqual(body["messages"][0]["content"][1]["source"]["media_type"], "image/png")
                elif provider in ("ollama_cloud", "ollama_local"):
                    self.assertIs(body["stream"], False)
                    self.assertEqual(body.get("format"), "json" if provider == "ollama_local" else None)
                    self.assertEqual(bool(body["messages"][1].get("images")), modality == "vision")
                elif provider in ("openai", "moonshot"):
                    self.assertEqual(body["max_completion_tokens"], 1200)
                    self.assertNotIn("max_tokens", body)
                    self.assertNotIn("temperature", body)
                    if modality == "vision":
                        self.assertIn("data:image/png;base64,", body["messages"][1]["content"][1]["image_url"]["url"])
                elif modality == "vision":
                    self.assertEqual(body["max_tokens"], 1200)
                    self.assertNotIn("temperature", body)
                    self.assertIn("data:image/png;base64,", body["messages"][1]["content"][1]["image_url"]["url"])
                else:
                    self.assertIsInstance(body["messages"][1]["content"], str)
                    self.assertNotIn(b"data:image", request.data)
                    self.assertNotIn(b"image_url", request.data)
                    self.assertNotIn(b'"images"', request.data)

    def test_general_scope_reading_accepts_bounded_masks_without_signal_context_or_actions(self):
        vision_response = {"text": [], "events": []}
        transport = Mock(return_value=FakeResponse(json.dumps({
            "message": {"content": json.dumps(vision_response)}, "done": True,
        }).encode()))
        config = ProviderConfig(
            "local", "http://127.0.0.1:11434/api/chat", "llava:7b",
            provider="ollama_local", modality="vision",
        )
        result = MultimodalClient(config, transport).inspect(
            png((800, 600)), {}, confirmed=True, purpose="scope_reading",
        )
        request = json.loads(transport.call_args.args[0].data)
        self.assertIn("already-masked image region", request["messages"][0]["content"])
        self.assertEqual(result.suggestion, None)
        self.assertEqual(result.modality, "scope_reading")
        self.assertNotIn("image_path", transport.call_args.args[0].data.decode("utf-8"))

        with self.assertRaisesRegex(ProviderError, "game or app metadata"):
            MultimodalClient(config, Mock()).inspect(
                png((800, 600)), {"dx": 1}, confirmed=True, purpose="scope_reading",
            )
        with self.assertRaisesRegex(ProviderError, "unsupported schema"):
            MultimodalClient(config, Mock(return_value=FakeResponse(json.dumps({
                "message": {"content": json.dumps({
                    "text": [], "events": [],
                    "suggestion": {"action": "left", "reason": "go", "confidence": .99},
                })}, "done": True,
            }).encode()))).inspect(
                png((800, 600)), {}, confirmed=True, purpose="scope_reading",
            )
        with self.assertRaisesRegex(ProviderError, "exact 480x300"):
            MultimodalClient(config, Mock()).inspect(
                png((800, 600)), {}, confirmed=True, purpose="signal_review",
            )

    def test_provider_protocols_reject_incomplete_refused_and_error_envelopes(self):
        providers = (
            "deepseek", "anthropic", "openai", "openrouter", "moonshot",
            "ollama_cloud", "ollama_local",
        )
        content = json.dumps({
            "suggestion": {"action": "left", "reason": "must not be adopted", "confidence": .99},
        })
        for provider in providers:
            mode = "local" if provider == "ollama_local" else "cloud"
            _default, endpoint = provider_defaults(provider)
            key = "offline-test-key" if mode == "cloud" else ""
            model = "llava:7b" if provider == "ollama_local" else "offline-model"
            config = ProviderConfig(mode, endpoint, model, key, provider=provider, modality="text")
            for marker in ("truncated", "refused", "common_error"):
                with self.subTest(provider=provider, marker=marker):
                    if marker == "common_error":
                        response = {"error": {"message": "secret provider detail"}}
                        expected_error = "provider reported an error"
                    elif provider == "anthropic":
                        response = {
                            "content": [{"type": "text", "text": content}],
                            "stop_reason": "max_tokens" if marker == "truncated" else "refusal",
                        }
                        expected_error = "incomplete or refused"
                    elif provider in ("ollama_cloud", "ollama_local"):
                        response = {
                            "message": {"content": content},
                            "done": marker == "refused",
                            "done_reason": "length" if marker == "truncated" else "content_filter",
                        }
                        expected_error = "incomplete or refused"
                    else:
                        message = {"content": content}
                        if marker == "refused":
                            message["refusal"] = "secret refusal detail"
                        response = {
                            "choices": [{
                                "message": message,
                                "finish_reason": "length" if marker == "truncated" else "stop",
                            }],
                        }
                        expected_error = "incomplete or refused"
                    transport = Mock(return_value=FakeResponse(json.dumps(response).encode("utf-8")))
                    with self.assertRaisesRegex(ProviderError, expected_error) as caught:
                        MultimodalClient(config, transport).inspect(
                            None, {"dx": 0, "dy": 1}, confirmed=True,
                        )
                    self.assertNotIn("private reason", str(caught.exception))
                    self.assertNotIn("secret", str(caught.exception))
                    self.assertNotIn("must not be adopted", str(caught.exception))
                    transport.assert_called_once()

    def test_provider_protocols_reject_non_assistant_roles(self):
        providers = (
            "deepseek", "anthropic", "openai", "openrouter", "moonshot",
            "ollama_cloud", "ollama_local",
        )
        content = json.dumps({
            "suggestion": {"action": "left", "reason": "Visible marker is left.", "confidence": .95},
        })
        for provider in providers:
            mode = "local" if provider == "ollama_local" else "cloud"
            _default, endpoint = provider_defaults(provider)
            config = ProviderConfig(
                mode, endpoint, "offline-model", "offline-test-key" if mode == "cloud" else "",
                provider=provider, modality="text",
            )
            if provider == "anthropic":
                response = {"content": [{"type": "text", "text": content}], "role": "user"}
            elif provider in ("ollama_cloud", "ollama_local"):
                response = {"message": {"role": "user", "content": content}}
            else:
                response = {"choices": [{"message": {"role": "user", "content": content}}]}
            transport = Mock(return_value=FakeResponse(json.dumps(response).encode("utf-8")))
            with self.subTest(provider=provider), self.assertRaisesRegex(
                    ProviderError, "incomplete or refused"):
                MultimodalClient(config, transport).inspect(
                    None, {"dx": 0, "dy": 1}, confirmed=True,
                )
            transport.assert_called_once()

    def test_provider_protocols_accept_omitted_role_and_status_fields(self):
        providers = (
            "deepseek", "anthropic", "openai", "openrouter", "moonshot",
            "ollama_cloud", "ollama_local",
        )
        content = json.dumps({
            "suggestion": {"action": "right", "reason": "Visible marker is right.", "confidence": .95},
        })
        for provider in providers:
            mode = "local" if provider == "ollama_local" else "cloud"
            _default, endpoint = provider_defaults(provider)
            config = ProviderConfig(
                mode, endpoint, "offline-model", "offline-test-key" if mode == "cloud" else "",
                provider=provider, modality="text",
            )
            if provider == "anthropic":
                response = {"content": [{"type": "text", "text": content}]}
            elif provider in ("ollama_cloud", "ollama_local"):
                response = {"message": {"content": content}}
            else:
                response = {"choices": [{"message": {"content": content}}]}
            transport = Mock(return_value=FakeResponse(json.dumps(response).encode("utf-8")))
            with self.subTest(provider=provider):
                result = MultimodalClient(config, transport).inspect(
                    None, {"dx": 0, "dy": 1}, confirmed=True,
                )
                self.assertEqual(result.suggestion.action, "right")
            transport.assert_called_once()

    def test_mixed_refusal_and_tool_use_content_is_rejected(self):
        providers = ("deepseek", "openai", "openrouter", "moonshot")
        content = json.dumps({
            "suggestion": {"action": "left", "reason": "Visible marker is left.", "confidence": .95},
        })
        for provider in providers:
            mode, endpoint = provider_defaults(provider)
            config = ProviderConfig(
                mode, endpoint, "offline-model", "offline-test-key", provider=provider, modality="text",
            )
            response = {"choices": [{"message": {"content": [
                {"type": "text", "text": content},
                {"type": "refusal", "refusal": "private refusal detail"},
            ]}}]}
            transport = Mock(return_value=FakeResponse(json.dumps(response).encode("utf-8")))
            with self.subTest(provider=provider):
                with self.assertRaisesRegex(ProviderError, "incomplete or refused") as caught:
                    MultimodalClient(config, transport).inspect(
                        None, {"dx": 0, "dy": 1}, confirmed=True,
                    )
                self.assertNotIn("private refusal detail", str(caught.exception))
            transport.assert_called_once()

        anthropic = ProviderConfig(
            "cloud", provider_defaults("anthropic")[1], "offline-model", "offline-test-key",
            provider="anthropic", modality="text",
        )
        for block in (
            {"type": "tool_use", "id": "toolu_private", "name": "hidden", "input": {}},
            {"type": "refusal", "refusal": "private refusal detail"},
        ):
            response = {
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": content}, block],
            }
            transport = Mock(return_value=FakeResponse(json.dumps(response).encode("utf-8")))
            with self.subTest(provider="anthropic", block_type=block["type"]):
                with self.assertRaisesRegex(ProviderError, "incomplete or refused") as caught:
                    MultimodalClient(anthropic, transport).inspect(
                        None, {"dx": 0, "dy": 1}, confirmed=True,
                    )
                self.assertNotIn("private refusal detail", str(caught.exception))
                self.assertNotIn("toolu_private", str(caught.exception))
            transport.assert_called_once()

        for provider in ("ollama_cloud", "ollama_local"):
            mode, endpoint = provider_defaults(provider)
            config = ProviderConfig(
                mode, endpoint, "offline-model", "offline-test-key" if mode == "cloud" else "",
                provider=provider, modality="text",
            )
            for marker in ("tool_calls", "refusal"):
                message = {"role": "assistant", "content": content}
                if marker == "tool_calls":
                    message[marker] = [{"function": {"name": "private_tool", "arguments": "{}"}}]
                else:
                    message[marker] = "private refusal detail"
                response = {"message": message, "done": True, "done_reason": "stop"}
                transport = Mock(return_value=FakeResponse(json.dumps(response).encode("utf-8")))
                with self.subTest(provider=provider, marker=marker):
                    with self.assertRaisesRegex(ProviderError, "incomplete or refused") as caught:
                        MultimodalClient(config, transport).inspect(
                            None, {"dx": 0, "dy": 1}, confirmed=True,
                        )
                    self.assertNotIn("private refusal detail", str(caught.exception))
                    self.assertNotIn("private_tool", str(caught.exception))
                transport.assert_called_once()

    def test_anthropic_thinking_blocks_are_ignored_when_text_is_valid(self):
        provider = "anthropic"
        mode, endpoint = provider_defaults(provider)
        config = ProviderConfig(
            mode, endpoint, "offline-model", "offline-test-key", provider=provider, modality="text",
        )
        content = json.dumps({
            "suggestion": {"action": "stay", "reason": "The bounded signal is centered.", "confidence": .9},
        })
        response = {
            "stop_reason": "end_turn",
            "content": [
                {"type": "thinking", "thinking": "private hidden reasoning"},
                {"type": "text", "text": content},
            ],
        }
        transport = Mock(return_value=FakeResponse(json.dumps(response).encode("utf-8")))
        result = MultimodalClient(config, transport).inspect(
            None, {"dx": 0, "dy": 1}, confirmed=True,
        )
        self.assertEqual(result.suggestion.action, "stay")
        self.assertNotIn("private hidden reasoning", result.suggestion.reason)
        transport.assert_called_once()

    def test_blank_and_malformed_unicode_suggestion_reasons_fail_closed(self):
        providers = (
            "deepseek", "anthropic", "openai", "openrouter", "moonshot",
            "ollama_cloud", "ollama_local",
        )
        blank_content = json.dumps({
            "suggestion": {"action": "left", "reason": " \n\t ", "confidence": .95},
        })
        for provider in providers:
            mode = "local" if provider == "ollama_local" else "cloud"
            _default, endpoint = provider_defaults(provider)
            config = ProviderConfig(
                mode, endpoint, "offline-model", "offline-test-key" if mode == "cloud" else "",
                provider=provider, modality="text",
            )
            if provider == "anthropic":
                response = {"content": [{"type": "text", "text": blank_content}]}
            elif provider in ("ollama_cloud", "ollama_local"):
                response = {"message": {"content": blank_content}}
            else:
                response = {"choices": [{"message": {"content": blank_content}}]}
            transport = Mock(return_value=FakeResponse(json.dumps(response).encode("utf-8")))
            with self.subTest(provider=provider), self.assertRaisesRegex(
                    ProviderError, "invalid action suggestion"):
                MultimodalClient(config, transport).inspect(
                    None, {"dx": 0, "dy": 1}, confirmed=True,
                )
            transport.assert_called_once()

        from shadowplayer_worker.providers.ai_assist import _parse_content

        malformed_values = (
            json.dumps({"suggestion": {
                "action": "left", "reason": "Invalid " + chr(0xD800), "confidence": .95,
            }}),
            '{"suggestion":{"action":"left","reason":"Invalid ' + chr(0xD800) + '","confidence":0.95}}',
        )
        for index, malformed in enumerate(malformed_values):
            with self.subTest(case=index), self.assertRaises(ProviderError):
                _parse_content(malformed, "text")

        invalid_unicode = chr(0xD800)
        bad_fields = (
            ("recognized text", {"text": [{
                "text": invalid_unicode, "language": "en", "confidence": .9,
                "bounds": [0.1, 0.1, 0.2, 0.2],
            }], "events": []}),
            ("language", {"text": [{
                "text": "Visible marker", "language": invalid_unicode, "confidence": .9,
                "bounds": [0.1, 0.1, 0.2, 0.2],
            }], "events": []}),
            ("numeric value", {"text": [{
                "text": "3/5", "language": "en", "confidence": .9,
                "bounds": [0.1, 0.1, 0.2, 0.2], "value": invalid_unicode,
            }], "events": []}),
            ("event name", {"text": [], "events": [{
                "name": invalid_unicode, "meaning": "A visible alert.", "confidence": .9,
                "bounds": [0.1, 0.1, 0.2, 0.2], "order": 0,
            }]}),
            ("event meaning", {"text": [], "events": [{
                "name": "alert", "meaning": invalid_unicode, "confidence": .9,
                "bounds": [0.1, 0.1, 0.2, 0.2], "order": 0,
            }]}),
        )
        for field, payload in bad_fields:
            with self.subTest(field=field), self.assertRaises(ProviderError):
                _parse_content(json.dumps(payload), "vision")

        valid = _parse_content(json.dumps({
            "text": [{
                "text": "生命 🎮", "language": "zh-Hant", "confidence": .95,
                "bounds": [0.1, 0.1, 0.2, 0.2], "value": "3/5",
            }],
            "events": [{
                "name": "提示 🟢", "meaning": "顯示倒數 3 秒。", "confidence": .9,
                "bounds": [0.2, 0.2, 0.3, 0.2], "order": 0,
            }],
            "suggestion": {"action": "unknown", "reason": "位置不明 🤔", "confidence": .95},
        }, ensure_ascii=False), "vision")
        self.assertEqual(valid.text[0].text, "生命 🎮")
        self.assertEqual(valid.text[0].value, "3/5")
        self.assertEqual(valid.events[0].name, "提示 🟢")
        self.assertEqual(valid.suggestion.reason, "位置不明 🤔")
        self.assertIsNone(valid.suggestion.action)

    def test_text_mode_omits_image_and_rejects_visual_claims(self):
        transport = Mock(return_value=FakeResponse(envelope({
            "suggestion": {"action": "stay", "reason": "Numeric offset is zero.", "confidence": .88},
        })))
        config = ProviderConfig(
            "cloud", "https://api.openai.com/v1/chat/completions", "text-model", "offline-test-key",
            provider="openai", modality="text",
        )
        result = MultimodalClient(config, transport).inspect(None, {"dx": 0, "dy": 20}, confirmed=True)
        body = transport.call_args.args[0].data
        self.assertNotIn(b"data:image", body)
        self.assertNotIn(b"image_url", body)
        self.assertIn(b"numeric Signal Catch observation", body)
        self.assertEqual(result.text, ())
        self.assertEqual(result.events, ())
        self.assertEqual(result.modality, "text")
        self.assertIsNone(payload_preview(None, {"dx": 0, "dy": 20}, "text")["image_sha256"])
        with self.assertRaises(ProviderError):
            MultimodalClient(config, Mock()).inspect(png(), {"dx": 0}, confirmed=True)
        with self.assertRaises(ProviderError):
            MultimodalClient(config, Mock()).inspect(None, {"event": "tracking"}, confirmed=True)
        with self.assertRaises(ProviderError):
            MultimodalClient(config, Mock(return_value=FakeResponse(envelope({"text": [], "events": []})))).inspect(
                None, {}, confirmed=True,
            )

    def test_provider_defaults_vision_gates_and_ollama_cloud_markers(self):
        self.assertEqual(PROVIDER_DEFAULTS["deepseek"], ("cloud", "https://api.deepseek.com/chat/completions"))
        with self.assertRaisesRegex(ProviderError, "does not support image"):
            ProviderConfig(
                "cloud", "https://api.deepseek.com/chat/completions", "deepseek-chat",
                "offline-test-key", provider="deepseek", modality="vision",
            ).validate()
        for model in ("qwen3:8b-cloud", "gpt-oss:120b-cloud", "model:cloud"):
            with self.subTest(model=model), self.assertRaisesRegex(ProviderError, "(?i)cloud-tagged"):
                ProviderConfig(
                    "local", "http://127.0.0.1:11434/api/chat", model,
                    provider="ollama_local", modality="text",
                ).validate()
        ProviderConfig(
            "local", "http://127.0.0.1:11434/api/chat", "llava:7b",
            provider="ollama_local", modality="vision",
        ).validate()

    def test_deepseek_vision_requires_exact_user_selected_model(self):
        for model in ("deepseek-chat", "DeepSeek-Flash", "deepseek-flash:cloud"):
            with self.subTest(model=model), self.assertRaisesRegex(
                    ProviderError, "does not support image"):
                ProviderConfig(
                    "cloud", "https://api.deepseek.com/chat/completions", model,
                    "offline-synthetic-key", provider="deepseek", modality="vision",
                ).validate()
        text_config = ProviderConfig(
            "cloud", "https://api.deepseek.com/chat/completions", "deepseek-flash",
            "offline-synthetic-key", provider="deepseek", modality="text",
        )
        text_config.validate()
        transport = Mock(return_value=FakeResponse(envelope({"text": [], "events": []})))
        image = png()
        client = MultimodalClient(ProviderConfig(
            "cloud", "https://api.deepseek.com/chat/completions", "deepseek-flash",
            "offline-synthetic-key", provider="deepseek", modality="vision",
        ), transport)
        prepared = client.prepare_request(image, {"dx": -18.125, "dy": 91.0625})
        preview = prepared.preview()
        self.assertEqual(preview["provider"], "deepseek")
        self.assertEqual(preview["model"], "deepseek-flash")
        self.assertEqual(preview["image_size"], "480x300")
        self.assertEqual(preview["image_sha256"], hashlib.sha256(image).hexdigest())
        self.assertNotIn("offline-synthetic-key", repr(preview))
        self.assertNotIn(b"offline-synthetic-key", prepared.body)
        client.inspect(image, {"dx": -18.125, "dy": 91.0625}, confirmed=True,
                       prepared_request=prepared)
        self.assertEqual(transport.call_args.args[0].data, prepared.body)

    def test_local_custom_endpoints_reject_explicit_cloud_tags_only(self):
        for provider, endpoint in (
                ("ollama_local", "http://127.0.0.1:11434/api/chat"),
                ("custom", "http://127.0.0.1:11434/v1/chat/completions")):
            for model in (
                    "cloud:latest", "Cloud:Latest", "model:cloud", "model-CLOUD",
                    "model-cloud:latest", "ns/model-CLOUD:Latest",
                    "registry.example:5000/ns/model-cloud:latest",
                    "  qwen3:8b-cloud  "):
                with self.subTest(provider=provider, model=model), self.assertRaisesRegex(
                        ProviderError, "(?i)cloud-tagged"):
                    ProviderConfig("local", endpoint, model, provider=provider).validate()
            for model in (
                    "cloud", "mycloud:local", "cloud.example:5b", "local:cloudy",
                    "model-cloud:8b", "team-cloud/model:latest",
                    "registry-cloud:5000/team-cloud/model:latest"):
                with self.subTest(provider=provider, model=model):
                    ProviderConfig("local", endpoint, model, provider=provider).validate()

    def test_custom_local_keeps_rejecting_cloud_suffixes_with_multiple_colons(self):
        endpoint = "http://127.0.0.1:11434/v1/chat/completions"
        for model in ("model:variant:cloud", "model:variant:8b-cloud"):
            with self.subTest(model=model), self.assertRaisesRegex(
                    ProviderError, "(?i)cloud-tagged"):
                ProviderConfig("local", endpoint, model, provider="custom").validate()

    def test_bare_cloud_alias_is_form_only_on_local_endpoints(self):
        for provider, endpoint in (
                ("ollama_local", PROVIDER_DEFAULTS["ollama_local"][1]),
                ("custom", "http://127.0.0.1:11434/v1/chat/completions")):
            for model in ("cloud", "Cloud"):
                with self.subTest(provider=provider, model=model):
                    config = ProviderConfig("local", endpoint, model, provider=provider)
                    config.validate()
                    transport, verifier, authorize = Mock(), Mock(), Mock(return_value=True)
                    client = _MultimodalClient(config, transport, local_verifier=verifier)
                    with self.assertRaisesRegex(ProviderError, "(?i)cloud-tagged"):
                        client.prepare_request(None, {"dx": 0, "dy": 0})
                    with self.assertRaisesRegex(ProviderError, "(?i)cloud-tagged"):
                        client.inspect(None, {"dx": 0, "dy": 0}, confirmed=True,
                                       preflight_is_current=lambda: True, authorize_send=authorize,
                                       local_expected_identity=LocalModelIdentity(model, "a" * 64, 1024),
                                       local_expected_endpoint=endpoint)
                    transport.assert_not_called()
                    verifier.verify_model.assert_not_called()
                    authorize.assert_not_called()

    def test_explicit_ollama_cloud_configuration_still_accepts_cloud_names(self):
        endpoint = PROVIDER_DEFAULTS["ollama_cloud"][1]
        for model in ("cloud", "cloud:latest", "model-cloud:latest", "qwen3:8b-cloud"):
            with self.subTest(model=model):
                config = ProviderConfig("cloud", endpoint, model, "offline-test-key",
                                        provider="ollama_cloud")
                config.validate()
                prepared = _MultimodalClient(config, Mock()).prepare_request(
                    None, {"dx": 0, "dy": 0},
                )
                self.assertEqual(json.loads(prepared.body)["model"], model)

    def test_endpoint_url_boundaries_fail_closed_and_keep_valid_prefixes(self):
        invalid = (
            "http://127.0.0.1/v1/chat/completions?",
            "http://127.0.0.1/v1/chat/completions#",
            "http://127.0.0.1:/v1/chat/completions",
            "http://127.0.0.1/foo%broken/v1/chat/completions",
            "http://127.0.0.1/foo%2/v1/chat/completions",
            "http://127.0.0.1/foo\\bar/v1/chat/completions",
            "http://@127.0.0.1/v1/chat/completions",
            "http://:@127.0.0.1/v1/chat/completions",
        )
        for endpoint in invalid:
            with self.subTest(endpoint=endpoint), self.assertRaises(ProviderError):
                ProviderConfig("local", endpoint, "model", provider="custom").validate()
        for endpoint in (
                "http://[::1]:11434/foo%20cloud/v1/chat/completions",
                "http://127.0.0.1:8080/foo%20cloud/v1/chat/completions"):
            with self.subTest(endpoint=endpoint):
                ProviderConfig("local", endpoint, "model", provider="custom").validate()
        ProviderConfig(
            "cloud", "https://custom.example:443/foo%20cloud/v1/chat/completions",
            "model", "offline-synthetic-key", provider="custom",
        ).validate()
        unsafe = ("\x01", "\u202e", chr(0xD800), "\u2028", "\u2029")
        valid_local_endpoint = "http://127.0.0.1/v1/chat/completions"
        for character in unsafe:
            with self.subTest(character=repr(character)), self.assertRaises(ProviderError):
                ProviderConfig(
                    "local", valid_local_endpoint, "model" + character, provider="custom",
                ).validate()
            with self.subTest(endpoint_character=repr(character)), self.assertRaises(ProviderError):
                ProviderConfig(
                    "local", valid_local_endpoint + character, "model", provider="custom",
                ).validate()

    def test_loopback_model_request_and_multilingual_numeric_output(self):
        body = {
            "text": [{
                "text": "生命 3/5", "language": "zh-Hant", "confidence": 0.94,
                "bounds": [0.1, 0.2, 0.3, 0.1], "value": "3/5",
            }],
            "events": [{
                "name": "warning", "meaning": "A visible warning appeared.", "confidence": 0.88,
                "bounds": [0.2, 0.3, 0.2, 0.1], "order": 0,
            }],
            "suggestion": {"action": "left", "reason": "The next signal is left.", "confidence": 0.91},
        }
        transport = Mock(return_value=FakeResponse(envelope(body)))
        config = ProviderConfig(
            "local", "http://127.0.0.1:11434/v1/chat/completions", "vision-model",
            provider="custom", modality="vision",
        )
        result = MultimodalClient(config, transport).inspect(
            png(), {"dx": -12, "dy": 42, "event": "signal-falling"}, confirmed=True,
        )
        self.assertEqual(result.text[0].text, "生命 3/5")
        self.assertEqual(result.text[0].value, "3/5")
        self.assertEqual(result.events[0].name, "warning")
        self.assertEqual(result.suggestion.action, "left")
        request = transport.call_args.args[0]
        sent = json.loads(request.data)
        self.assertEqual(sent["model"], "vision-model")
        self.assertIn("data:image/png;base64,", sent["messages"][1]["content"][1]["image_url"]["url"])
        self.assertEqual(transport.call_args.kwargs["timeout"], 20)
        self.assertIsNone(request.get_header("Authorization"))

    def test_each_call_requires_explicit_confirmation_before_transport(self):
        transport = Mock()
        client = MultimodalClient(
            ProviderConfig("local", "http://127.0.0.1:11434/v1/chat/completions", "model"),
            transport,
        )
        with self.assertRaises(PermissionError):
            client.inspect(None, {"dx": 1}, confirmed=False)
        transport.assert_not_called()

    def test_revoked_scope_before_transport_sends_nothing(self):
        gate = OneShotSendGate()
        gate.arm(7)
        gate.revoke()
        transport = Mock()
        client = MultimodalClient(
            ProviderConfig("local", "http://127.0.0.1/v1/chat/completions", "model"),
            transport,
        )
        with self.assertRaisesRegex(PermissionError, "scope was revoked"):
            client.inspect(
                None, {"dx": 1}, confirmed=True,
                authorize_send=lambda: gate.authorize(7),
            )
        transport.assert_not_called()

    def test_already_authorized_send_may_finish_but_stale_result_is_rejected(self):
        from queue import Queue
        from threading import Event, Thread

        started, release = Event(), Event()
        responses = Queue()
        gate = OneShotSendGate()
        session = AnalysisSession()
        token = session.generation
        gate.arm(token)

        def transport(_request, timeout):
            self.assertGreater(timeout, 0)
            started.set()
            if not release.wait(2):
                raise TimeoutError("test barrier timed out")
            return FakeResponse(envelope({"suggestion": {
                "action": "stay", "reason": "Synthetic response.", "confidence": .9,
            }}))

        client = MultimodalClient(
            ProviderConfig("local", "http://127.0.0.1/v1/chat/completions", "model"),
            transport,
        )

        def request():
            try:
                responses.put(client.inspect(
                    None, {"dx": 1}, confirmed=True,
                    authorize_send=lambda: gate.authorize(token),
                ))
            except Exception as error:
                responses.put(error)

        worker = Thread(target=request)
        worker.start()
        try:
            self.assertTrue(started.wait(2))
            gate.revoke()
            session.invalidate()
        finally:
            release.set()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        result = responses.get_nowait()
        self.assertNotIsInstance(result, Exception)
        self.assertFalse(session.accepts_result(token))

    def test_context_rejects_unbounded_values_and_unapproved_fields(self):
        transport = Mock()
        client = MultimodalClient(
            ProviderConfig("local", "http://127.0.0.1/v1/chat/completions", "model"),
            transport,
        )
        for context in ({"dx": 481}, {"dy": -1}, {"event": "secret text"}, {"frame_path": "x"}):
            with self.subTest(context=context), self.assertRaises(ProviderError):
                client.inspect(None, context, confirmed=True)
        transport.assert_not_called()

    def test_cloud_requires_https_and_ephemeral_credential(self):
        with self.assertRaisesRegex(ProviderError, "HTTPS"):
            ProviderConfig("cloud", "http://api.example/v1/chat/completions", "m", "secret").validate()
        with self.assertRaisesRegex(ProviderError, "API key"):
            ProviderConfig("cloud", "https://api.example/v1/chat/completions", "m").validate()
        config = ProviderConfig(
            "cloud", "https://api.example/v1/chat/completions", "m", "secret-value",
            modality="vision",
        )
        transport = Mock(return_value=FakeResponse(envelope({"text": [], "events": []})))
        MultimodalClient(config, transport).inspect(png(), {}, confirmed=True)
        request = transport.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer secret-value")
        self.assertNotIn(b"secret-value", request.data)
        self.assertNotIn("secret-value", repr(config))

    def test_local_mode_rejects_non_loopback_and_embedded_credentials(self):
        for endpoint in (
            "http://example.test/v1/chat/completions",
            "https://127.0.0.1/v1/chat/completions",
            "http://user:pass@127.0.0.1/v1/chat/completions",
        ):
            with self.subTest(endpoint=endpoint), self.assertRaises(ProviderError):
                ProviderConfig("local", endpoint, "m").validate()

    def test_redirects_are_rejected(self):
        self.assertIsNone(
            __import__("shadowplayer_worker.providers.ai_assist", fromlist=["_RejectRedirects"])
            ._RejectRedirects().redirect_request(None, None, 302, "Found", {}, "https://other.test/"),
        )

    def test_low_confidence_action_is_never_accepted_as_advice(self):
        transport = Mock(return_value=FakeResponse(envelope({
            "text": [], "events": [],
            "suggestion": {"action": "right", "reason": "Unclear image", "confidence": 0.4},
        })))
        client = MultimodalClient(
            ProviderConfig("local", "http://127.0.0.1/v1/chat/completions", "m", modality="vision"), transport,
        )
        result = client.inspect(png(), {}, confirmed=True)
        self.assertIsNone(result.suggestion.action)

    def test_malformed_schemas_and_out_of_scope_boxes_fail_closed(self):
        for body in (
            {"text": [{"text": "x", "language": "en", "confidence": 1.2}], "events": []},
            {"text": [{"text": "x", "language": "en", "confidence": .9,
                       "bounds": [0.9, 0.1, .2, .2]}], "events": []},
            {"text": [], "events": [], "suggestion": {"action": "launch", "reason": "", "confidence": 1}},
            {"text": [], "events": [{
                "name": "alert", "meaning": "A new alert.", "confidence": .9,
                "bounds": [0.1, 0.1, .2, .1], "order": 2,
            }]},
        ):
            transport = Mock(return_value=FakeResponse(envelope(body)))
            client = MultimodalClient(
                ProviderConfig("local", "http://127.0.0.1/v1/chat/completions", "m", modality="vision"), transport,
            )
            with self.subTest(body=body), self.assertRaises(ProviderError):
                client.inspect(png(), {}, confirmed=True)

    def test_duplicate_json_keys_fail_closed(self):
        duplicated = b'{"choices":[{"message":{"content":"{\\"text\\":[],\\"text\\":[],\\"events\\":[]}"}}]}'
        transport = Mock(return_value=FakeResponse(duplicated))
        client = MultimodalClient(
            ProviderConfig("local", "http://127.0.0.1/v1/chat/completions", "m", modality="vision"), transport,
        )
        with self.assertRaises(ProviderError):
            client.inspect(png(), {}, confirmed=True)

    def test_kimi_completion_limit_and_truncation_for_text_and_vision(self):
        # OpenAI-Codex
        mode, endpoint = provider_defaults("moonshot")
        for modality, image in (("text", None), ("vision", png())):
            with self.subTest(modality=modality):
                response = {"choices": [{"finish_reason": "length", "message": {"content": "{}"}}]}
                transport = Mock(return_value=FakeResponse(json.dumps(response).encode()))
                client = MultimodalClient(ProviderConfig(
                    mode, endpoint, "offline-kimi", "offline-test-key", provider="moonshot",
                    modality=modality,
                ), transport)
                prepared = client.prepare_request(image, {"dx": 1, "dy": 2})
                body = json.loads(prepared.body)
                self.assertEqual(body["max_completion_tokens"], 1200)
                self.assertNotIn("max_tokens", body)
                self.assertEqual(hashlib.sha256(prepared.body).hexdigest(),
                                 prepared.preview()["body_sha256"])
                prompt = body["messages"][0]["content"]
                if modality == "vision":
                    self.assertIn("event names signal and paddle", prompt)
                else:
                    self.assertNotIn("event names signal and paddle", prompt)
                with self.assertRaisesRegex(ProviderError, "incomplete or refused"):
                    client.inspect(image, {"dx": 1, "dy": 2}, confirmed=True,
                                   prepared_request=prepared, authorize_send=lambda: True)
                self.assertEqual(transport.call_args.args[0].data, prepared.body)
                transport.assert_called_once()

    def test_offline_provider_task_matrix_keeps_prepared_bytes_and_gates(self):
        # OpenAI-Codex
        providers = ("deepseek", "anthropic", "openai", "openrouter", "moonshot",
                     "ollama_cloud", "ollama_local", "custom")
        images = (png(), png((64, 48)))
        advice = {"suggestion": {"action": "stay", "reason": "Synthetic marker.", "confidence": .9}}
        for provider in providers:
            mode, endpoint = provider_defaults(provider)
            key = "offline-test-key" if mode == "cloud" else ""
            model = "deepseek-flash" if provider == "deepseek" else "offline-model"
            for modality, purpose, image in (("text", "signal_review", None),
                                             ("vision", "signal_review", images[0]),
                                             ("vision", "scope_reading", images[1])):
                with self.subTest(provider=provider, modality=modality, purpose=purpose):
                    config = ProviderConfig(mode, endpoint, model, key, provider=provider, modality=modality)
                    content = {"text": [], "events": []} if purpose == "scope_reading" else advice
                    if provider == "anthropic":
                        response = {"content": [{"type": "text", "text": json.dumps(content)}]}
                    elif provider in ("ollama_cloud", "ollama_local"):
                        response = {"message": {"content": json.dumps(content)}}
                    else:
                        response = {"choices": [{"error": None, "message": {"content": json.dumps(content)}}]}
                    transport = Mock(return_value=FakeResponse(json.dumps(response).encode()))
                    client = MultimodalClient(config, transport)
                    context = {} if purpose == "scope_reading" else {"dx": 1, "dy": 2}
                    prepared = client.prepare_request(image, context, purpose=purpose)
                    with self.assertRaises(PermissionError):
                        client.inspect(image, context, purpose=purpose, prepared_request=prepared)
                    transport.assert_not_called()
                    result = client.inspect(image, context, purpose=purpose, confirmed=True,
                                            prepared_request=prepared, authorize_send=lambda: True)
                    request = transport.call_args.args[0]
                    self.assertEqual(request.data, prepared.body)
                    self.assertEqual(hashlib.sha256(request.data).hexdigest(), prepared.preview()["body_sha256"])
                    self.assertEqual(result.suggestion is None, purpose == "scope_reading")
                    transport.assert_called_once()
                    with self.assertRaises(ProviderError):
                        client.inspect(image, context, purpose=purpose, confirmed=True, prepared_request=prepared)
                    transport.assert_called_once()

    def test_mixed_choice_and_message_signals_are_rejected(self):
        # OpenAI-Codex
        content = json.dumps({
            "suggestion": {"action": "stay", "reason": "Synthetic marker.", "confidence": .9},
        })
        message = {"content": content}
        cases = (
            ("openrouter", {"choices": [{"message": message, "finish_reason": "stop",
                                       "error": {"message": "private detail"}}]}),
            ("openrouter", {"choices": [{"message": message, "error": {"message": "private detail"}}]}),
            ("deepseek", {"choices": [{"message": dict(message, server_tool_calls=[{"id": "private"}]),
                                      "finish_reason": "stop"}]}),
            ("openai", {"choices": [{"message": message},
                                    {"error": {"message": "private detail"},
                                     "message": {"refusal": "private refusal"}}]}),
            ("openai", {"choices": []}),
            ("openai", {"choices": {"0": {"message": message}}}),
            ("openai", {"choices": [None]}),
            ("openai", {"choices": [{"message": dict(message, error={"message": "private detail"})}]}),
            ("openai", {"choices": [{"message": {"content": [
                {"type": "text", "text": content, "refusal": "private refusal"},
            ]}}]}),
        )
        for provider, response in cases:
            mode, endpoint = provider_defaults(provider)
            config = ProviderConfig(mode, endpoint, "offline-model", "offline-test-key",
                                    provider=provider, modality="text")
            transport = Mock(return_value=FakeResponse(json.dumps(response).encode()))
            with self.subTest(provider=provider, response=response):
                with self.assertRaises(ProviderError) as caught:
                    MultimodalClient(config, transport).inspect(None, {"dx": 0, "dy": 1}, confirmed=True)
                self.assertNotIn("private", str(caught.exception))
                transport.assert_called_once()

    def test_optional_empty_signals_and_metadata_remain_compatible(self):
        # OpenAI-Codex
        content = json.dumps({
            "suggestion": {"action": "stay", "reason": "Synthetic marker.", "confidence": .9},
        })
        response = {"metadata": {"error": "unrelated"}, "choices": [{
            "error": None, "message": {"content": content, "tool_calls": [],
                                       "server_tool_calls": [], "refusal": None},
        }]}
        for provider in ("deepseek", "openai", "openrouter", "moonshot", "custom"):
            mode, endpoint = provider_defaults(provider)
            key = "offline-test-key" if mode == "cloud" else ""
            config = ProviderConfig(mode, endpoint, "offline-model", key, provider=provider, modality="text")
            transport = Mock(return_value=FakeResponse(json.dumps(response).encode()))
            with self.subTest(provider=provider):
                result = MultimodalClient(config, transport).inspect(None, {"dx": 0, "dy": 1}, confirmed=True)
                self.assertEqual(result.suggestion.action, "stay")
                transport.assert_called_once()

    def test_response_json_numeric_limits_and_duplicate_keys(self):
        # OpenAI-Codex
        digits = "9" * 5000
        inner = ('{"suggestion":{"action":"stay","reason":"Synthetic marker.",'
                 '"confidence":' + digits + '}}')
        inner_duplicate = ('{"suggestion":{"action":"stay","reason":"Synthetic marker.",'
                           '"confidence":0.9,"confidence":0.8}}')
        outer = json.dumps({"choices": [{"message": {"content": inner}}]}).encode()
        duplicate = json.dumps({"choices": [{"message": {"content": inner_duplicate}}]}).encode()
        outer_number = b'{"metadata":' + digits.encode() + b',"choices":[]}'
        outer_duplicate = b'{"choices":[],"choices":[]}'
        nonfinite = (b'{"choices":[{"message":{"content":"unused"}}],"metadata":1e999}',
                     b'{"choices":[{"message":{"content":"unused"}}],"metadata":NaN}')
        for raw, duplicate_key in ((outer, False), (duplicate, True), (outer_number, False),
                                   (outer_duplicate, True), *((item, False) for item in nonfinite)):
            mode, endpoint = provider_defaults("openai")
            config = ProviderConfig(mode, endpoint, "offline-model", "offline-test-key",
                                    provider="openai", modality="text")
            transport = Mock(return_value=FakeResponse(raw))
            with self.subTest(size=len(raw), duplicate_key=duplicate_key):
                with self.assertRaises(ProviderError) as caught:
                    MultimodalClient(config, transport).inspect(None, {"dx": 0, "dy": 1}, confirmed=True)
                if duplicate_key:
                    self.assertEqual(str(caught.exception), "The model response contains duplicate JSON keys")
                self.assertNotIn(digits[:30], str(caught.exception))
                transport.assert_called_once()

    def test_inner_nonfinite_and_oversized_numeric_values_are_rejected(self):
        # OpenAI-Codex
        mode, endpoint = provider_defaults("openai")
        config = ProviderConfig(mode, endpoint, "offline-model", "offline-test-key",
                                provider="openai", modality="vision")
        for literal in ("NaN", "Infinity", "-Infinity", "1e999", "1" + "0" * 101, "9" * 5000):
            inner = ('{"text":[{"text":"Score","language":"en","confidence":0.9,'
                     '"bounds":[0,0,0.5,0.5],"value":' + literal + '}],"events":[]}')
            raw = json.dumps({"choices": [{"message": {"content": inner}}]}).encode()
            transport = Mock(return_value=FakeResponse(raw))
            with self.subTest(length=len(literal), prefix=literal[:8]), self.assertRaises(ProviderError):
                MultimodalClient(config, transport).inspect(png(), {}, confirmed=True)
            transport.assert_called_once()

    def test_http_error_closes_without_reading_its_body_or_exposing_details(self):
        # OpenAI-Codex_SourceCode02
        credential = "synthetic-offline-test-key"
        detail = "synthetic-http-error-detail"
        private_path = "synthetic-private-path"
        cleanup_detail = "synthetic-cleanup-error"
        endpoint = PROVIDER_DEFAULTS["openai"][1]
        cases = (
            ("signal_review", ProviderConfig(
                "cloud", endpoint, "offline-model", credential, provider="openai",
            ), ProviderError),
            ("historical_review", ProviderConfig(
                "local", PROVIDER_DEFAULTS["ollama_local"][1], "llava:7b",
                provider="ollama_local",
            ), HistoricalReviewFailure),
        )
        for purpose, config, failure_type in cases:
            for failure_point in ("open", "read"):
                for close_fails in (False, True):
                    with self.subTest(purpose=purpose, point=failure_point, close_fails=close_fails):
                        error_body = Mock(spec_set=("close", "read"))
                        if close_fails:
                            error_body.close.side_effect = OSError(cleanup_detail)
                        error = HTTPError(
                            f"{config.endpoint}/{private_path}", 503, f"{detail} {credential}",
                            None, error_body,
                        )
                        response = MagicMock()
                        response.__enter__.return_value = response
                        response.read.side_effect = error
                        if failure_point == "open":
                            transport = Mock(side_effect=error)
                        else:
                            transport = Mock(return_value=response)
                        client = MultimodalClient(config, transport)
                        context = {"dx": 0, "dy": 1}
                        prepared = client.prepare_request(None, context, purpose=purpose)
                        with self.assertRaises(failure_type) as caught:
                            client.inspect(
                                None, context, confirmed=True, prepared_request=prepared, purpose=purpose,
                            )

                        self.assertIs(type(caught.exception), failure_type)
                        if purpose == "historical_review":
                            self.assertIs(
                                caught.exception.code, HistoricalReviewFailureCode.CONNECTION_OR_HTTP_FAILURE,
                            )
                        else:
                            self.assertEqual(str(caught.exception), "Model endpoint returned HTTP 503")
                        self.assertTrue(caught.exception.__suppress_context__)
                        for marker in (detail, credential, private_path, cleanup_detail):
                            self.assertNotIn(marker, str(caught.exception))
                        transport.assert_called_once()
                        error_body.close.assert_called_once_with()
                        error_body.read.assert_not_called()
                        if failure_point == "read":
                            response.read.assert_called_once()
                            response.__exit__.assert_called_once()
                        else:
                            response.__enter__.assert_not_called()

    def test_unexpected_transport_error_is_not_retried_or_reclassified(self):
        # OpenAI-Codex
        mode, endpoint = provider_defaults("openai")
        config = ProviderConfig(mode, endpoint, "offline-model", "offline-test-key",
                                provider="openai", modality="text")
        failure = RuntimeError("synthetic transport failure")
        transport = Mock(side_effect=failure)
        with self.assertRaises(RuntimeError) as caught:
            MultimodalClient(config, transport).inspect(None, {"dx": 0}, confirmed=True)
        self.assertIs(caught.exception, failure)
        transport.assert_called_once()

    def test_payload_preview_and_review_ledger_exclude_credentials(self):
        preview = payload_preview(png(), {"dx": 12, "dy": 55})
        self.assertEqual(preview["image_size"], "480x300")
        self.assertEqual(preview["context_fields"], ("dx", "dy"))
        ledger = ReviewLedger()
        suggestion = ActionSuggestion("left", "Visible target is left.", .9)
        ledger.record(
            suggestion, True, "I verified the marker and adopted the label.",
            "cloud", "vision-v1", "openai",
        )
        ledger.record(suggestion, False, "")
        self.assertEqual([row.accepted for row in ledger.records], [True, False])
        self.assertEqual(ledger.records[0].reason, "I verified the marker and adopted the label.")
        self.assertEqual(ledger.records[0].provider_mode, "cloud")
        self.assertEqual(ledger.records[0].provider, "openai")
        with self.assertRaisesRegex(ValueError, "Invalid review"):
            ledger.record(suggestion, True, "   ")

    def test_prepared_request_identity_binds_body_image_context_and_one_send(self):
        transport = Mock(return_value=FakeResponse(envelope({"text": [], "events": []})))
        client = MultimodalClient(ProviderConfig(
            "local", "http://127.0.0.1:11434/v1/chat/completions", "synthetic-vision",
            provider="custom", modality="vision",
        ), transport)
        image_a = png()
        image_b = png(color="#304050")
        context_a = {"dx": 12.125, "dy": 47.875}
        context_b = {"dx": -12.25, "dy": 48.5}
        prepared_a = client.prepare_request(image_a, context_a)
        prepared_b = client.prepare_request(image_b, context_b)
        self.assertFalse(hasattr(prepared_a, "config"))
        substituted = replace(
            prepared_a, body=prepared_b.body, body_sha256=prepared_b.body_sha256,
        )
        with self.assertRaisesRegex(ProviderError, "already used|not issued"):
            client.inspect(image_a, context_a, confirmed=True, prepared_request=substituted)
        transport.assert_not_called()
        with self.assertRaisesRegex(ProviderError, "changed after its preview"):
            client.inspect(image_a, context_b, confirmed=True, prepared_request=prepared_a)
        with self.assertRaisesRegex(ProviderError, "changed after its preview"):
            client.inspect(image_b, context_a, confirmed=True, prepared_request=prepared_a)
        transport.assert_not_called()
        with self.assertRaises(PermissionError):
            client.inspect(image_a, context_a, confirmed=False, prepared_request=prepared_a)
        transport.assert_not_called()
        client.inspect(image_a, context_a, confirmed=True, prepared_request=prepared_a)
        self.assertEqual(transport.call_count, 1)
        self.assertEqual(transport.call_args.args[0].data, prepared_a.body)
        with self.assertRaisesRegex(ProviderError, "already used|not issued"):
            client.inspect(image_a, context_a, confirmed=True, prepared_request=prepared_a)
        self.assertEqual(transport.call_count, 1)

    def test_prepared_request_preview_does_not_retain_or_display_api_key(self):
        key = "synthetic-key-b14"
        client = MultimodalClient(ProviderConfig(
            "cloud", "https://api.openai.com/v1/chat/completions",
            "synthetic-text-model", key, provider="openai", modality="text",
        ), Mock())
        prepared = client.prepare_request(None, {"dx": 12.125, "dy": 40.875})
        self.assertFalse(hasattr(prepared, "config"))
        self.assertNotIn(key, repr(prepared))
        self.assertNotIn(key, repr(prepared.preview()))

    def test_prepared_request_is_rejected_if_client_configuration_identity_changes(self):
        client = MultimodalClient(ProviderConfig(
            "local", "http://127.0.0.1:11434/v1/chat/completions", "synthetic-model",
            provider="custom", modality="text",
        ), Mock())
        prepared = client.prepare_request(None, {"dx": 12, "dy": 40})
        client.config = replace(client.config)
        with self.assertRaisesRegex(ProviderError, "configuration"):
            client.inspect(None, {"dx": 12, "dy": 40}, confirmed=True,
                           prepared_request=prepared)
        client._transport.assert_not_called()

    def test_configured_secrets_in_model_or_endpoint_are_rejected(self):
        marker = "q7"
        cases = (
            ProviderConfig(
                "local", "http://127.0.0.1:11434/v1/chat/completions",
                "vision-q7-model", marker, provider="custom", modality="vision",
            ),
            ProviderConfig(
                "cloud", "https://q7.example.invalid/v1/chat/completions",
                "vision-model", marker, provider="custom", modality="vision",
            ),
            ProviderConfig(
                "local", "http://127.0.0.1:11434/v1/chat/completions",
                "model with whitespace marker", "whitespace marker",
                provider="custom", modality="vision",
            ),
        )
        for config in cases:
            with self.subTest(endpoint=config.endpoint), self.assertRaisesRegex(
                    ProviderError, "must not appear") as caught:
                config.validate()
            self.assertNotIn(config.api_key, str(caught.exception))

        local = ProviderConfig(
            "local", "http://127.0.0.1:11434/api/chat", "llama3",
            provider="ollama_local", modality="text",
        )
        local.validate()
        self.assertEqual(local.api_key, "")

    def test_decoded_user_text_fields_with_short_configured_secret_are_rejected(self):
        marker = "q7"
        bounds = [0.1, 0.1, 0.2, 0.2]
        valid_text = {"text": "Visible score", "language": "en", "confidence": 0.9,
                      "bounds": bounds, "value": None}
        valid_event = {"name": "tracking", "meaning": "Visible status changed",
                       "confidence": 0.9, "bounds": bounds, "order": 0}
        valid_suggestion = {"action": "right", "reason": "A visible target is right.",
                            "confidence": 0.9}
        cases = (
            {"text": [{**valid_text, "text": f"Visible {marker}"}], "events": []},
            {"text": [{**valid_text, "language": marker}], "events": []},
            {"text": [{**valid_text, "value": f"score {marker}"}], "events": []},
            {"text": [], "events": [{**valid_event, "name": f"{marker}-alert"}]},
            {"text": [], "events": [{**valid_event, "meaning": f"Alert {marker}"}]},
            {"text": [], "events": [],
             "suggestion": {**valid_suggestion, "reason": f"Suggestion {marker}"}},
        )
        config = ProviderConfig(
            "local", "http://127.0.0.1:11434/v1/chat/completions", "offline-model",
            marker, provider="custom", modality="vision",
        )
        for body in cases:
            transport = Mock(return_value=FakeResponse(envelope(body)))
            with self.subTest(body=body), self.assertRaisesRegex(
                    ProviderError, "sensitive data") as caught:
                MultimodalClient(config, transport).inspect(png(), {}, confirmed=True)
            self.assertNotIn(marker, str(caught.exception))

    def test_review_reason_and_suggestion_are_checked_before_ledger_mutation(self):
        marker = "short7"
        ledger = ReviewLedger()
        safe = ActionSuggestion("right", "The target is right.", 0.9)
        with self.assertRaisesRegex(ValueError, "sensitive data"):
            ledger.record(safe, True, f"Contains {marker}.", configured_secrets=(marker,))
        with self.assertRaisesRegex(ValueError, "sensitive data"):
            ledger.record(
                ActionSuggestion("right", f"Contains {marker}.", 0.9), True,
                "A normal reason.", configured_secrets=(marker,),
            )
        self.assertEqual(ledger.records, ())
        legacy_ledger = ReviewLedger()
        legacy_ledger.record(safe, True, f"Contains {marker}.")
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "reviews.json"
            with self.assertRaisesRegex(ValueError, "sensitive data"):
                legacy_ledger.save(target, configured_secrets=(marker,))
            self.assertFalse(target.exists())

    def test_review_export_is_atomic_new_and_contains_no_secret_or_image(self):
        import tempfile
        from pathlib import Path

        ledger = ReviewLedger()
        ledger.record(ActionSuggestion("right", "Visible marker is right.", .93), True,
                      "I confirmed the visible marker.", "cloud", "vision-v2", "openrouter")
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "reviews.json"
            ledger.save(target)
            saved = target.read_text(encoding="utf-8")
            self.assertIn('"provider_mode": "cloud"', saved)
            self.assertIn('"provider": "openrouter"', saved)
            self.assertNotIn("api_key", saved)
            self.assertNotIn("data:image", saved)
            before = target.read_bytes()
            with self.assertRaises(FileExistsError):
                ledger.save(target)
            self.assertEqual(target.read_bytes(), before)

    def test_review_export_sync_failure_leaves_no_partial_file(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        ledger = ReviewLedger()
        ledger.record(ActionSuggestion("left", "Visible object is left.", .9), True,
                      "I checked the object.")
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "reviews.json"
            real_factory = verified_storage.tempfile.NamedTemporaryFile

            class FalseFullWriter:
                def __init__(self, wrapped):
                    self._wrapped = wrapped
                    self.name = wrapped.name

                def __getattr__(self, name):
                    return getattr(self._wrapped, name)

                def write(self, data):
                    self._wrapped.write(data[:max(1, len(data) // 2)])
                    return len(data)

            with patch.object(
                    verified_storage.tempfile, "NamedTemporaryFile",
                    side_effect=lambda *args, **kwargs: FalseFullWriter(
                        real_factory(*args, **kwargs),
                    )):
                with self.assertRaises(OSError):
                    ledger.save(target)
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(folder).iterdir()), [])

            with patch.object(verified_storage.os, "fsync", side_effect=OSError("simulated")):
                with self.assertRaises(OSError):
                    ledger.save(target)
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_only_accepted_model_advice_enters_local_training_examples(self):
        policy = PlayStyle()
        for index in range(12):
            action = -1 if index < 6 else 1
            policy.record(index / 30, action * 50, 40, action)
        self.assertTrue(policy.train())
        suggestion = ActionSuggestion("right", "Visible target is right.", .9)
        with self.assertRaises(PermissionError):
            add_accepted_action_label(policy, suggestion, 75, 80, accepted=False)
        with self.assertRaisesRegex(ValueError, "below the adoption threshold"):
            add_accepted_action_label(
                policy, ActionSuggestion("left", "Unclear.", .5), 75, 80,
                accepted=True,
            )
        self.assertEqual(policy.sample_count, 12)
        self.assertTrue(add_accepted_action_label(policy, suggestion, 75, 80, accepted=True))
        self.assertEqual(policy.sample_count, 13)
        self.assertEqual(policy.trained_samples()[-1][3], 1)

    def test_accepted_labels_use_absolute_recording_timeline_and_remain_retrainable(self):
        suggestion = ActionSuggestion("right", "Visible target is right.", .9)
        for count in (5, 12, PlayStyle.CAPACITY):
            with self.subTest(count=count):
                policy = PlayStyle()
                for index in range(count):
                    action = -1 if index % 2 == 0 else 1
                    policy.record(7210 + index * .05, action * 10, 10, action)
                policy.train()

                trained = add_accepted_action_label(
                    policy, suggestion, 10, 10, accepted=True,
                )
                if count >= PlayStyle.MIN_SAMPLES:
                    self.assertTrue(trained)
                    self.assertTrue(policy.ready)
                else:
                    self.assertFalse(trained)
                    self.assertFalse(policy.ready)
                    for index in range(6):
                        action = -1 if index % 2 == 0 else 1
                        policy.record(policy.latest_timestamp + 1 / 30, action * 10, 10, action)
                    self.assertTrue(policy.train())
                expected_count = 12 if count < PlayStyle.MIN_SAMPLES else min(count + 1, PlayStyle.CAPACITY)
                self.assertEqual(policy.sample_count, expected_count)
                self.assertEqual(policy.trained_samples()[-1][3], 1)

    def test_accepted_label_follows_untrained_ticks_after_frozen_model(self):
        policy = PlayStyle()
        for index in range(12):
            action = -1 if index < 6 else 1
            policy.record(7210 + index * .05, action * 20, 10, action)
        self.assertTrue(policy.train())
        for index in range(3):
            policy.record(7210 + (12 + index) * .05, index, 10, 0)

        self.assertTrue(add_accepted_action_label(
            policy, ActionSuggestion("right", "Visible target is right.", .9),
            30, 10, accepted=True,
        ))
        self.assertAlmostEqual(policy.trained_samples()[-1][0], 14 * .05)
        self.assertEqual(policy.trained_samples()[-1][3], 1)

    def test_failed_accepted_label_retraining_preserves_frozen_model(self):
        from unittest.mock import patch

        policy = PlayStyle()
        for index in range(12):
            action = -1 if index < 6 else 1
            policy.record(7210 + index * .05, action * 20, 10, action)
        self.assertTrue(policy.train())
        before_samples = policy.trained_samples()
        before_prediction = policy.predict(-20, 10)
        before_count = policy.sample_count

        with patch.object(PlayStyle, "train", side_effect=RuntimeError("simulated training failure")):
            with self.assertRaisesRegex(RuntimeError, "simulated training failure"):
                add_accepted_action_label(
                    policy, ActionSuggestion("right", "Visible target is right.", .9),
                    30, 10, accepted=True,
                )

        self.assertEqual(policy.sample_count, before_count)
        self.assertEqual(policy.trained_samples(), before_samples)
        self.assertEqual(policy.predict(-20, 10), before_prediction)

    def test_capacity_rollover_keeps_frozen_policy_and_allows_later_retraining(self):
        policy = PlayStyle()
        policy.record(7210, -40, 10, -1)
        for index in range(1, PlayStyle.CAPACITY):
            policy.record(7210 + index * .05, 40, 10, 1)
        self.assertTrue(policy.train())
        frozen_samples = policy.trained_samples()
        frozen_prediction = policy.predict(40, 10)

        self.assertFalse(add_accepted_action_label(
            policy, ActionSuggestion("right", "Visible target is right.", .9),
            40, 10, accepted=True,
        ))
        self.assertEqual(policy.sample_count, PlayStyle.CAPACITY)
        self.assertTrue(policy.ready)
        self.assertEqual(policy.trained_samples(), frozen_samples)
        self.assertEqual(policy.predict(40, 10), frozen_prediction)

        policy.record(policy.latest_timestamp + 1 / 30, -40, 10, -1)
        self.assertTrue(policy.train())
        self.assertNotEqual(policy.trained_samples(), frozen_samples)

    def test_label_at_3600_second_package_boundary_remains_loadable(self):
        import tempfile
        from pathlib import Path
        from shadowplayer_worker.learning.learning_package import load_package, save_package

        policy = PlayStyle()
        for index in range(12):
            action = -1 if index % 2 == 0 else 1
            timestamp = 7210 + (index * 300 if index < 11 else 3600)
            policy.record(timestamp, action * 15, 10, action)
        self.assertTrue(policy.train())
        self.assertTrue(add_accepted_action_label(
            policy, ActionSuggestion("right", "Visible target is right.", .9),
            15, 10, accepted=True,
        ))
        self.assertEqual(policy.trained_samples()[-1][0], 3600)

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "boundary.zip"
            save_package(policy, path)
            self.assertEqual(load_package(path).trained_samples(), policy.trained_samples())

    def test_rejected_or_invalid_advice_leaves_frozen_strategy_unchanged(self):
        policy = PlayStyle()
        for index in range(12):
            action = -1 if index < 6 else 1
            policy.record(7210 + index * .05, action * 20, 10, action)
        self.assertTrue(policy.train())
        before_samples = policy.trained_samples()
        before_prediction = policy.predict(-20, 10)

        with self.assertRaises(PermissionError):
            add_accepted_action_label(
                policy, ActionSuggestion("right", "Visible target is right.", .9),
                30, 10, accepted=False,
            )
        with self.assertRaises(ValueError):
            add_accepted_action_label(
                policy, ActionSuggestion("right", "Visible target is right.", .9),
                float("nan"), 10, accepted=True,
            )

        self.assertEqual(policy.trained_samples(), before_samples)
        self.assertEqual(policy.predict(-20, 10), before_prediction)

    def test_absolute_timeline_label_exports_and_reloads_same_predictions(self):
        import tempfile
        from pathlib import Path
        from shadowplayer_worker.learning.learning_package import load_package, save_package

        policy = PlayStyle()
        for index in range(PlayStyle.CAPACITY):
            action = -1 if index < PlayStyle.CAPACITY // 2 else 1
            x = -50 if action < 0 else 50
            policy.record(7210 + index * .05, x, 10, action)
        self.assertTrue(policy.train())
        self.assertTrue(add_accepted_action_label(
            policy, ActionSuggestion("right", "Visible target is right.", .9),
            50, 10, accepted=True,
        ))
        probes = ((-50, 10), (50, 10), (0, 10), (300, 10))
        before = tuple(policy.predict(*probe) for probe in probes)

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "accepted-label.zip"
            save_package(policy, path)
            restored = load_package(path)
            self.assertEqual(tuple(restored.predict(*probe) for probe in probes), before)
            rows = restored.trained_samples()
            self.assertEqual(rows[0][0], 0)
            self.assertLessEqual(rows[-1][0], 3600)
            self.assertEqual(rows[-1][3], 1)

class ScopeSceneKindParsingTests(unittest.TestCase):
    def setUp(self):
        from shadowplayer_worker.perception.scope_reading import SCENE_KINDS
        from shadowplayer_worker.providers.ai_assist import _parse_content

        self.scene_kinds = SCENE_KINDS
        self.parse = _parse_content

    @staticmethod
    def event_row(kind="icon"):
        row = {
            "name": "Score icon",
            "meaning": "Visible score indicator",
            "confidence": .75,
            "bounds": [.1, .2, .3, .4],
            "order": 0,
        }
        if kind is not ...:
            row["kind"] = kind
        return row

    def parse_scope(self, events):
        return self.parse(
            json.dumps({"text": [], "events": events}),
            "scope_reading", allow_suggestion=False, purpose="scope_reading",
        )

    def test_scope_reading_requires_both_arrays_and_accepts_explicit_empty_arrays(self):
        # OpenAI-Codex_SourceCode03
        for payload in ({}, {"text": []}, {"events": []}):
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(ProviderError, "unsupported schema"):
                    self.parse(
                        json.dumps(payload), "scope_reading", allow_suggestion=False,
                        purpose="scope_reading",
                    )

        result = self.parse_scope([])
        self.assertEqual((result.text, result.events), ((), ()))
        self.assertEqual(result.modality, "scope_reading")
        self.assertIsNone(result.suggestion)

    def test_action_review_payloads_do_not_require_scope_reading_arrays(self):
        payload = json.dumps({
            "suggestion": {"action": "left", "reason": "Synthetic direction.", "confidence": .9},
        })
        for modality, purpose in (
            ("text", "signal_review"),
            ("vision", "signal_review"),
            ("text", "historical_review"),
        ):
            with self.subTest(modality=modality, purpose=purpose):
                result = self.parse(payload, modality, purpose=purpose)
                self.assertEqual(result.modality, modality)
                self.assertEqual(result.suggestion.action, "left")
                self.assertEqual((result.text, result.events), ((), ()))

    def test_scope_reading_accepts_all_fixed_categories_and_legacy_unknown(self):
        for category in self.scene_kinds:
            with self.subTest(category=category):
                result = self.parse_scope([self.event_row(category)])
                self.assertEqual(result.events[0].scene_kind, category)
                self.assertEqual(result.modality, "scope_reading")
                self.assertIsNone(result.suggestion)

        legacy = self.parse_scope([self.event_row(...)])
        self.assertEqual(legacy.events[0].scene_kind, "unknown")

        from shadowplayer_worker.providers.ai_assist import UIEvent
        old_call = UIEvent("name", "meaning", .9, (.1, .2, .3, .4), 0)
        self.assertEqual(old_call.scene_kind, "unknown")

    def test_invalid_category_types_and_extra_fields_are_rejected(self):
        for category in (None, False, 1, "Icon", "loading", []):
            with self.subTest(category=category):
                with self.assertRaises(ProviderError):
                    self.parse_scope([self.event_row(category)])
        extra = self.event_row("icon")
        extra["action"] = "left"
        with self.assertRaises(ProviderError):
            self.parse_scope([extra])

    def test_scene_kind_is_rejected_for_every_other_parser_purpose(self):
        event = self.event_row("icon")
        cases = (
            ("vision", False, "signal_review", {"text": [], "events": [event]}),
            ("vision", True, "signal_review", {"text": [], "events": [event]}),
            ("vision", False, "scope_reading", {"text": [], "events": [event]}),
            ("scope_reading", True, "scope_reading", {"text": [], "events": [event]}),
            ("text", True, "historical_review", {
                "suggestion": {"action": "unknown", "reason": "Unclear.", "confidence": .8},
                "events": [event],
            }),
        )
        for modality, allow_suggestion, purpose, payload in cases:
            with self.subTest(modality=modality, purpose=purpose, allow=allow_suggestion):
                with self.assertRaises(ProviderError):
                    self.parse(
                        json.dumps(payload), modality, allow_suggestion=allow_suggestion,
                        purpose=purpose,
                    )

    def test_duplicate_kind_key_is_rejected(self):
        content = (
            '{"text":[],"events":[{"name":"Score icon","meaning":"Visible score",'
            '"confidence":0.75,"bounds":[0.1,0.2,0.3,0.4],"order":0,'
            '"kind":"icon","kind":"menu"}]}'
        )
        with self.assertRaises(ProviderError):
            self.parse(
                content, "scope_reading", allow_suggestion=False, purpose="scope_reading",
            )


# OpenAI-Codex_SourceCode01
class OllamaLongModelTests(unittest.TestCase):
    def test_verified_long_name_is_preserved_in_chat_and_review(self):
        endpoint = PROVIDER_DEFAULTS["ollama_local"][1]
        registry = "h" * 42 + "." + "r" * 43
        models = (
            ("n" * 70 + "/" + "m" * 60 + ":latest", 138),
            (registry + "/" + "n" * 80 + "/" + "m" * 80 + ":latest", 255),
        )
        for model, expected_length in models:
            with self.subTest(length=expected_length):
                self.assertEqual(len(model), expected_length)
                tags = json.dumps({"models": [{
                    "model": model, "name": model, "digest": "a" * 64, "size": 1024,
                }]}).encode("utf-8")
                show = json.dumps({"model": model, "capabilities": ["completion"]}).encode("utf-8")
                metadata = Mock(side_effect=[tags, show, tags, show])
                verifier = OllamaLocalClient(metadata)
                proof = verifier.verify_model(endpoint, model, "text")
                config = ProviderConfig("local", endpoint, proof.identity.name, provider="ollama_local")
                reply = {
                    "model": model, "done": True,
                    "message": {"role": "assistant", "content": json.dumps({
                        "suggestion": {"action": "right", "reason": "Synthetic offset.", "confidence": .9},
                    })},
                }
                chat = Mock(return_value=FakeResponse(json.dumps(reply).encode("utf-8")))
                client = _MultimodalClient(config, chat, local_verifier=verifier)
                context = {"dx": 4, "dy": 8}
                prepared = client.prepare_request(None, context)
                self.assertEqual(prepared.preview()["model"], model)
                result = client.inspect(
                    None, context, confirmed=True, prepared_request=prepared,
                    preflight_is_current=lambda: True, authorize_send=lambda: True,
                    local_expected_identity=proof.identity, local_expected_endpoint=proof.endpoint,
                )
                chat.assert_called_once()
                request = chat.call_args.args[0]
                self.assertEqual(request.full_url, endpoint)
                self.assertEqual(request.data, prepared.body)
                self.assertEqual(json.loads(request.data)["model"], model)
                metadata_calls = metadata.call_args_list
                self.assertEqual([urlsplit(call.args[0]).path for call in metadata_calls],
                                 ["/api/tags", "/api/show"] * 2)
                self.assertEqual([json.loads(call.args[1]) for call in metadata_calls[1::2]],
                                 [{"model": model}] * 2)

                ledger = ReviewLedger()
                ledger.record(
                    result.suggestion, True, "Reviewed synthetic suggestion.",
                    mode=config.mode, model=config.model, provider=config.provider,
                )
                self.assertEqual(ledger.records[0].model, model)

    def test_model_limits_do_not_allow_invalid_local_or_long_nonlocal_names(self):
        endpoint = PROVIDER_DEFAULTS["ollama_local"][1]
        registry = "h" * 42 + "." + "r" * 43
        oversized = registry + "/" + "n" * 80 + "/" + "m" * 80 + ":latestx"
        self.assertEqual(len(oversized), 256)
        suggestion = ActionSuggestion("right", "Synthetic offset.", .9)
        for model in (oversized, "cloud:latest", "ns/model:cloud", "ns//model", "ns/model:"):
            with self.subTest(case=model[:20]):
                with self.assertRaises(ProviderError):
                    ProviderConfig("local", endpoint, model, provider="ollama_local").validate()
                ledger = ReviewLedger()
                with self.assertRaises(ValueError):
                    ledger.record(suggestion, False, "", mode="local", model=model, provider="ollama_local")
                self.assertEqual(ledger.records, ())

        for provider, (mode, endpoint) in PROVIDER_DEFAULTS.items():
            if provider == "ollama_local":
                continue
            with self.subTest(provider=provider):
                key = "offline-test-key" if mode == "cloud" else ""
                config = ProviderConfig(mode, endpoint, "m" * 128, key, provider=provider)
                config.validate()
                ledger = ReviewLedger()
                ledger.record(suggestion, False, "", mode=mode, model=config.model, provider=provider)
                with self.assertRaises(ProviderError):
                    replace(config, model="m" * 129).validate()
                with self.assertRaises(ValueError):
                    ledger.record(suggestion, False, "", mode=mode, model="m" * 129, provider=provider)
                self.assertEqual(len(ledger.records), 1)

    @patch("shadowplayer_worker.providers.AI_ASSIST_AVAILABLE", True)
    def test_metadata_http_rejection_stops_before_chat(self):
        endpoint = PROVIDER_DEFAULTS["ollama_local"][1]
        model = "model:latest"
        config = ProviderConfig("local", endpoint, model, provider="ollama_local")
        response = Mock(status=503)
        response.read.side_effect = TimeoutError("Synthetic error body stalled")
        connection = Mock()
        connection.getresponse.return_value = response
        chat = Mock()
        authorize = Mock(return_value=True)
        with (
            patch("shadowplayer_worker.providers.ollama_local.http.client.HTTPConnection",
                  return_value=connection),
            self.assertRaisesRegex(ProviderError, "non-success HTTP status"),
        ):
            _MultimodalClient(config, chat).inspect(
                None, {"dx": 4, "dy": 8}, confirmed=True, authorize_send=authorize,
                preflight_is_current=lambda: True,
                local_expected_identity=LocalModelIdentity(model, "a" * 64, 1024),
                local_expected_endpoint=endpoint,
            )
        connection.request.assert_called_once_with(
            "GET", "/api/tags", body=None, headers={"Accept": "application/json"},
        )
        response.read.assert_not_called()
        connection.close.assert_called_once()
        authorize.assert_not_called()
        chat.assert_not_called()


@patch("shadowplayer_worker.providers.AI_ASSIST_AVAILABLE", True)
class OllamaLocalChatHttpTests(unittest.TestCase):
    # OpenAI-Codex_SourceCode03: use the default adapter path with an offline opener.
    def setUp(self):
        self.config = ProviderConfig(
            "local", PROVIDER_DEFAULTS["ollama_local"][1], "offline:latest", provider="ollama_local",
        )
        self.raw = json.dumps({
            "model": self.config.model, "done": True, "done_reason": "stop",
            "message": {"role": "assistant", "content": json.dumps({
                "suggestion": {"action": "stay", "reason": "Synthetic observation.", "confidence": .9},
            })},
        }).encode("utf-8")

    def response(self, headers, *, body=None, status=200):
        response = MagicMock()
        response.status = status
        response.headers = HTTPMessage()
        for name, value in headers:
            response.headers.add_header(name, value)
        payload = self.raw if body is None else body
        response.read.side_effect = lambda limit: payload[:limit]
        response.__enter__.return_value = response

        def close_response(*_args):
            response.close()
            return False

        response.__exit__.side_effect = close_response
        return response

    def inspect_default(self, transport, purpose):
        verifier = FakeLocalModelVerifier()
        with patch("shadowplayer_worker.providers.ai_assist.build_opener", return_value=Mock(open=transport)):
            client = MultimodalClient(self.config, local_verifier=verifier)
        authorize = Mock(return_value=True)
        try:
            return client.inspect(
                None, {"dx": 0, "dy": 1}, confirmed=True, purpose=purpose, authorize_send=authorize,
            )
        finally:
            transport.assert_called_once()
            authorize.assert_called_once_with()
            self.assertEqual(len(verifier.calls), 1)

    def check_failure(self, transport, purpose, code, message):
        with self.assertRaises(ProviderError) as raised:
            self.inspect_default(transport, purpose)
        if purpose == "historical_review":
            self.assertIs(type(raised.exception), HistoricalReviewFailure)
            self.assertIs(raised.exception.code, code)
        else:
            self.assertIs(type(raised.exception), ProviderError)
            self.assertEqual(str(raised.exception), message)
        self.assertNotIn("synthetic-private-header", str(raised.exception))

    def test_default_chat_checks_headers_before_reading(self):
        json_mime = ("Content-Type", "application/json")
        length = str(len(self.raw))
        cases = (
            ("missing MIME", (), 200),
            ("wrong MIME", (("Content-Type", "text/plain; note=synthetic-private-header"),), 200),
            ("stream MIME", (("Content-Type", "application/x-ndjson"),), 200),
            ("duplicate MIME", (json_mime, json_mime), 200),
            ("combined MIME", (("Content-Type", "application/json, text/plain"),), 200),
            ("combined MIME after charset", (
                ("Content-Type", "application/json; charset=utf-8, text/plain"),
            ), 200),
            ("combined MIME after quoted comma", (
                ("Content-Type", 'application/json; note="synthetic-private-header, text", application/json'),
            ), 200),
            ("unterminated quoted parameter", (
                ("Content-Type", 'application/json; note="synthetic-private-header, text'),
            ), 200),
            ("escaped quote without closing quote", (
                ("Content-Type", r'application/json; note="synthetic-private-header\"'),
            ), 200),
            ("empty length", (json_mime, ("Content-Length", "")), 200),
            ("signed length", (json_mime, ("Content-Length", "+12")), 200),
            ("negative length", (json_mime, ("Content-Length", "-1")), 200),
            ("fractional length", (json_mime, ("Content-Length", "1.1")), 200),
            ("combined length", (json_mime, ("Content-Length", f"{length}, {length}")), 200),
            ("duplicate length", (json_mime, ("Content-Length", length), ("content-length", length)), 200),
            ("conflicting length", (json_mime, ("Content-Length", length),
                                    ("content-length", str(len(self.raw) + 1))), 200),
            ("ambiguous framing", (json_mime, ("Content-Length", length),
                                    ("Transfer-Encoding", "chunked")), 200),
            ("missing status", (json_mime,), None),
            ("non-success HTTP status", (json_mime,), 201),
        )
        for purpose in ("signal_review", "historical_review"):
            for name, headers, status in cases:
                with self.subTest(purpose=purpose, case=name):
                    response = self.response(headers, status=status)
                    code, message = (
                        (HistoricalReviewFailureCode.CONNECTION_OR_HTTP_FAILURE, "Model endpoint returned HTTP 201")
                        if status == 201 else
                        (HistoricalReviewFailureCode.RESPONSE_UNVERIFIED, "The endpoint returned an unsupported chat response")
                    )
                    self.check_failure(Mock(return_value=response), purpose, code, message)
                    response.read.assert_not_called()
                    response.close.assert_called_once_with()

    def test_default_chat_rejects_body_length_mismatch_and_retains_response_limit(self):
        json_mime = ("Content-Type", "application/json")
        cases = (
            ("truncated valid JSON", str(len(self.raw) + 1), self.raw, True, False),
            ("extra bytes", str(len(self.raw)), self.raw + b" ", True, False),
            ("over cap declaration", str(MAX_RESPONSE_BYTES + 1), self.raw, False, True),
            ("over cap body", None, self.raw.ljust(MAX_RESPONSE_BYTES + 1), True, True),
        )
        for purpose in ("signal_review", "historical_review"):
            for name, length, body, reads, over_limit in cases:
                with self.subTest(purpose=purpose, case=name):
                    headers = (json_mime,) if length is None else (json_mime, ("Content-Length", length))
                    response = self.response(headers, body=body)
                    code, message = (
                        (HistoricalReviewFailureCode.RESPONSE_TOO_LARGE, "The model response exceeded 256 KiB")
                        if over_limit else
                        (HistoricalReviewFailureCode.RESPONSE_UNVERIFIED, "The endpoint returned an unsupported chat response")
                    )
                    self.check_failure(Mock(return_value=response), purpose, code, message)
                    if reads:
                        response.read.assert_called_once_with(MAX_RESPONSE_BYTES + 1)
                    else:
                        response.read.assert_not_called()
                    response.close.assert_called_once_with()

    def test_default_chat_accepts_json_charset_and_optional_length(self):
        for purpose in ("signal_review", "historical_review"):
            for has_length in (False, True):
                with self.subTest(purpose=purpose, has_length=has_length):
                    headers = (("Content-Type", "Application/JSON; charset=utf-8"),)
                    if has_length:
                        headers += (("Content-Length", f"00{len(self.raw)}"),)
                    response = self.response(headers)
                    result = self.inspect_default(Mock(return_value=response), purpose)
                    self.assertEqual(result.suggestion.action, "stay")
                    response.read.assert_called_once_with(MAX_RESPONSE_BYTES + 1)
                    response.close.assert_called_once_with()

    def test_default_chat_accepts_quoted_mime_parameters(self):
        content_types = (
            'Application/JSON ; charset="utf-8"; note="one,two;three"',
            r'application/json; note="comma: , quote: \" slash: \\"; charset=utf-8',
        )
        for purpose in ("signal_review", "historical_review"):
            for content_type in content_types:
                with self.subTest(purpose=purpose, content_type=content_type):
                    response = self.response((("Content-Type", content_type),))
                    result = self.inspect_default(Mock(return_value=response), purpose)
                    self.assertEqual(result.suggestion.action, "stay")
                    response.read.assert_called_once_with(MAX_RESPONSE_BYTES + 1)
                    response.close.assert_called_once_with()

    def test_default_chat_accepts_decoded_chunked_json(self):
        from io import BytesIO

        for purpose in ("signal_review", "historical_review"):
            with self.subTest(purpose=purpose):
                raw_http = (
                    b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n"
                    + f"{len(self.raw):x}\r\n".encode("ascii") + self.raw + b"\r\n0\r\n\r\n"
                )
                stream = BytesIO(raw_http)
                response = HTTPResponse(Mock(makefile=Mock(return_value=stream)))
                response.begin()
                result = self.inspect_default(Mock(return_value=response), purpose)
                self.assertEqual(result.suggestion.action, "stay")
                self.assertTrue(stream.closed)

    def test_default_chat_closes_http_errors_and_sanitizes_incomplete_reads(self):
        for purpose in ("signal_review", "historical_review"):
            with self.subTest(purpose=purpose):
                error_body = Mock(spec_set=("close", "read"))
                http_error = HTTPError(self.config.endpoint, 503, "synthetic-private-header", None, error_body)
                self.check_failure(
                    Mock(side_effect=http_error), purpose, HistoricalReviewFailureCode.CONNECTION_OR_HTTP_FAILURE,
                    "Model endpoint returned HTTP 503",
                )
                error_body.close.assert_called_once_with()
                error_body.read.assert_not_called()

                response = self.response((("Content-Type", "application/json"),))
                response.read.side_effect = IncompleteRead(b"synthetic-private-header", 10)
                self.check_failure(
                    Mock(return_value=response), purpose, HistoricalReviewFailureCode.RESPONSE_UNVERIFIED,
                    "The endpoint returned an unsupported chat response",
                )
                response.close.assert_called_once_with()

                disconnected = self.response((("Content-Type", "application/json"),))
                disconnected.read.side_effect = RemoteDisconnected("synthetic-private-header")
                self.check_failure(
                    Mock(return_value=disconnected), purpose, HistoricalReviewFailureCode.CONNECTION_OR_HTTP_FAILURE,
                    "Model endpoint unavailable (RemoteDisconnected)",
                )
                disconnected.close.assert_called_once_with()

    def test_injected_context_suppressing_read_failure_rejects_response(self):
        # OpenAI-Codex_SourceCode03: a truthy exit cannot turn a failed read into a reply.
        for purpose in ("signal_review", "historical_review"):
            with self.subTest(purpose=purpose):
                response = self.response((("Content-Type", "application/json"),))
                response.read.side_effect = OSError("synthetic-private-header")

                def suppress_read_failure(*_args):
                    response.close()
                    return True

                response.__exit__.side_effect = suppress_read_failure
                transport = Mock(return_value=response)
                authorize = Mock(return_value=True)
                client = MultimodalClient(self.config, transport)
                with self.assertRaises(ProviderError) as caught:
                    client.inspect(
                        None, {"dx": 0, "dy": 1}, confirmed=True, purpose=purpose,
                        authorize_send=authorize,
                    )
                if purpose == "historical_review":
                    self.assertIs(type(caught.exception), HistoricalReviewFailure)
                    self.assertIs(caught.exception.code, HistoricalReviewFailureCode.RESPONSE_UNVERIFIED)
                else:
                    self.assertIs(type(caught.exception), ProviderError)
                    self.assertEqual(str(caught.exception), "The endpoint returned an unsupported chat response")
                self.assertNotIn("synthetic-private-header", str(caught.exception))
                response.read.assert_called_once_with(MAX_RESPONSE_BYTES + 1)
                response.close.assert_called_once_with()
                authorize.assert_called_once_with()
                transport.assert_called_once()


class LocalSignalWaitTests(unittest.TestCase):
    """Exercise the one-shot local wait with no network or UI. OpenAI-Codex_SourceCode03."""

    def setUp(self):
        self.context = {"dx": 0, "dy": 1}
        self.config = ProviderConfig(
            "local", PROVIDER_DEFAULTS["ollama_local"][1], "offline:latest", provider="ollama_local",
        )
        self.proof = VerifiedLocalModel(
            LocalModelIdentity(self.config.model, "a" * 64, 1024),
            ("completion",), self.config.modality, self.config.endpoint,
        )
        self.verifier = Mock()
        self.authorize = Mock(return_value=True)
        self.current = Mock(return_value=True)
        self.transport = Mock(return_value=FakeResponse(json.dumps({
            "model": self.config.model, "done": True,
            "message": {"role": "assistant", "content": json.dumps({
                "suggestion": {"action": "stay", "reason": "Synthetic observation.", "confidence": .9},
            })},
        }).encode("utf-8")))
        self.client = _MultimodalClient(self.config, self.transport, local_verifier=self.verifier)
        self.prepared = self.client.prepare_request(None, self.context)

    def select(self, prepared=None):
        return self.client.select_local_signal_wait(
            self.prepared if prepared is None else prepared,
            proof=self.proof, preflight_is_current=self.current,
        )

    def inspect(self, prepared=None, **overrides):
        options = {
            "confirmed": True,
            "prepared_request": self.prepared if prepared is None else prepared,
            "preflight_is_current": self.current, "local_expected_identity": self.proof.identity,
            "local_expected_endpoint": self.proof.endpoint, "authorize_send": self.authorize,
        }
        options.update(overrides)
        return self.client.inspect(None, self.context, **options)

    def assert_no_dispatch(self):
        self.verifier.verify_model.assert_not_called()
        self.authorize.assert_not_called()
        self.transport.assert_not_called()

    def test_default_and_extended_wait_send_the_same_body_after_metadata_and_consent(self):
        phases = []
        self.verifier.verify_model.side_effect = lambda *_args, **_kwargs: phases.append("metadata")
        self.authorize.side_effect = lambda: phases.append("authorize") or True
        response = self.transport.return_value
        self.transport.side_effect = lambda *_args, **_kwargs: phases.append("chat") or response

        self.assertEqual(self.inspect().suggestion.action, "stay")
        later = self.client.prepare_request(None, self.context)
        self.assertIs(self.client.can_extend_local_signal_wait(later, proof=self.proof), True)
        selection = self.select(later)
        self.assertIs(type(selection), LocalSignalWaitSelection)
        self.assertIsNone(self.select(later))
        self.assertEqual(self.inspect(later, local_signal_wait_selection=selection).suggestion.action, "stay")

        calls = self.transport.call_args_list
        self.assertEqual([call.kwargs["timeout"] for call in calls], [20, 60])
        self.assertEqual(LOCAL_SIGNAL_EXTENDED_TRANSPORT_TIMEOUT_SECONDS, 60)
        self.assertEqual(LOCAL_SIGNAL_EXTENDED_APP_WAIT_SECONDS, 70.0)
        self.assertEqual([call.args[0].data for call in calls], [self.prepared.body, later.body])
        self.assertEqual(self.prepared.body, later.body)
        self.assertEqual(phases, ["metadata", "authorize", "chat"] * 2)

    def test_wrong_or_omitted_selection_is_rejected_before_metadata_and_cannot_replay_after_a_send(self):
        selection = self.select()
        other = self.client.prepare_request(None, self.context)
        for prepared, overrides in (
            (self.prepared, {}),
            (self.prepared, {"local_signal_wait_selection": 60}),
            (self.prepared, {"local_signal_wait_selection": LocalSignalWaitSelection()}),
            (self.prepared, {"local_signal_wait_selection": selection, "historical_wait_selection": object()}),
            (self.prepared, {"local_signal_wait_selection": selection, "preflight_is_current": lambda: True}),
            (self.prepared, {"local_signal_wait_selection": selection,
                             "local_expected_identity": replace(self.proof.identity)}),
            (self.prepared, {"local_signal_wait_selection": selection,
                             "local_expected_endpoint": "http://127.0.0.1:11435/api/chat"}),
            (other, {"local_signal_wait_selection": selection}),
        ):
            with self.subTest(overrides=tuple(overrides)), self.assertRaisesRegex(ProviderError, "extended local wait"):
                self.inspect(prepared, **overrides)
        self.assert_no_dispatch()
        self.assertFalse(self.client.cancel_local_signal_wait(LocalSignalWaitSelection()))

        self.inspect(local_signal_wait_selection=selection)
        for replay in (None, selection):
            with self.assertRaisesRegex(ProviderError, "extended local wait"):
                self.inspect(local_signal_wait_selection=replay)
        self.verifier.verify_model.assert_called_once()
        self.authorize.assert_called_once_with()
        self.transport.assert_called_once()

    def test_preflight_must_be_strictly_current_for_selection_and_metadata(self):
        for value in (False, 1, None):
            self.current.return_value = value
            self.assertIsNone(self.select())
        self.current.return_value = True
        selection = self.select()
        self.assertIs(type(selection), LocalSignalWaitSelection)
        self.current.return_value = False
        with self.assertRaisesRegex(ProviderError, "extended local wait"):
            self.inspect(local_signal_wait_selection=selection)
        self.current.return_value = True
        for replay in (None, selection):
            with self.assertRaisesRegex(ProviderError, "extended local wait"):
                self.inspect(local_signal_wait_selection=replay)
        self.assert_no_dispatch()

    def test_extended_wait_rejects_revoked_scope_or_callback_error_after_metadata(self):
        # OpenAI-Codex_SourceCode03: recheck before consent and retire the choice on failure.
        private = "synthetic-private-scope-detail"

        def fail_scope_check():
            raise RuntimeError(private)

        expected = "The extended local wait could not be verified. No request was sent."
        for current_check in (lambda: False, fail_scope_check):
            with self.subTest(callback=current_check):
                prepared = self.client.prepare_request(None, self.context)
                self.current.side_effect = None
                selection = self.select(prepared)
                self.assertIs(type(selection), LocalSignalWaitSelection)
                self.verifier.verify_model.reset_mock()

                def finish_metadata(*_args, **_kwargs):
                    self.current.side_effect = current_check

                self.verifier.verify_model.side_effect = finish_metadata
                with self.assertRaises(ProviderError) as raised:
                    self.inspect(prepared, local_signal_wait_selection=selection)
                self.assertEqual(str(raised.exception), expected)
                self.assertNotIn(private, str(raised.exception))
                self.assertFalse(self.client.cancel_local_signal_wait(selection))

                self.current.side_effect = None
                for replay in (None, selection):
                    with self.assertRaisesRegex(ProviderError, "extended local wait"):
                        self.inspect(prepared, local_signal_wait_selection=replay)
                self.verifier.verify_model.assert_called_once()
        self.authorize.assert_not_called()
        self.transport.assert_not_called()

    def test_unexpected_verifier_provider_error_stays_private_and_retires_the_choice(self):
        selection = self.select()
        self.assertIs(type(selection), LocalSignalWaitSelection)
        private = "synthetic-private-verifier-detail"
        self.verifier.verify_model.side_effect = ProviderError(private)

        with self.assertRaises(ProviderError) as raised:
            self.inspect(local_signal_wait_selection=selection)
        self.assertEqual(
            str(raised.exception), "The selected local model could not be verified. No request was sent.",
        )
        self.assertNotIn(private, str(raised.exception))
        self.assertFalse(self.client.cancel_local_signal_wait(selection))
        for replay in (None, selection):
            with self.assertRaisesRegex(ProviderError, "extended local wait"):
                self.inspect(local_signal_wait_selection=replay)
        self.verifier.verify_model.assert_called_once()
        self.authorize.assert_not_called()
        self.transport.assert_not_called()

    def test_metadata_failure_preserves_the_gate_and_invalidates_extended_preview(self):
        selection = self.select()
        self.verifier.verify_model.side_effect = OllamaLocalError("Synthetic model check failure")
        with self.assertRaises(ProviderError):
            self.inspect(local_signal_wait_selection=selection)
        for replay in (None, selection):
            with self.assertRaisesRegex(ProviderError, "extended local wait"):
                self.inspect(local_signal_wait_selection=replay)
        self.verifier.verify_model.assert_called_once()
        self.authorize.assert_not_called()
        self.transport.assert_not_called()

    def test_competing_inspections_cannot_select_again_or_downgrade_during_metadata(self):
        for extended in (False, True):
            with self.subTest(extended=extended):
                prepared = self.client.prepare_request(None, self.context)
                selection = self.select(prepared) if extended else None
                self.verifier.reset_mock()
                self.authorize.reset_mock()
                self.transport.reset_mock()

                def compete(*_args, **_kwargs):
                    self.assertFalse(self.client._prepared_lock.locked())
                    self.assertIs(self.client.can_extend_local_signal_wait(prepared, proof=self.proof), False)
                    self.assertIsNone(self.select(prepared))
                    for competing_selection in (None, selection):
                        with self.assertRaisesRegex(ProviderError, "extended local wait"):
                            self.inspect(prepared, local_signal_wait_selection=competing_selection)

                self.verifier.verify_model.side_effect = compete
                self.inspect(prepared, local_signal_wait_selection=selection)
                self.verifier.verify_model.assert_called_once()
                self.authorize.assert_called_once_with()
                self.transport.assert_called_once()

    def test_cancel_before_metadata_disables_both_extended_and_default_send(self):
        selection = self.select()
        self.assertTrue(self.client.cancel_local_signal_wait(selection))
        self.assertFalse(self.client.cancel_local_signal_wait(selection))
        for replay in (None, selection):
            with self.assertRaisesRegex(ProviderError, "extended local wait"):
                self.inspect(local_signal_wait_selection=replay)
        self.assert_no_dispatch()

    def test_cancel_during_authorization_stops_the_uncommitted_send(self):
        selection = self.select()

        def cancel_then_authorize():
            self.assertFalse(self.client._prepared_lock.locked())
            self.assertTrue(self.client.cancel_local_signal_wait(selection))
            return True

        self.authorize.side_effect = cancel_then_authorize
        with self.assertRaisesRegex(ProviderError, "extended local wait"):
            self.inspect(local_signal_wait_selection=selection)
        self.verifier.verify_model.assert_called_once()
        self.authorize.assert_called_once_with()
        self.transport.assert_not_called()

    def test_ineligible_provider_purpose_and_proof_cannot_select(self):
        for client, request, proof in (
            (self.client, self.client.prepare_request(None, self.context, purpose="historical_review"), self.proof),
            (self.client, self.prepared, replace(self.proof, capabilities=("tools",))),
            (self.client, self.prepared, replace(self.proof, endpoint="http://127.0.0.1:11435/api/chat")),
            (self.client, self.prepared, replace(self.proof, modality="vision")),
            (self.client, replace(self.prepared), self.proof),
        ):
            with self.subTest(purpose=request.purpose, proof_type=type(proof)):
                self.assertIs(client.can_extend_local_signal_wait(request, proof=proof), False)
                self.assertIsNone(client.select_local_signal_wait(request, proof=proof, preflight_is_current=self.current))

        config = ProviderConfig(
            "cloud", PROVIDER_DEFAULTS["openai"][1], "offline", "synthetic-test-key", provider="openai",
        )
        cloud = _MultimodalClient(config, self.transport)
        prepared = cloud.prepare_request(None, self.context)
        self.assertIs(cloud.can_extend_local_signal_wait(prepared, proof=self.proof), False)
        selection = self.select()
        self.assertIs(type(selection), LocalSignalWaitSelection)
        with self.assertRaisesRegex(ProviderError, "extended local wait"):
            cloud.inspect(None, self.context, confirmed=True, prepared_request=prepared,
                          local_signal_wait_selection=selection)

        historical = self.client.prepare_request(None, self.context, purpose="historical_review")
        with self.assertRaisesRegex(ProviderError, "extended local wait"):
            self.inspect(historical, purpose="historical_review", local_signal_wait_selection=selection)
        self.assert_no_dispatch()

    @unittest.skipIf(Image is None, "Vision checks require Pillow")
    def test_local_vision_cannot_select_or_use_local_text_wait(self):
        selection = self.select()
        vision_config = replace(self.config, model="llava:7b", modality="vision")
        vision = _MultimodalClient(vision_config, self.transport, local_verifier=self.verifier)
        vision_proof = VerifiedLocalModel(
            LocalModelIdentity(vision_config.model, "b" * 64, 1024),
            ("completion", "vision"), "vision", vision_config.endpoint,
        )
        image = png()
        prepared = vision.prepare_request(image, self.context)
        self.assertIs(vision.can_extend_local_signal_wait(prepared, proof=vision_proof), False)
        self.assertIsNone(vision.select_local_signal_wait(
            prepared, proof=vision_proof, preflight_is_current=self.current,
        ))
        with self.assertRaisesRegex(ProviderError, "extended local wait"):
            vision.inspect(image, self.context, confirmed=True, prepared_request=prepared,
                           local_signal_wait_selection=selection)
        self.assert_no_dispatch()


class OllamaEndpointValidationTests(unittest.TestCase):
    def test_local_ollama_uses_metadata_endpoint_rules(self):
        endpoint = PROVIDER_DEFAULTS["ollama_local"][1]
        ProviderConfig("local", endpoint, "model:latest", provider="ollama_local").validate()
        for invalid in (
            endpoint + "/", endpoint.replace("/api/", "//api/"),
            endpoint.replace("/api/", "/../api/"), endpoint.replace("/api/", "/%2e/api/"),
        ):
            with self.subTest(endpoint=invalid):
                transport = Mock()
                with self.assertRaises(ProviderError):
                    _MultimodalClient(
                        ProviderConfig("local", invalid, "model:latest", provider="ollama_local"),
                        transport,
                    )
                transport.assert_not_called()

    def test_other_provider_defaults_remain_unchanged(self):
        expected = {
            "deepseek": ("cloud", "https://api.deepseek.com/chat/completions"),
            "anthropic": ("cloud", "https://api.anthropic.com/v1/messages"),
            "openai": ("cloud", "https://api.openai.com/v1/chat/completions"),
            "openrouter": ("cloud", "https://openrouter.ai/api/v1/chat/completions"),
            "moonshot": ("cloud", "https://api.moonshot.ai/v1/chat/completions"),
            "ollama_cloud": ("cloud", "https://ollama.com/api/chat"),
            "ollama_local": ("local", "http://127.0.0.1:11434/api/chat"),
            "custom": ("local", "http://127.0.0.1:11434/v1/chat/completions"),
        }
        for provider, defaults in expected.items():
            with self.subTest(provider=provider):
                self.assertEqual(provider_defaults(provider), defaults)
        ProviderConfig(
            "cloud", "https://ollama.com/api/chat/", "model:latest",
            "offline-test-key", "ollama_cloud",
        ).validate()
        ProviderConfig(
            "local", "http://127.0.0.1:11434/v1/chat/completions/", "model:latest",
            provider="custom",
        ).validate()


# OpenAI-Codex_AppReady49_SC01

if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
# Signature: OpenAI-Codex_Source_Code_04
# Signature: OpenAI-Codex_SourceCode03
