"""Offline secret-redaction contract tests. OpenAI-Codex_beta_protocol."""

import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.privacy.secret_redaction import redact_configured_secrets


class SecretRedactionTests(unittest.TestCase):
    def test_redacts_service_model_review_and_exception_text_without_mutating_input(self):
        fake_secret = "fake_sk_beta35_73a1"
        value = {
            "service_response": {"message": f"Provider echoed {fake_secret}."},
            "model": {"api_key": fake_secret, "name": "offline-model"},
            "human_review": {"reason": f"I saw {fake_secret}, then {fake_secret}."},
            "exception": {"message": f"Request failed for {fake_secret}."},
        }
        original = copy.deepcopy(value)

        result = redact_configured_secrets(value, (fake_secret,))

        self.assertEqual(value, original)
        self.assertIsNot(result, value)
        self.assertIsNot(result["model"], value["model"])
        self.assertEqual(result["service_response"]["message"], "Provider echoed [REDACTED].")
        self.assertEqual(result["model"]["api_key"], "[REDACTED]")
        self.assertEqual(result["model"]["name"], "offline-model")
        self.assertEqual(result["human_review"]["reason"], "I saw [REDACTED], then [REDACTED].")
        self.assertEqual(result["exception"]["message"], "Request failed for [REDACTED].")
        json.dumps(result, ensure_ascii=False, allow_nan=False)

    def test_redacts_repeated_overlapping_and_different_length_secrets_once(self):
        secrets = ("abc", "abcd", "bcd", "abc", "")
        marker = redact_configured_secrets("abcd", secrets)
        result = redact_configured_secrets("xabcd|abc|bcd|abcabc", secrets)

        self.assertEqual(result, f"x{marker}|{marker}|{marker}|{marker}{marker}")
        self.assertNotIn("abcd", result)
        self.assertNotIn("abc", result)
        self.assertNotIn("bcd", result)

    def test_uses_a_safe_marker_when_secret_matches_or_overlaps_default_marker(self):
        for fake_secret in ("[REDACTED]", "REDACTED", "["):
            with self.subTest(secret=fake_secret):
                result = redact_configured_secrets(
                    {"value": fake_secret, fake_secret: fake_secret}, (fake_secret,),
                )
                sanitized_key = next(key for key in result if key != "value")
                self.assertNotEqual(sanitized_key, fake_secret)
                self.assertNotIn(fake_secret, sanitized_key)
                self.assertNotIn(fake_secret, result["value"])

    def test_redaction_marker_cannot_recreate_a_secret_across_a_replacement(self):
        secrets = ("TOKEN", "leftright")
        result = redact_configured_secrets("leftTOKENright", secrets)

        self.assertNotIn("TOKEN", result)
        self.assertNotIn("leftright", result)
        self.assertEqual(result, f"left{redact_configured_secrets('TOKEN', secrets)}right")

    def test_rejects_dictionary_key_collisions_without_mutating_or_echoing_secrets(self):
        fake_secrets = ("fake_token_a", "fake_token_b")
        value = {fake_secrets[0]: "first", fake_secrets[1]: "second"}
        original = copy.deepcopy(value)

        with self.assertRaisesRegex(ValueError, "key collision") as caught:
            redact_configured_secrets(value, fake_secrets)

        self.assertEqual(value, original)
        for fake_secret in fake_secrets:
            self.assertNotIn(fake_secret, str(caught.exception))

    def test_rejects_collision_with_an_existing_redaction_marker_key(self):
        fake_secret = "fake_api_key"
        marker = redact_configured_secrets(fake_secret, (fake_secret,))
        value = {fake_secret: "credential", marker: "existing"}
        original = copy.deepcopy(value)

        with self.assertRaisesRegex(ValueError, "key collision") as caught:
            redact_configured_secrets(value, (fake_secret,))

        self.assertEqual(value, original)
        self.assertNotIn(fake_secret, str(caught.exception))

    def test_ignores_empty_values_and_preserves_json_scalars_and_normal_text(self):
        value = {
            "none": None, "empty": "", "boolean": True, "integer": 7,
            "float": 1.25, "unknown": "unknown", "normal": "safe text",
        }

        self.assertIsNone(redact_configured_secrets(None, (None, "")))
        self.assertEqual(redact_configured_secrets("", (None, "")), "")
        self.assertEqual(redact_configured_secrets(value, (None, "")), value)
        self.assertEqual(redact_configured_secrets(value, None), value)

    def test_accepts_unicode_and_matches_exact_codepoints_only(self):
        secret = "私密🔐"
        value = {"text": f"可見內容 {secret}。", "lookalike": "e\u0301"}

        result = redact_configured_secrets(value, (secret,))

        self.assertNotIn(secret, result["text"])
        self.assertEqual(result["text"], "可見內容 [REDACTED]。")
        self.assertEqual(result["lookalike"], "e\u0301")

    def test_rejects_incompatible_data_and_circular_references(self):
        cyclic = []
        cyclic.append(cyclic)
        cases = (
            {"bad": {"not", "json"}},
            {1: "non-text key"},
            {"bad": float("nan")},
            {"bad": float("inf")},
            ("tuple",),
            b"bytes",
            cyclic,
        )
        for index, value in enumerate(cases):
            with self.subTest(case=index), self.assertRaises(ValueError) as caught:
                redact_configured_secrets(value, ("fake_value",))
            self.assertNotIn("fake_value", str(caught.exception))
        self.assertIs(cyclic[0], cyclic)

    def test_rejects_invalid_secret_configuration_without_echoing_values(self):
        fake_secret = "fake_configured_secret"
        with self.assertRaises(ValueError) as caught:
            redact_configured_secrets({"value": fake_secret}, (fake_secret, 42))
        self.assertNotIn(fake_secret, str(caught.exception))

    def test_rejects_malformed_unicode_without_echoing_configured_secrets(self):
        fake_secret = "fake_unicode_key"
        malformed_text = "invalid " + chr(0xD800)

        with self.assertRaises(ValueError) as caught_value:
            redact_configured_secrets({"message": malformed_text}, (fake_secret,))
        self.assertNotIn(fake_secret, str(caught_value.exception))

        with self.assertRaises(ValueError) as caught_secret:
            redact_configured_secrets({"value": "safe"}, (fake_secret, malformed_text))
        self.assertNotIn(fake_secret, str(caught_secret.exception))

    def test_does_not_retain_secrets_between_calls(self):
        fake_secret = "fake_ephemeral_key"
        redacted = redact_configured_secrets({"value": fake_secret}, (fake_secret,))

        self.assertNotIn(fake_secret, redacted["value"])
        self.assertEqual(
            redact_configured_secrets({"value": fake_secret}, ()),
            {"value": fake_secret},
        )


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
