"""Offline provider-to-learning package regression. OpenAI-Codex."""

from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src" / "python"))

from shadowplayer_worker.app.learning_comparison_ui import build_comparison_dataset
from shadowplayer_worker.app.scope_preview import OneShotSendGate, prepare_ai_review_candidate
from shadowplayer_worker.learning.learning_comparison import compare_learning_data
from shadowplayer_worker.learning.learning_package import (
    LearningPackage,
    load_learning_project,
    prepare_package_preview,
    prepare_review_provenance_preview,
    save_package_preview,
)
from shadowplayer_worker.learning.learning_review import (
    aggregate_source_categories,
    append_reviewed_ai_example,
    can_append_reviewed_ai_example,
    examples_from_rows,
    rebuild_after_removal,
)
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.providers.ai_assist import (
    MultimodalClient,
    ProviderConfig,
    ReviewLedger,
    add_accepted_action_label,
    default_model_selection,
    provider_defaults,
)
from shadowplayer_worker.providers.ai_request_preview import build_request_review
from shadowplayer_worker.providers.ollama_local import (
    LocalModelIdentity,
    OllamaLocalClient,
)


CLOUD_PROVIDERS = (
    "deepseek",
    "anthropic",
    "openai",
    "openrouter",
    "moonshot",
    "ollama_cloud",
)
PROVIDERS = (*CLOUD_PROVIDERS, "ollama_local")
LOCAL_MODEL = "offline-local:1b"
LOCAL_DIGEST = "a" * 64
SYNTHETIC_REVIEW_REASON = "Synthetic reviewer approved this training suggestion."
SYNTHETIC_REJECTION_REASON = "Synthetic reviewer declined this training suggestion."
SYNTHETIC_SUGGESTION_REASON = "The bounded synthetic position supports this direction."


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("utf-8")


def _response_envelope(provider, model, suggestion):
    content = json.dumps(suggestion, ensure_ascii=True, separators=(",", ":"))
    if provider == "anthropic":
        return {"content": [{"type": "text", "text": content}]}
    if provider in ("ollama_cloud", "ollama_local"):
        message = {"role": "assistant", "content": content}
        envelope = {"message": message, "done": True}
        if provider == "ollama_local":
            envelope["model"] = model
        return envelope
    return {"choices": [{"message": {"role": "assistant", "content": content},
                         "finish_reason": "stop"}]}


class _FakeResponse:
    def __init__(self, data):
        self._data = data

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, limit):
        return self._data[:limit]


class _FakeChatTransport:
    def __init__(self, provider, model, action):
        self.provider = provider
        self.model = model
        self.action = action
        self.calls = []

    def __call__(self, request, *, timeout):
        self.calls.append((request, timeout))
        suggestion = {
            "suggestion": {
                "action": self.action,
                "reason": SYNTHETIC_SUGGESTION_REASON,
                "confidence": 0.91,
            },
        }
        return _FakeResponse(_json_bytes(
            _response_envelope(self.provider, self.model, suggestion),
        ))


class _FakeLocalMetadataTransport:
    def __init__(self):
        self.calls = []

    def __call__(self, url, body, timeout, response_limit):
        self.calls.append((url, body, timeout, response_limit))
        if url.endswith("/api/tags") and body is None:
            return _json_bytes({"models": [{
                "name": LOCAL_MODEL,
                "model": LOCAL_MODEL,
                "digest": LOCAL_DIGEST,
                "size": 1024,
            }]})
        if url.endswith("/api/show") and type(body) is bytes:
            if json.loads(body) != {"model": LOCAL_MODEL}:
                raise AssertionError("The fake metadata request used an unexpected model.")
            # Ollama's documented shape may omit the model name from /api/show.
            return _json_bytes({"capabilities": ["completion"]})
        raise AssertionError("Only the two injected metadata responses are available.")


def _manual_fixture():
    policy = PlayStyle()
    for action, first_dx in ((-1, -100), (0, -30), (1, 40)):
        for index in range(20):
            timestamp = policy.sample_count * 0.25
            policy.record(timestamp, first_dx + index * 2, 60.0, action)
    if not policy.train():
        raise AssertionError("The synthetic manual model did not meet its existing training rule.")
    rows = policy.recorded_samples()
    examples = examples_from_rows(rows, "manual_keyboard", round_completed=True)
    holdout_indices = (18, 19, 38, 39, 58, 59)
    holdout_ids = tuple(examples[index].example_id for index in holdout_indices)
    return policy, rows, examples, holdout_ids


def _comparison(examples, holdout_ids):
    dataset, summary = build_comparison_dataset(examples, holdout_ids)
    report = compare_learning_data(dataset)
    return dataset, summary, report


def _tree_keys(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from _tree_keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from _tree_keys(child)


class ProviderLearningRoundtripTests(unittest.TestCase):
    def test_fake_provider_review_comparison_and_v8_roundtrip(self):
        self.assertEqual(len(CLOUD_PROVIDERS), 6)
        self.assertEqual(
            tuple(provider_defaults(provider)[0] for provider in CLOUD_PROVIDERS),
            ("cloud",) * 6,
        )
        self.assertEqual(provider_defaults("ollama_local")[0], "local")
        self.assertEqual(PROVIDERS, (*CLOUD_PROVIDERS, "ollama_local"))
        for cloud_provider in CLOUD_PROVIDERS:
            with self.subTest(adopted_cloud_provider=cloud_provider):
                self._assert_provider_review_comparison_and_v8_roundtrip(cloud_provider)

    def _assert_provider_review_comparison_and_v8_roundtrip(self, adopted_cloud_provider):
        base_model, base_rows, manual_examples, holdout_ids = _manual_fixture()
        active_model = base_model
        active_examples = manual_examples
        ledger = ReviewLedger()
        adopted_ids = []
        private_markers = []
        model_markers = []
        captured_endpoint_values = []
        observed_positions = set()
        actions = ("left", "stay", "right", "stay", "left", "right", "stay")
        accepted_providers = {adopted_cloud_provider, "ollama_local"}

        # The injected transports are the only available I/O paths in this test.
        with (
            patch(
                "shadowplayer_worker.providers.ai_assist.build_opener",
                side_effect=AssertionError("A real chat transport must never be built."),
            ),
            patch(
                "shadowplayer_worker.providers.ollama_local._http_json_transport",
                side_effect=AssertionError("A real local metadata transport must never be used."),
            ),
        ):
            for index, provider in enumerate(PROVIDERS):
                self.assertEqual(
                    default_model_selection(provider),
                    "openrouter/free" if provider == "openrouter" else "",
                )
                mode, endpoint = provider_defaults(provider)
                model = (
                    LOCAL_MODEL if provider == "ollama_local" else
                    "openrouter/free" if provider == "openrouter" else
                    f"offline-{provider}-model"
                )
                api_key = f"synthetic-key-{provider}-not-for-export" if mode == "cloud" else ""
                if api_key:
                    private_markers.append(api_key)
                model_markers.append(model)
                captured_endpoint_values.append(endpoint)
                config = ProviderConfig(
                    mode=mode,
                    endpoint=endpoint,
                    model=model,
                    api_key=api_key,
                    provider=provider,
                    modality="text",
                )
                action = actions[index]
                chat = _FakeChatTransport(provider, model, action)
                metadata = _FakeLocalMetadataTransport() if provider == "ollama_local" else None
                local_verifier = (
                    OllamaLocalClient(transport=metadata) if metadata is not None else None
                )
                client = MultimodalClient(
                    config,
                    transport=chat,
                    local_verifier=local_verifier,
                )
                dx = 150 + index * 20
                dy = 70
                self.assertNotIn((dx, dy), observed_positions)
                observed_positions.add((dx, dy))
                self.assertNotIn((dx, dy), {(item.row[1], item.row[2]) for item in manual_examples})
                context = {"dx": dx, "dy": dy}
                purpose = "historical_review" if provider == "ollama_local" else "signal_review"
                prepared = client.prepare_request(None, context, purpose=purpose)
                preview = prepared.preview()
                request_review = build_request_review(
                    prepared,
                    None,
                    config=config,
                    context=context,
                    purpose=purpose,
                    configured_secrets=(api_key,) if api_key else (),
                )
                self.assertEqual(request_review.body_bytes, len(prepared.body))
                self.assertEqual(request_review.body_sha256, hashlib.sha256(prepared.body).hexdigest())
                self.assertEqual(request_review.context_json, preview["context_json"])
                self.assertEqual(set(json.loads(request_review.context_json)), {"dx", "dy"})
                self.assertEqual(preview["model"], model)
                self.assertEqual(preview["endpoint"], endpoint)
                self.assertEqual(preview["purpose"], purpose)
                self.assertEqual(chat.calls, [])

                gate = OneShotSendGate()
                request_token = index + 1
                gate.arm(request_token)
                inspect_options = {
                    "authorize_send": lambda gate=gate, token=request_token: gate.authorize(token),
                }
                if provider == "ollama_local":
                    local_identity = LocalModelIdentity(LOCAL_MODEL, LOCAL_DIGEST, 1024)
                    inspect_options.update(
                        preflight_is_current=lambda: True,
                        local_expected_identity=local_identity,
                        local_expected_endpoint=endpoint,
                    )
                result = client.inspect(
                    None,
                    context,
                    confirmed=True,
                    purpose=purpose,
                    prepared_request=prepared,
                    **inspect_options,
                )
                self.assertEqual(len(chat.calls), 1)
                sent_request, sent_timeout = chat.calls[0]
                self.assertEqual(sent_request.full_url, endpoint)
                self.assertEqual(sent_request.get_method(), "POST")
                self.assertEqual(sent_request.data, prepared.body)
                self.assertEqual(hashlib.sha256(sent_request.data).hexdigest(), preview["body_sha256"])
                self.assertEqual(sent_timeout, 20)
                self.assertIsNotNone(result.suggestion)
                self.assertIn(result.suggestion.action, ("left", "stay", "right"))
                self.assertGreaterEqual(result.suggestion.confidence, 0.75)
                self.assertFalse(gate.authorize(request_token))
                with self.assertRaises(ValueError):
                    gate.arm(request_token)

                header_values = {name.casefold(): value for name, value in sent_request.header_items()}
                if mode == "cloud":
                    auth_header = "x-api-key" if provider == "anthropic" else "authorization"
                    expected_header = api_key if provider == "anthropic" else f"Bearer {api_key}"
                    self.assertEqual(header_values[auth_header], expected_header)
                    self.assertNotIn(api_key.encode("ascii"), sent_request.data)
                else:
                    self.assertNotIn("authorization", header_values)
                if provider == "ollama_local":
                    self.assertEqual(len(metadata.calls), 2)
                    self.assertTrue(metadata.calls[0][0].endswith("/api/tags"))
                    self.assertTrue(metadata.calls[1][0].endswith("/api/show"))
                    self.assertEqual(json.loads(metadata.calls[1][1]), {"model": LOCAL_MODEL})
                    self.assertEqual(result.modality, "text")

                accepted = provider in accepted_providers
                decision_reason = SYNTHETIC_REVIEW_REASON if accepted else SYNTHETIC_REJECTION_REASON
                candidate = prepare_ai_review_candidate(
                    active_model,
                    active_examples,
                    ledger,
                    result.suggestion,
                    (dx, dy),
                    accepted,
                    decision_reason,
                    model_factory=PlayStyle,
                    ledger_factory=ReviewLedger,
                    add_label=add_accepted_action_label,
                    can_append=can_append_reviewed_ai_example,
                    append_example=append_reviewed_ai_example,
                    mode=mode,
                    model_name=model,
                    provider=provider,
                    sample_mode=mode,
                    configured_secrets=(api_key,) if api_key else (),
                )
                self.assertEqual(candidate.ledger.records[-1].accepted, accepted)
                if accepted:
                    self.assertTrue(candidate.model_changed)
                    self.assertTrue(candidate.training_label_added)
                    self.assertEqual(len(candidate.examples), len(active_examples) + 1)
                    added = candidate.examples[-1]
                    self.assertEqual(added.source_category, "reviewed_ai_annotation")
                    self.assertEqual(added.ai_mode, mode)
                    self.assertIs(type(added.row[3]), int)
                    adopted_ids.append(added.example_id)
                    active_model, active_examples = candidate.model, candidate.examples
                else:
                    self.assertFalse(candidate.model_changed)
                    self.assertFalse(candidate.training_label_added)
                    self.assertEqual(candidate.examples, active_examples)
                    self.assertEqual(candidate.model.recorded_samples(), active_model.recorded_samples())
                ledger = candidate.ledger

        self.assertEqual(len(PROVIDERS), 7)
        self.assertEqual(len(ledger.records), 7)
        self.assertEqual(len(adopted_ids), 2)
        self.assertEqual(base_model.recorded_samples(), base_rows)
        self.assertEqual(len(active_examples), len(manual_examples) + 2)
        self.assertEqual(
            tuple(item.source_category for item in active_examples[-2:]),
            ("reviewed_ai_annotation", "reviewed_ai_annotation"),
        )
        self.assertEqual(tuple(item.ai_mode for item in active_examples[-2:]), ("cloud", "local"))

        dataset_before, summary_before, report_before = _comparison(active_examples, holdout_ids)
        self.assertEqual(report_before.status, "available")
        self.assertEqual(report_before.holdout_count, 6)
        self.assertEqual(len(dataset_before.training_rows), 54)
        self.assertEqual(len(dataset_before.reviewed_ai_rows), 2)
        self.assertEqual(len(dataset_before.human_holdout_rows), 6)
        self.assertEqual(
            {group.mode for group in report_before.groups},
            {"baseline", "local", "cloud", "unknown"},
        )
        for group in report_before.groups:
            self.assertEqual(group.holdout_count, 6)
        group_by_mode = {group.mode: group for group in report_before.groups}
        self.assertEqual(group_by_mode["baseline"].base_training_count, 54)
        self.assertEqual(group_by_mode["baseline"].ai_training_count, 0)
        self.assertEqual(group_by_mode["local"].ai_training_count, 1)
        self.assertEqual(group_by_mode["cloud"].ai_training_count, 1)
        self.assertEqual(group_by_mode["unknown"].ai_training_count, 0)
        self.assertEqual(
            {row.sample_id for row in dataset_before.human_holdout_rows},
            set(holdout_ids),
        )
        self.assertTrue(all(row.source_category == "manual_keyboard"
                            for row in dataset_before.human_holdout_rows))
        self.assertFalse({row.sample_id for row in dataset_before.training_rows} & set(holdout_ids))
        self.assertFalse({row.sample_id for row in dataset_before.reviewed_ai_rows} & set(holdout_ids))

        # These probes are separate from the six human holdout rows.
        probe_points = ((-90, 60.0), (-20, 60.0), (50, 60.0))
        base_probe_predictions = tuple(
            (point, base_model.predict_supported_with_reason(*point))
            for point in probe_points
        )
        active_probe_predictions = tuple(
            (point, active_model.predict_supported_with_reason(*point))
            for point in probe_points
        )
        # Retraction is the recovery path and must restore the original manual rows and predictions.
        retracted = rebuild_after_removal(
            active_examples,
            tuple(adopted_ids),
            current_play_style=active_model,
        )
        self.assertEqual(retracted.examples, manual_examples)
        self.assertEqual(retracted.play_style.recorded_samples(), base_rows)
        retracted_probe_predictions = tuple(
            (point, retracted.play_style.predict_supported_with_reason(*point))
            for point in probe_points
        )
        self.assertEqual(retracted_probe_predictions, base_probe_predictions)
        sources = tuple(item.source_category for item in active_examples)
        v5_preview = prepare_package_preview(
            active_model,
            source_category=aggregate_source_categories(sources),
            consent_scope="this_local_export_only",
            sample_sources=sources,
        )
        v8_preview = prepare_review_provenance_preview(v5_preview, active_examples)
        self.assertEqual(v8_preview.manifest["version"], 8)
        self.assertEqual(v8_preview.manifest["package_schema"], "shadowplayer-learning-project/8")
        with tempfile.TemporaryDirectory(prefix="shadowplayer-provider-roundtrip-") as temporary:
            package_path = Path(temporary) / "synthetic-learning-v8.zip"
            save_package_preview(v8_preview, package_path)
            loaded = load_learning_project(package_path)
            self.assertIsInstance(loaded, LearningPackage)
            self.assertEqual(loaded.package_version, 8)
            self.assertEqual(loaded.sample_sources, sources)
            self.assertEqual(loaded.recorded_samples(), active_model.recorded_samples())
            self.assertEqual(loaded.trained_samples(), active_model.trained_samples())
            self.assertEqual(loaded.review_provenance[-2:], ((None, "cloud"), (None, "local")))
            self.assertFalse(any(hasattr(loaded, name) for name in (
                "request_authorized", "send_authorized", "input_authorized", "request_token",
            )))

            archive_members = {}
            with ZipFile(package_path, "r") as archive:
                self.assertEqual(archive.namelist(), ["manifest.json", "samples.json"])
                archive_members = {name: archive.read(name) for name in archive.namelist()}
            manifest = json.loads(archive_members["manifest.json"])
            samples = json.loads(archive_members["samples.json"])
            self.assertEqual(
                set(manifest),
                {"version", "package_schema", "base_manifest", "base_sha256",
                 "review_rows", "review_sha256"},
            )
            self.assertEqual(manifest["version"], 8)
            self.assertEqual(manifest["package_schema"], "shadowplayer-learning-project/8")
            self.assertEqual(manifest["base_manifest"]["version"], 5)
            self.assertEqual(samples["schema"], "shadowplayer-learning-bundle/5")
            self.assertEqual(samples["sample_sources"], list(sources))
            self.assertEqual(len(samples["rows"]), len(active_examples))
            self.assertEqual(len(manifest["review_rows"]), len(active_examples))
            forbidden_keys = {
                "api_key", "authorization", "request_token", "request_authorized",
                "send_authorized", "input_authorized", "review_reason", "endpoint", "model_name",
            }
            self.assertTrue(forbidden_keys.isdisjoint(set(_tree_keys(manifest))))
            self.assertTrue(forbidden_keys.isdisjoint(set(_tree_keys(samples))))
            decoded_entries = tuple(archive_members.values())
            private_markers.extend(captured_endpoint_values)
            private_markers.extend(model_markers)
            private_markers.extend(PROVIDERS)
            private_markers.extend((
                LOCAL_MODEL,
                SYNTHETIC_REVIEW_REASON,
                SYNTHETIC_REJECTION_REASON,
                SYNTHETIC_SUGGESTION_REASON,
                "sample-0061",
                "sample-0062",
            ))
            for marker in private_markers:
                encoded = marker.encode("utf-8")
                for entry in decoded_entries:
                    self.assertNotIn(encoded, entry)

            restored_examples = examples_from_rows(
                loaded.recorded_samples(),
                loaded.sample_sources,
            )
            restored_examples = tuple(
                replace(item, round_completed=completion, ai_mode=mode)
                for item, (completion, mode) in zip(restored_examples, loaded.review_provenance)
            )
            self.assertEqual(restored_examples, active_examples)
            dataset_after, summary_after, report_after = _comparison(restored_examples, holdout_ids)
            self.assertEqual(dataset_after, dataset_before)
            self.assertEqual(summary_after, summary_before)
            self.assertEqual(report_after, report_before)
            reloaded_probe_predictions = tuple(
                (point, loaded.model.predict_supported_with_reason(*point))
                for point in probe_points
            )
            self.assertEqual(reloaded_probe_predictions, active_probe_predictions)
        # Consumed request permission remains consumed after the data package is reloaded.
        self.assertFalse(gate.authorize(request_token))


if __name__ == "__main__":
    unittest.main()

# Signature: OpenAI-Codex
# Signature: OpenAI-Codex_SourceCode05
