"""Synthetic checks for Ollama local metadata gating. OpenAI-Codex."""

import ast
import http.client
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

before_imports = frozenset(sys.modules)
from shadowplayer_worker.providers.ollama_local import (
    MAX_METADATA_BYTES, MAX_SHOW_BYTES, MAX_TIMEOUT_SECONDS,
    LocalModelIdentity, OllamaLocalClient, OllamaLocalDiagnosticReason,
    OllamaLocalError, OllamaLocalErrorCode,
)
ollama_imported_modules = frozenset(sys.modules) - before_imports


ENDPOINT = "http://127.0.0.1:11434/api/chat"
MODEL = "llava:7b"
DIGEST = "a" * 64


def tags_payload(*rows):
    return json.dumps({"models": list(rows)}, separators=(",", ":")).encode()


def tag(name=MODEL, *, digest=DIGEST, size=1024, model=None, details=None):
    row = {"name": name, "model": name if model is None else model,
           "digest": digest, "size": size}
    if details is not None:
        row["details"] = details
    return row


def show_payload(model=MODEL, capabilities=("completion", "vision"), **extra):
    result = {"model": model, "capabilities": list(capabilities), **extra}
    return json.dumps(result, separators=(",", ":")).encode()


class FakeMetadataTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, url, body, timeout, response_limit):
        self.calls.append((url, body, timeout, response_limit))
        if not self.responses:
            raise AssertionError("Unexpected metadata request")
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class FakeHTTPResponse:
    def __init__(self, body, *, status=200, content_type="application/json"):
        self.body, self.status, self.content_type = body, status, content_type
        self.read_limits = []

    def getheader(self, name, default=""):
        return self.content_type if name.casefold() == "content-type" else default

    def read(self, limit):
        self.read_limits.append(limit)
        return self.body[:limit]


class FakeHTTPConnection:
    def __init__(self, host, port, timeout):
        self.host, self.port, self.timeout = host, port, timeout
        self.requests = []
        self.closed = False
        self.response = None
        self.request_error = None

    def request(self, method, target, *, body, headers):
        self.requests.append((method, target, body, dict(headers)))
        if self.request_error is not None:
            raise self.request_error

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


class DisabledOllamaTransportTests(unittest.TestCase):
    # OpenAI-Codex_SourceCode02: Listing and verification must not open a connection.
    def test_default_metadata_transport_is_blocked(self):
        from shadowplayer_worker.providers import AI_ASSIST_AVAILABLE

        self.assertIs(AI_ASSIST_AVAILABLE, False)
        with patch("shadowplayer_worker.providers.ollama_local.http.client.HTTPConnection") as connection:
            client = OllamaLocalClient()
            for operation in (
                lambda: client.list_models(ENDPOINT),
                lambda: client.verify_model(ENDPOINT, MODEL, "text"),
            ):
                with self.assertRaisesRegex(OllamaLocalError, "AI assist is not available") as raised:
                    operation()
                self.assertIs(raised.exception.code, OllamaLocalErrorCode.REQUEST_INVALID)
            connection.assert_not_called()


class OllamaLocalMetadataTests(unittest.TestCase):
    def test_import_does_not_load_tk_or_pillow(self):
        self.assertNotIn("tkinter", ollama_imported_modules)
        self.assertFalse(any(name == "PIL" or name.startswith("PIL.")
                             for name in ollama_imported_modules))
        source = Path(__file__).resolve().parents[3] / "src/python/shadowplayer_worker/providers/ollama_local.py"
        module = ast.parse(source.read_text(encoding="utf-8"))
        imports = [node for node in ast.walk(module)
                   if isinstance(node, (ast.Import, ast.ImportFrom))]
        imported = {alias.name.split(".", 1)[0] for node in imports
                    for alias in getattr(node, "names", ())}
        imported.update(node.module.split(".", 1)[0] for node in imports
                        if isinstance(node, ast.ImportFrom) and node.module)
        self.assertNotIn("tkinter", imported)
        self.assertNotIn("PIL", imported)

    def test_listing_filters_remote_and_ambiguous_rows_without_selecting(self):
        rows = (
            tag("local/model:latest"),
            tag("service/cloud-model:latest"),
            tag("remote-name", details={"remote_host": "example"}),
            tag("mismatch", model="different"),
            tag("duplicate"),
            tag("duplicate", digest="b" * 64),
        )
        transport = FakeMetadataTransport([tags_payload(*rows)])
        listing = OllamaLocalClient(transport).list_models(ENDPOINT)
        self.assertEqual(tuple(item.name for item in listing.models), (
            "local/model:latest", "service/cloud-model:latest",
        ))
        self.assertEqual(listing.omitted_count, 4)
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(transport.calls[0][0], "http://127.0.0.1:11434/api/tags")
        self.assertIsNone(transport.calls[0][1])

    def test_remote_or_malformed_same_name_invalidates_otherwise_valid_row(self):
        for other in (
            tag(MODEL, details={"remote_model": "cloud-upstream"}),
            tag(MODEL, digest="not-a-digest"),
        ):
            with self.subTest(other=other):
                listing = OllamaLocalClient(FakeMetadataTransport([
                    tags_payload(tag(), other),
                ])).list_models(ENDPOINT)
                self.assertEqual(listing.models, ())

    def test_casefold_duplicates_are_ambiguous_but_cloud_substrings_are_not(self):
        listing = OllamaLocalClient(FakeMetadataTransport([
            tags_payload(tag(), tag("LLAVA:7B")),
        ])).list_models(ENDPOINT)
        self.assertEqual(listing.models, ())
        ordinary = OllamaLocalClient(FakeMetadataTransport([
            tags_payload(tag("cloudpickle:latest"), tag("foo-cloud-model:latest")),
        ])).list_models(ENDPOINT)
        self.assertEqual(tuple(item.name for item in ordinary.models), (
            "cloudpickle:latest", "foo-cloud-model:latest",
        ))

    def test_verification_checks_current_identity_and_capability_before_chat_stage(self):
        transport = FakeMetadataTransport([
            tags_payload(tag()), show_payload(),
        ])
        verified = OllamaLocalClient(transport).verify_model(ENDPOINT, MODEL, "vision")
        self.assertEqual(verified.identity, LocalModelIdentity(MODEL, DIGEST, 1024))
        self.assertEqual(set(verified.capabilities), {"completion", "vision"})
        self.assertEqual([url for url, *_ in transport.calls], [
            "http://127.0.0.1:11434/api/tags", "http://127.0.0.1:11434/api/show",
        ])
        self.assertEqual(json.loads(transport.calls[1][1]), {"model": MODEL})
        self.assertEqual(transport.calls[1][2:], (MAX_TIMEOUT_SECONDS, MAX_SHOW_BYTES))
        self.assertEqual(verified.endpoint, ENDPOINT)

    def test_official_show_shape_without_model_accepts_known_extra_capabilities(self):
        raw = json.dumps({
            "capabilities": ["completion", "vision", "thinking", "audio"],
            "model_info": {"family": "synthetic", "parameter_size": "8B"},
            "details": {"format": "gguf"},
        }).encode()
        verified = OllamaLocalClient(FakeMetadataTransport([
            tags_payload(tag()), raw,
        ])).verify_model(ENDPOINT, MODEL, "vision")
        self.assertEqual(verified.identity.name, MODEL)
        self.assertIn("thinking", verified.capabilities)
        self.assertIn("audio", verified.capabilities)

    def test_endpoint_subpath_and_port_are_preserved(self):
        endpoint = "http://[::1]:22110/ollama/api/chat"
        transport = FakeMetadataTransport([tags_payload(tag())])
        listing = OllamaLocalClient(transport).list_models(endpoint)
        self.assertEqual(len(listing.models), 1)
        self.assertEqual(transport.calls[0][0], "http://[::1]:22110/ollama/api/tags")

    def test_endpoint_rejects_non_loopback_dns_credentials_and_ambiguous_paths(self):
        invalid = (
            "http://localhost:11434/api/chat",
            "http://192.168.1.4:11434/api/chat",
            "https://127.0.0.1:11434/api/chat",
            "http://user:pass@127.0.0.1:11434/api/chat",
            "http://127.0.0.1:11434/api/chat?token=secret",
            "http://127.0.0.1:11434/prefix/../api/chat",
            "http://127.0.0.1:11434//api/chat",
            "http://127.0.0.1:11434/prefix/%2e%2e/api/chat",
            "http://127.0.0.1:11434/v1/chat/completions",
            "http://127.0.0.1:0/api/chat",
        )
        for endpoint in invalid:
            with self.subTest(endpoint=endpoint):
                transport = Mock()
                with self.assertRaises(OllamaLocalError):
                    OllamaLocalClient(transport).list_models(endpoint)
                transport.assert_not_called()

    def test_cloud_or_remote_selection_is_rejected_before_show(self):
        for model, row in (
            ("foo:cloud", tag("foo:cloud")),
            ("foo:latest", tag("foo:latest", details={"nested": {"remote_model": "upstream"}})),
        ):
            with self.subTest(model=model):
                transport = FakeMetadataTransport([tags_payload(row)])
                with self.assertRaises(OllamaLocalError):
                    OllamaLocalClient(transport).verify_model(ENDPOINT, model, "text")
                self.assertEqual(len(transport.calls), 0 if "cloud" in model else 1)

    def test_cloud_aliases_are_never_discovered_or_verified(self):
        aliases = (
            "cloud", "cloud:latest", "Cloud:Latest",
            "model-cloud", "model-cloud:latest",
            "ns/model-cloud", "ns/model-CLOUD:Latest",
            "registry.example:5000/ns/model-cloud:latest",
        )
        ordinary_names = (
            "mycloud:local", "cloud.example:5b", "local:cloudy",
            "model-cloud:8b", "team-cloud/model:latest",
            "registry-cloud:5000/team-cloud/model:latest",
        )
        listing = OllamaLocalClient(FakeMetadataTransport([
            tags_payload(*(tag(name) for name in aliases + ordinary_names)),
        ])).list_models(ENDPOINT)
        self.assertEqual(tuple(item.name for item in listing.models), ordinary_names)
        self.assertEqual(listing.omitted_count, len(aliases))

        for name in aliases:
            with self.subTest(name=name):
                transport = Mock()
                with self.assertRaises(OllamaLocalError) as raised:
                    OllamaLocalClient(transport).verify_model(ENDPOINT, name, "text")
                self.assertIs(raised.exception.code, OllamaLocalErrorCode.REQUEST_INVALID)
                transport.assert_not_called()

    def test_only_unique_unqualified_to_latest_mapping_is_allowed(self):
        transport = FakeMetadataTransport([
            tags_payload(tag("namespace/model:latest")), show_payload(model="namespace/model:latest"),
        ])
        verified = OllamaLocalClient(transport).verify_model(
            ENDPOINT, "namespace/model", "text",
        )
        self.assertEqual(verified.identity.name, "namespace/model:latest")
        self.assertEqual(json.loads(transport.calls[1][1]), {"model": "namespace/model:latest"})
        for names in (("namespace/model:8b",), ("namespace/model:latest", "namespace/model")):
            with self.subTest(names=names):
                transport = FakeMetadataTransport([tags_payload(*(tag(name) for name in names))])
                with self.assertRaises(OllamaLocalError):
                    OllamaLocalClient(transport).verify_model(
                        ENDPOINT, "namespace/model", "text",
                    )

    def test_exact_case_and_positive_size_are_required(self):
        for requested, row in (("LLAVA:7B", tag()), (MODEL, tag(size=0))):
            with self.subTest(requested=requested, size=row["size"]):
                transport = FakeMetadataTransport([tags_payload(row)])
                with self.assertRaises(OllamaLocalError):
                    OllamaLocalClient(transport).verify_model(ENDPOINT, requested, "text")

    def test_digest_change_since_explicit_selection_rejects(self):
        selected = LocalModelIdentity(MODEL, DIGEST, 1024)
        transport = FakeMetadataTransport([tags_payload(tag(digest="b" * 64))])
        with self.assertRaisesRegex(OllamaLocalError, "changed"):
            OllamaLocalClient(transport).verify_model(
                ENDPOINT, MODEL, "text", expected_identity=selected,
            )
        self.assertEqual(len(transport.calls), 1)

    def test_text_requires_completion_and_vision_requires_vision(self):
        for modality, capabilities in (
            ("text", ("vision",)),
            ("vision", ("completion",)),
        ):
            with self.subTest(modality=modality):
                transport = FakeMetadataTransport([tags_payload(tag()), show_payload(capabilities=capabilities)])
                with self.assertRaisesRegex(OllamaLocalError, "does not support"):
                    OllamaLocalClient(transport).verify_model(ENDPOINT, MODEL, modality)

        thinking = FakeMetadataTransport([
            tags_payload(tag()),
            json.dumps({"capabilities": ["completion", "vision", "thinking"],
                        "model_info": {"family": "synthetic"}}).encode(),
        ])
        verified = OllamaLocalClient(thinking).verify_model(ENDPOINT, MODEL, "vision")
        self.assertIn("thinking", verified.capabilities)

    def test_missing_ambiguous_or_unsafe_show_metadata_is_rejected(self):
        invalid_shows = (
            json.dumps({"model": MODEL}).encode(),
            show_payload(model="another:model"),
            show_payload(extra={"nested": {"remote_host": "upstream"}}),
            show_payload(capabilities=("completion", "vision", "bad capability")),
            show_payload(capabilities=("completion", "completion")),
            b'{"model":"llava:7b","model":"other","capabilities":["completion"]}',
            b'{"model":"llava:7b","capabilities":["completion"],"x":NaN}',
        )
        for raw in invalid_shows:
            with self.subTest(raw=raw[:50]):
                transport = FakeMetadataTransport([tags_payload(tag()), raw])
                with self.assertRaises(OllamaLocalError):
                    OllamaLocalClient(transport).verify_model(ENDPOINT, MODEL, "text")

    def test_invalid_json_and_unbounded_tag_lists_fail_closed(self):
        invalid = (
            b'{"models":[],"models":[]}',
            b'{"models":[{"size":' + b"9" * 5000 + b"]}",
            b'{"models":[' + b'{' * 30 + b'"name":"x"' + b'}' * 30 + b"]}",
            b"{" + b" " * MAX_METADATA_BYTES,
        )
        for raw in invalid:
            with self.subTest(length=len(raw)):
                transport = FakeMetadataTransport([raw])
                with self.assertRaises(OllamaLocalError):
                    OllamaLocalClient(transport).list_models(ENDPOINT)
        too_many = tags_payload(*(tag(f"model-{index}") for index in range(513)))
        with self.assertRaisesRegex(OllamaLocalError, "limit"):
            OllamaLocalClient(FakeMetadataTransport([too_many])).list_models(ENDPOINT)

    def test_stale_metadata_callbacks_stop_before_next_request(self):
        for responses, current_after in (([tags_payload(tag()), show_payload()], [True, False]),
                                          ([tags_payload(tag())], [False])):
            transport = FakeMetadataTransport(responses)
            states = iter(current_after)
            with self.subTest(current_after=current_after):
                with self.assertRaisesRegex(OllamaLocalError, "outdated"):
                    OllamaLocalClient(transport).verify_model(
                        ENDPOINT, MODEL, "text", is_current=lambda: next(states),
                    )
                self.assertLessEqual(len(transport.calls), 2)

    @patch("shadowplayer_worker.providers.AI_ASSIST_AVAILABLE", True)
    def test_transport_has_no_proxy_auth_or_redirect_behavior_and_bounds_reads(self):
        response = FakeHTTPResponse(tags_payload(tag()))
        connection = FakeHTTPConnection("unused", 0, 0)
        connection.response = response
        with patch("shadowplayer_worker.providers.ollama_local.http.client.HTTPConnection", return_value=connection):
            result = OllamaLocalClient().list_models(ENDPOINT)
        self.assertEqual(len(result.models), 1)
        method, target, body, headers = connection.requests[0]
        self.assertEqual((method, target, body), ("GET", "/api/tags", None))
        self.assertEqual(headers, {"Accept": "application/json"})
        self.assertNotIn("Authorization", headers)
        self.assertEqual(response.read_limits, [MAX_METADATA_BYTES + 1])
        self.assertTrue(connection.closed)

        redirect_response = FakeHTTPResponse(b'{"models":[]}', status=302)
        redirect_connection = FakeHTTPConnection("unused", 0, 0)
        redirect_connection.response = redirect_response
        with patch("shadowplayer_worker.providers.ollama_local.http.client.HTTPConnection", return_value=redirect_connection):
            with self.assertRaises(OllamaLocalError) as rejected_status:
                OllamaLocalClient().list_models(ENDPOINT)
        self.assertIs(rejected_status.exception.code, OllamaLocalErrorCode.METADATA_UNAVAILABLE)
        self.assertEqual(len(redirect_connection.requests), 1)
        self.assertTrue(redirect_connection.closed)

        invalid_content = FakeHTTPResponse(b"{}", content_type="text/plain")
        invalid_connection = FakeHTTPConnection("unused", 0, 0)
        invalid_connection.response = invalid_content
        with patch("shadowplayer_worker.providers.ollama_local.http.client.HTTPConnection", return_value=invalid_connection):
            with self.assertRaises(OllamaLocalError) as invalid_metadata:
                OllamaLocalClient().list_models(ENDPOINT)
        self.assertIs(invalid_metadata.exception.code, OllamaLocalErrorCode.METADATA_INVALID)
        self.assertEqual(invalid_content.read_limits, [])
        self.assertTrue(invalid_connection.closed)

        private_detail = "synthetic-private-transport-detail"
        for failure, expected in (
                (TimeoutError(private_detail), OllamaLocalErrorCode.METADATA_TIMEOUT),
                (OSError(private_detail), OllamaLocalErrorCode.METADATA_UNAVAILABLE)):
            failed_connection = FakeHTTPConnection("unused", 0, 0)
            failed_connection.request_error = failure
            with patch("shadowplayer_worker.providers.ollama_local.http.client.HTTPConnection",
                       return_value=failed_connection):
                with self.assertRaises(OllamaLocalError) as transport_error:
                    OllamaLocalClient().list_models(ENDPOINT)
            self.assertIs(transport_error.exception.code, expected)
            self.assertNotIn(private_detail, str(transport_error.exception))
            self.assertTrue(failed_connection.closed)

    # OpenAI-Codex_SourceCode02: Exercise only the isolated HTTP response fixture.
    @patch("shadowplayer_worker.providers.AI_ASSIST_AVAILABLE", True)
    def test_success_status_still_rejects_oversized_or_ambiguous_json(self):
        for body in (b" " * (MAX_METADATA_BYTES + 1), b'{"models":[],"models":[]}'):
            with self.subTest(body_bytes=len(body)):
                response = FakeHTTPResponse(body, content_type="application/json; charset=utf-8")
                connection = FakeHTTPConnection("unused", 0, 0)
                connection.response = response
                with (
                    patch("shadowplayer_worker.providers.ollama_local.http.client.HTTPConnection",
                          return_value=connection),
                    self.assertRaises(OllamaLocalError) as rejected,
                ):
                    OllamaLocalClient().list_models(ENDPOINT)
                self.assertIs(rejected.exception.code, OllamaLocalErrorCode.METADATA_INVALID)
                self.assertIs(rejected.exception.diagnostic_reason, OllamaLocalDiagnosticReason.RESPONSE_INVALID)
                self.assertEqual(response.read_limits, [MAX_METADATA_BYTES + 1])
                self.assertTrue(connection.closed)

    def test_metadata_outcomes_have_stable_codes_without_echoing_private_details(self):
        secret = "synthetic-private-detail"
        cases = (
            (TimeoutError(secret), OllamaLocalErrorCode.METADATA_TIMEOUT),
            (OSError(secret), OllamaLocalErrorCode.METADATA_UNAVAILABLE),
            (RuntimeError(secret), OllamaLocalErrorCode.CHECK_UNKNOWN),
        )
        for failure, expected in cases:
            with self.subTest(expected=expected):
                with self.assertRaises(OllamaLocalError) as raised:
                    OllamaLocalClient(FakeMetadataTransport([failure])).list_models(ENDPOINT)
                self.assertIs(raised.exception.code, expected)
                self.assertNotIn(secret, str(raised.exception))

        with self.assertRaises(OllamaLocalError) as malformed:
            OllamaLocalClient(FakeMetadataTransport([b"not-json"])).list_models(ENDPOINT)
        self.assertIs(malformed.exception.code, OllamaLocalErrorCode.METADATA_INVALID)

    def test_model_rejection_and_expired_state_have_distinct_codes(self):
        rejected = FakeMetadataTransport([
            tags_payload(tag()), show_payload(model="renamed:model"),
        ])
        with self.assertRaises(OllamaLocalError) as model_error:
            OllamaLocalClient(rejected).verify_model(ENDPOINT, MODEL, "text")
        self.assertIs(model_error.exception.code, OllamaLocalErrorCode.MODEL_REJECTED)

        unsupported = FakeMetadataTransport([
            tags_payload(tag()), show_payload(capabilities=("vision",)),
        ])
        with self.assertRaises(OllamaLocalError) as capability_error:
            OllamaLocalClient(unsupported).verify_model(ENDPOINT, MODEL, "text")
        self.assertIs(capability_error.exception.code, OllamaLocalErrorCode.MODEL_REJECTED)

        states = iter((True, False))
        stale = FakeMetadataTransport([tags_payload(tag())])
        with self.assertRaises(OllamaLocalError) as stale_error:
            OllamaLocalClient(stale).verify_model(
                ENDPOINT, MODEL, "text", is_current=lambda: next(states),
            )
        self.assertIs(stale_error.exception.code, OllamaLocalErrorCode.STATE_EXPIRED)
        self.assertEqual(len(stale.calls), 1)

        def unknown_state():
            raise RuntimeError("synthetic private state detail")
        unknown = FakeMetadataTransport([tags_payload(tag())])
        with self.assertRaises(OllamaLocalError) as unknown_error:
            OllamaLocalClient(unknown).verify_model(
                ENDPOINT, MODEL, "text", is_current=unknown_state,
            )
        self.assertIs(unknown_error.exception.code, OllamaLocalErrorCode.CHECK_UNKNOWN)
        self.assertEqual(unknown.calls, [])

    def test_transport_errors_never_echo_service_or_secret_text(self):
        secret = "synthetic-private-token"
        transport = FakeMetadataTransport([RuntimeError(secret)])
        with self.assertRaises(OllamaLocalError) as raised:
            OllamaLocalClient(transport).list_models(ENDPOINT)
        self.assertNotIn(secret, str(raised.exception))


    @patch("shadowplayer_worker.providers.AI_ASSIST_AVAILABLE", True)
    def test_diagnostic_reasons_distinguish_metadata_transport_http_and_payload(self):
        private_detail = "synthetic-private-model-and-response-detail"
        cases = (
            (
                TimeoutError(private_detail), OllamaLocalErrorCode.METADATA_TIMEOUT,
                OllamaLocalDiagnosticReason.TIMED_OUT,
            ),
            (
                OSError(private_detail), OllamaLocalErrorCode.METADATA_UNAVAILABLE,
                OllamaLocalDiagnosticReason.CONNECTION_FAILED,
            ),
            (
                RuntimeError(private_detail), OllamaLocalErrorCode.CHECK_UNKNOWN,
                OllamaLocalDiagnosticReason.CHECK_UNKNOWN,
            ),
            (
                ("not-json-" + private_detail).encode(), OllamaLocalErrorCode.METADATA_INVALID,
                OllamaLocalDiagnosticReason.RESPONSE_INVALID,
            ),
            (
                b"x" * (MAX_METADATA_BYTES + 1), OllamaLocalErrorCode.METADATA_INVALID,
                OllamaLocalDiagnosticReason.RESPONSE_INVALID,
            ),
        )
        messages = []
        for response, expected_code, expected_reason in cases:
            transport = FakeMetadataTransport([response])
            with self.assertRaises(OllamaLocalError) as raised:
                OllamaLocalClient(transport).list_models(ENDPOINT)
            error = raised.exception
            self.assertIs(error.code, expected_code)
            self.assertIs(error.diagnostic_reason, expected_reason)
            self.assertNotIn(private_detail, str(error))
            self.assertNotIn(ENDPOINT, str(error))
            self.assertNotIn(MODEL, str(error))
            self.assertEqual(len(transport.calls), 1)
            self.assertFalse(any("/api/chat" in call[0] for call in transport.calls))
            messages.append(str(error))
        self.assertGreaterEqual(len(set(messages)), 4)

        # OpenAI-Codex_SourceCode01: a slow error body cannot override the HTTP status.
        response = FakeHTTPResponse(b"{}", status=503)
        response.read = Mock(side_effect=TimeoutError(private_detail))
        response.getheader = Mock(side_effect=AssertionError("Unexpected error header access"))
        connection = FakeHTTPConnection("unused", 0, 0)
        connection.response = response
        with patch(
            "shadowplayer_worker.providers.ollama_local.http.client.HTTPConnection",
            return_value=connection,
        ):
            with self.assertRaises(OllamaLocalError) as rejected:
                OllamaLocalClient().list_models(ENDPOINT)
        self.assertIs(rejected.exception.code, OllamaLocalErrorCode.METADATA_UNAVAILABLE)
        self.assertIs(rejected.exception.diagnostic_reason, OllamaLocalDiagnosticReason.HTTP_REJECTED)
        self.assertNotIn(ENDPOINT, str(rejected.exception))
        self.assertNotIn(MODEL, str(rejected.exception))
        self.assertNotIn("503", str(rejected.exception))
        self.assertNotIn(private_detail, str(rejected.exception))
        self.assertEqual(len(connection.requests), 1)
        self.assertEqual(connection.requests[0][:3], ("GET", "/api/tags", None))
        self.assertTrue(connection.closed)
        response.read.assert_not_called()
        response.getheader.assert_not_called()
        self.assertTrue(connection.closed)

    @patch("shadowplayer_worker.providers.AI_ASSIST_AVAILABLE", True)
    def test_http_framing_failure_classification_matches_at_both_metadata_layers(self):
        # OpenAI-Codex_SourceCode05: exercise both concrete HTTP and injected transports.
        private = "synthetic-private-http-frame"
        invalid = (OllamaLocalErrorCode.METADATA_INVALID, OllamaLocalDiagnosticReason.RESPONSE_INVALID)
        cases = (
            (http.client.BadStatusLine(private), invalid),
            (http.client.IncompleteRead(private.encode(), 9), invalid),
            (http.client.LineTooLong(private), invalid),
            (http.client.UnknownProtocol(private), invalid),
            (http.client.RemoteDisconnected(private), (
                OllamaLocalErrorCode.METADATA_UNAVAILABLE, OllamaLocalDiagnosticReason.CONNECTION_FAILED,
            )),
        )
        for failure, (code, reason) in cases:
            with self.subTest(failure=type(failure).__name__):
                response = FakeHTTPResponse(b"")
                connection = FakeHTTPConnection("unused", 0, 0)
                connection.response = response
                if isinstance(failure, http.client.IncompleteRead):
                    response.read = Mock(side_effect=failure)
                else:
                    connection.getresponse = Mock(side_effect=failure)
                transport = FakeMetadataTransport([failure])
                with patch(
                    "shadowplayer_worker.providers.ollama_local.http.client.HTTPConnection",
                    return_value=connection,
                ):
                    for client in (OllamaLocalClient(), OllamaLocalClient(transport)):
                        with self.assertRaises(OllamaLocalError) as raised:
                            client.verify_model(ENDPOINT, MODEL, "text")
                        self.assertIs(raised.exception.code, code)
                        self.assertIs(raised.exception.diagnostic_reason, reason)
                        for value in (private, ENDPOINT, MODEL):
                            self.assertNotIn(value, str(raised.exception))
                self.assertTrue(connection.closed)
                self.assertEqual([request[:3] for request in connection.requests], [("GET", "/api/tags", None)])
                self.assertEqual([call[0] for call in transport.calls], [ENDPOINT.replace("/chat", "/tags")])
                if isinstance(failure, http.client.IncompleteRead):
                    response.read.assert_called_once_with(MAX_METADATA_BYTES + 1)

    @patch("shadowplayer_worker.providers.AI_ASSIST_AVAILABLE", True)
    def test_http_short_fixed_length_body_is_rejected_even_if_it_parses_as_json(self):
        raw = tags_payload(tag())
        for expected_length in (len(raw), len(raw) + 7):
            with self.subTest(expected_length=expected_length):
                response = FakeHTTPResponse(raw)
                response.length = expected_length
                connection = FakeHTTPConnection("unused", 0, 0)
                connection.response = response
                with patch(
                    "shadowplayer_worker.providers.ollama_local.http.client.HTTPConnection",
                    return_value=connection,
                ):
                    if expected_length == len(raw):
                        listing = OllamaLocalClient().list_models(ENDPOINT)
                        self.assertEqual(tuple(item.name for item in listing.models), (MODEL,))
                    else:
                        with self.assertRaises(OllamaLocalError) as raised:
                            OllamaLocalClient().verify_model(ENDPOINT, MODEL, "text")
                        self.assertIs(raised.exception.code, OllamaLocalErrorCode.METADATA_INVALID)
                        self.assertIs(raised.exception.diagnostic_reason, OllamaLocalDiagnosticReason.RESPONSE_INVALID)
                        self.assertNotIn(MODEL, str(raised.exception))
                self.assertTrue(connection.closed)
                self.assertEqual(response.read_limits, [MAX_METADATA_BYTES + 1])
                self.assertEqual([request[:3] for request in connection.requests], [("GET", "/api/tags", None)])


    def test_tag_resolution_distinguishes_missing_ambiguous_and_filtered_lists(self):
        # OpenAI-Codex_SourceCode03: absence requires a complete, unfiltered list.
        missing = OllamaLocalDiagnosticReason.MODEL_NOT_FOUND
        ambiguous = OllamaLocalDiagnosticReason.MODEL_MATCH_AMBIGUOUS
        unverified = OllamaLocalDiagnosticReason.MODEL_NOT_UNIQUELY_VERIFIED
        cases = (
            (MODEL, (), missing),
            (MODEL, (tag("synthetic-other:1"),), missing),
            (MODEL, (tag(), tag()), ambiguous),
            (MODEL, (tag(), tag("LLAVA:7B", digest="b" * 64)), ambiguous),
            ("llava", (tag("llava"), tag("llava:latest")), ambiguous),
            ("llava", (tag("llava"), tag("LLAVA", digest="b" * 64), tag("llava:latest")), ambiguous),
            (MODEL, (tag(size=0),), unverified),
            (MODEL, (tag("synthetic-other:1", digest="synthetic-private"),), unverified),
        )
        for selected, rows, reason in cases:
            with self.subTest(selected=selected, reason=reason):
                transport = FakeMetadataTransport([tags_payload(*rows)])
                with self.assertRaises(OllamaLocalError) as raised:
                    OllamaLocalClient(transport).verify_model(ENDPOINT, selected, "text")
                self.assertIs(raised.exception.code, OllamaLocalErrorCode.MODEL_REJECTED)
                self.assertIs(raised.exception.diagnostic_reason, reason)
                self.assertEqual(len(transport.calls), 1)
                self.assertTrue(transport.calls[0][0].endswith("/api/tags"))
                for private in (MODEL, selected, ENDPOINT, "synthetic-other", "synthetic-private"):
                    self.assertNotIn(private, str(raised.exception))

    def test_single_verified_match_stays_usable_with_unrelated_withheld_entries(self):
        transport = FakeMetadataTransport([
            tags_payload(tag(), tag("synthetic-other:1", size=0)),
            show_payload(),
        ])
        result = OllamaLocalClient(transport).verify_model(ENDPOINT, MODEL, "text")
        self.assertEqual(result.identity.name, MODEL)
        self.assertEqual([call[0].rsplit("/", 1)[-1] for call in transport.calls], ["tags", "show"])

    def test_incomplete_model_list_is_not_reported_as_missing(self):
        transport = FakeMetadataTransport([b'{"models": ['])
        with self.assertRaises(OllamaLocalError) as raised:
            OllamaLocalClient(transport).verify_model(ENDPOINT, MODEL, "text")
        self.assertIs(raised.exception.code, OllamaLocalErrorCode.METADATA_INVALID)
        self.assertIs(raised.exception.diagnostic_reason, OllamaLocalDiagnosticReason.RESPONSE_INVALID)
        self.assertEqual([call[0].rsplit("/", 1)[-1] for call in transport.calls], ["tags"])

    def test_diagnostic_reasons_distinguish_model_identity_locality_and_capability(self):
        changed = FakeMetadataTransport([tags_payload(tag())])
        selected = LocalModelIdentity(MODEL, "b" * 64, 1024)
        with self.assertRaises(OllamaLocalError) as changed_error:
            OllamaLocalClient(changed).verify_model(
                ENDPOINT, MODEL, "text", expected_identity=selected,
            )
        self.assertIs(changed_error.exception.code, OllamaLocalErrorCode.MODEL_REJECTED)
        self.assertIs(
            changed_error.exception.diagnostic_reason,
            OllamaLocalDiagnosticReason.MODEL_IDENTITY_CHANGED,
        )
        self.assertEqual(len(changed.calls), 1)

        changed_show = FakeMetadataTransport([
            tags_payload(tag()), show_payload(model="synthetic-other-model"),
        ])
        with self.assertRaises(OllamaLocalError) as changed_show_error:
            OllamaLocalClient(changed_show).verify_model(ENDPOINT, MODEL, "text")
        self.assertIs(
            changed_show_error.exception.diagnostic_reason,
            OllamaLocalDiagnosticReason.MODEL_IDENTITY_CHANGED,
        )
        self.assertNotIn("synthetic-other-model", str(changed_show_error.exception))
        self.assertEqual(len(changed_show.calls), 2)

        locality = FakeMetadataTransport([
            tags_payload(tag()),
            show_payload(details={"remote_host": "synthetic-private-host"}),
        ])
        with self.assertRaises(OllamaLocalError) as locality_error:
            OllamaLocalClient(locality).verify_model(ENDPOINT, MODEL, "text")
        self.assertIs(locality_error.exception.code, OllamaLocalErrorCode.MODEL_REJECTED)
        self.assertIs(
            locality_error.exception.diagnostic_reason,
            OllamaLocalDiagnosticReason.LOCALITY_UNVERIFIED,
        )
        self.assertNotIn("synthetic-private-host", str(locality_error.exception))
        self.assertEqual(len(locality.calls), 2)

        malformed_show = FakeMetadataTransport([
            tags_payload(tag()),
            json.dumps({"model": MODEL, "capabilities": "completion"}).encode(),
        ])
        with self.assertRaises(OllamaLocalError) as malformed_error:
            OllamaLocalClient(malformed_show).verify_model(ENDPOINT, MODEL, "text")
        self.assertIs(
            malformed_error.exception.diagnostic_reason,
            OllamaLocalDiagnosticReason.RESPONSE_INVALID,
        )
        self.assertEqual(len(malformed_show.calls), 2)

        missing_capability = FakeMetadataTransport([
            tags_payload(tag()), show_payload(capabilities=("vision",)),
        ])
        with self.assertRaisesRegex(OllamaLocalError, "does not support") as capability_error:
            OllamaLocalClient(missing_capability).verify_model(ENDPOINT, MODEL, "text")
        self.assertIs(capability_error.exception.code, OllamaLocalErrorCode.MODEL_REJECTED)
        self.assertIs(
            capability_error.exception.diagnostic_reason,
            OllamaLocalDiagnosticReason.REQUIRED_CAPABILITY_MISSING,
        )
        for transport in (locality, malformed_show, missing_capability):
            self.assertFalse(any("/api/chat" in call[0] for call in transport.calls))


class RegistryReferenceTests(unittest.TestCase):
    def test_registry_port_without_tag_matches_only_unique_latest(self):
        name = "registry.example:5000/team/model"
        latest = name + ":latest"
        transport = FakeMetadataTransport([
            tags_payload(tag(latest)), show_payload(model=latest),
        ])
        result = OllamaLocalClient(transport).verify_model(ENDPOINT, name, "text")
        self.assertEqual(result.identity.name, latest)
        self.assertEqual(json.loads(transport.calls[1][1]), {"model": latest})
        for rows in (
            (tag(name + ":8b"),),
            (tag(latest), tag(latest)),
            (tag(name), tag(latest)),
            (tag(latest, details={"remote_host": "remote"}),),
            (tag(latest, details={"remote_model": "remote"}),),
        ):
            with self.subTest(rows=rows):
                transport = FakeMetadataTransport([tags_payload(*rows)])
                with self.assertRaises(OllamaLocalError):
                    OllamaLocalClient(transport).verify_model(ENDPOINT, name, "text")
                self.assertEqual(len(transport.calls), 1)

    def test_explicit_registry_tag_is_never_replaced(self):
        name = "registry.example:5000/team/model"
        transport = FakeMetadataTransport([
            tags_payload(tag(name + ":latest"), tag(name + ":8b")),
            show_payload(model=name + ":8b"),
        ])
        result = OllamaLocalClient(transport).verify_model(ENDPOINT, name + ":8b", "text")
        self.assertEqual(result.identity.name, name + ":8b")
        self.assertEqual(json.loads(transport.calls[1][1]), {"model": name + ":8b"})
        transport = FakeMetadataTransport([tags_payload(tag(name + ":latest"))])
        with self.assertRaises(OllamaLocalError):
            OllamaLocalClient(transport).verify_model(ENDPOINT, name + ":8b", "text")
        self.assertEqual(len(transport.calls), 1)

    def test_ambiguous_registry_names_and_invalid_endpoints_never_request(self):
        for name in (
            "registry.example:abc/team/model", "registry.example:0/team/model",
            "registry.example:65536/team/model", "team:5000/model",
            "registry.example:5000/team/model:8b:extra", "registry.example:5000/team/model:",
            "registry.example:5000//model", "registry.example:5000/team/model:cloud",
        ):
            with self.subTest(name=name):
                transport = Mock()
                with self.assertRaises(OllamaLocalError):
                    OllamaLocalClient(transport).verify_model(ENDPOINT, name, "text")
                transport.assert_not_called()
        for endpoint in (
            ENDPOINT + "/", ENDPOINT.replace("/api/", "//api/"),
            ENDPOINT.replace("/api/", "/../api/"),
            ENDPOINT.replace("/api/", "/%2e/api/"),
        ):
            with self.subTest(endpoint=endpoint):
                transport = Mock()
                with self.assertRaises(OllamaLocalError):
                    OllamaLocalClient(transport).verify_model(endpoint, MODEL, "text")
                transport.assert_not_called()


# OpenAI-Codex_AppReady49_SC01

if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
# OpenAI-Codex_Source_Code_04
# Signature: OpenAI-Codex_SourceCode03
