"""Offline contract tests for local/cloud multimodal assistance. OpenAI-Codex."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker.ai_assist import (
    ActionSuggestion,
    MultimodalClient,
    ProviderConfig,
    ProviderError,
    PROVIDER_DEFAULTS,
    ReviewLedger,
    add_accepted_action_label,
    payload_preview,
    provider_defaults,
)
from shadowplayer_worker.play_style import PlayStyle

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


def png():
    from io import BytesIO

    output = BytesIO()
    Image.new("RGB", (480, 300), "#102030").save(output, format="PNG")
    return output.getvalue()


def envelope(content):
    return json.dumps({"choices": [{"message": {"content": json.dumps(content)}}]}).encode()


@unittest.skipIf(Image is None, "Image checks require Pillow")
class ProviderTests(unittest.TestCase):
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
                result = MultimodalClient(config, transport).inspect(
                    image, {"dx": 14, "dy": 72}, confirmed=True,
                )
                request = transport.call_args.args[0]
                body = json.loads(request.data)
                self.assertEqual(request.full_url, endpoint)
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
                    self.assertEqual(body["messages"][0]["role"], "user")
                    self.assertEqual(body["messages"][0]["content"][1]["type"], "image")
                    self.assertEqual(body["messages"][0]["content"][1]["source"]["media_type"], "image/png")
                elif provider in ("ollama_cloud", "ollama_local"):
                    self.assertIs(body["stream"], False)
                    self.assertEqual(body["format"], "json")
                    self.assertEqual(bool(body["messages"][1].get("images")), modality == "vision")
                elif modality == "vision":
                    self.assertIn("data:image/png;base64,", body["messages"][1]["content"][1]["image_url"]["url"])
                else:
                    self.assertIsInstance(body["messages"][1]["content"], str)
                    self.assertNotIn(b"data:image", request.data)
                    self.assertNotIn(b"image_url", request.data)
                    self.assertNotIn(b'"images"', request.data)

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
            with self.subTest(model=model), self.assertRaisesRegex(ProviderError, "cloud-tagged"):
                ProviderConfig(
                    "local", "http://127.0.0.1:11434/api/chat", model,
                    provider="ollama_local", modality="text",
                ).validate()
        ProviderConfig(
            "local", "http://127.0.0.1:11434/api/chat", "llava:7b",
            provider="ollama_local", modality="vision",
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
            __import__("shadowplayer_worker.ai_assist", fromlist=["_RejectRedirects"])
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
        from shadowplayer_worker import ai_assist

        ledger = ReviewLedger()
        ledger.record(ActionSuggestion("left", "Visible object is left.", .9), True,
                      "I checked the object.")
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "reviews.json"
            with patch.object(ai_assist.os, "fsync", side_effect=OSError("simulated")):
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

if __name__ == "__main__":
    unittest.main()
