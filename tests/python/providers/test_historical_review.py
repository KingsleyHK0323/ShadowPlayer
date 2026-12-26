"""Synthetic tests for isolated historical Teach review. OpenAI-Codex_Source_Code_05. OpenAI-Codex_SourceCode05."""

import ast
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread, get_ident
from time import monotonic
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.providers.ai_assist import (
    HISTORICAL_REVIEW_PURPOSE, MultimodalClient, ProviderConfig, ProviderError,
    provider_defaults,
)
from shadowplayer_worker.providers.ai_request_preview import (
    RequestReviewError, ReviewEpoch, build_request_review,
)
from shadowplayer_worker.providers.historical_review import (
    HistoricalRequestPermit, HistoricalRequestSnapshot,
    build_historical_comparison, compare_historical_variants,
    format_historical_comparison, prepare_historical_review,
    validate_historical_suggestion,
)
from shadowplayer_worker.learning.learning_comparison import (
    ComparisonDataset, ComparisonReport, ComparisonRow, GroupResult, RowPrediction,
    compare_learning_data,
)
from shadowplayer_worker.learning.learning_comparison_package import (
    load_comparison, load_comparison_bytes, prepare_comparison_preview,
    save_comparison_preview,
)
from shadowplayer_worker.app.learning_comparison_ui import build_comparison_dataset
from shadowplayer_worker.learning.learning_review import ReviewedExample
from shadowplayer_worker.providers.ollama_local import LocalModelIdentity, VerifiedLocalModel
from shadowplayer_worker.app.scope_preview import (
    AIRequestMailbox, OneShotSendGate, historical_request_wait_remaining,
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


class _LocalVerifier:
    def __init__(self, identity):
        self.identity = identity
        self.calls = []

    def verify_model(self, endpoint, model, modality, *, expected_identity=None, is_current=None):
        self.calls.append((endpoint, model, modality))
        if (expected_identity != self.identity or model != self.identity.name
                or is_current is None or is_current() is not True):
            raise AssertionError("The synthetic local proof was not current")
        return VerifiedLocalModel(self.identity, ("completion",), modality, endpoint)


class HistoricalReviewTests(unittest.TestCase):
    def _examples(self, *, old_ai=True, duplicate_unrelated=False):
        examples = []
        for index in range(16):
            dx = 12 + index * 9
            dy = 20 + index % 4
            if duplicate_unrelated and index == 5:
                dx, dy = 12 + 4 * 9, 20 + 4 % 4
            action = -1 if index % 2 == 0 else 1
            if index == 3:
                action = 0.0
            examples.append(ReviewedExample(
                f"sample-{index + 1:04d}", (float(index * 100), float(dx), float(dy), action),
                "manual_keyboard", round_completed=True,
            ))
        if old_ai:
            examples.append(ReviewedExample(
                "sample-0017", (1700.0, 300.0, 40.0, -1),
                "reviewed_ai_annotation", round_completed=None, ai_mode="cloud",
            ))
        return tuple(examples)

    def _dataset(self, examples=None, *, holdout="sample-0016"):
        examples = self._examples() if examples is None else tuple(examples)
        return build_comparison_dataset(examples, (holdout,))[0]

    def _plan(self, *, examples=None, dataset=None, selected="sample-0002"):
        examples = self._examples() if examples is None else tuple(examples)
        dataset = self._dataset(examples) if dataset is None else dataset
        return prepare_historical_review(dataset, examples, selected)

    def test_comparison_uses_only_current_local_annotation_and_fresh_id(self):
        examples = self._examples()
        dataset = self._dataset(examples)
        plan = self._plan(examples=examples, dataset=dataset)
        self.assertEqual(plan.existing_cloud_ai_count, 1)
        self.assertEqual(plan.original_human_dataset.reviewed_ai_rows, ())
        self.assertEqual(plan.reference_dataset.reviewed_ai_rows, ())
        self.assertNotIn("sample-0017", {row.sample_id for row in plan.original_human_dataset.training_rows})
        suggestion = validate_historical_suggestion(
            "right", "A synthetic direction change may help.", .88, plan=plan,
        )
        assisted = build_historical_comparison(
            plan, suggestion, accepted=True, reason="Synthetic comparison reason.",
        )
        self.assertEqual(len(assisted.reviewed_ai_rows), 1)
        self.assertEqual(assisted.reviewed_ai_rows[0].ai_mode, "local")
        self.assertEqual(assisted.reviewed_ai_rows[0].source_category, "reviewed_ai_annotation")
        self.assertEqual(assisted.reviewed_ai_rows[0].sample_id, "sample-0018")
        self.assertNotIn(assisted.reviewed_ai_rows[0].sample_id, {item.example_id for item in examples})
        self.assertEqual(assisted.human_holdout_rows, dataset.human_holdout_rows)
        self.assertEqual(len(assisted.training_rows), len(plan.reference_dataset.training_rows))

    def test_non_candidate_training_duplicates_do_not_block_a_unique_candidate(self):
        examples = self._examples(duplicate_unrelated=True)
        dataset = self._dataset(examples)
        plan = prepare_historical_review(dataset, examples, "sample-0002")
        self.assertEqual(plan.candidate_id, "sample-0002")

    def test_any_position_collision_with_holdout_or_old_ai_rejects_candidate(self):
        examples = list(self._examples())
        examples[-1] = replace(
            examples[-1], row=(examples[-1].row[0], examples[1].row[1], examples[1].row[2], -1),
        )
        with self.assertRaisesRegex(ValueError, "overlaps|repeated"):
            prepare_historical_review(self._dataset(examples), examples, "sample-0002")

    def test_incomplete_unknown_and_continuous_candidates_are_rejected(self):
        base = list(self._examples())
        for changed in (
                replace(base[1], round_completed=False),
                replace(base[1], round_completed=None),
                replace(base[1], row=(*base[1].row[:3], 1.0)),
        ):
            examples = list(base)
            examples[1] = changed
            with self.subTest(row=changed):
                with self.assertRaises(ValueError):
                    prepare_historical_review(self._dataset(examples), examples, "sample-0002")

    def test_holdout_candidate_is_not_available_for_training(self):
        examples = self._examples()
        dataset = self._dataset(examples, holdout="sample-0002")
        with self.assertRaisesRegex(ValueError, "holdout"):
            prepare_historical_review(dataset, examples, "sample-0002")

    def test_dataset_must_match_all_current_typed_rows_and_partitions(self):
        examples = self._examples()
        dataset = self._dataset(examples)
        row = dataset.training_rows[0]
        changed = replace(row, row=(row.row[0], int(row.row[1]), row.row[2], row.row[3]))
        altered = replace(dataset, training_rows=(changed, *dataset.training_rows[1:]))
        with self.assertRaisesRegex(ValueError, "do not match"):
            prepare_historical_review(altered, examples, "sample-0002")

    def test_request_requires_at_least_one_holdout_before_any_model_request(self):
        examples = self._examples()
        dataset = self._dataset(examples)
        no_holdout = ComparisonDataset(dataset.training_rows, dataset.reviewed_ai_rows, ())
        with self.assertRaisesRegex(ValueError, "at least one"):
            prepare_historical_review(no_holdout, examples, "sample-0002")

    def test_original_and_label_excluded_manual_groups_keep_minimum_and_two_labels(self):
        examples = list(self._examples(old_ai=False))
        examples[0] = replace(examples[0], row=(*examples[0].row[:3], 1))
        for index, row in enumerate(examples):
            if index != 1:
                examples[index] = replace(row, row=(*row.row[:3], 1))
        dataset = self._dataset(examples)
        with self.assertRaisesRegex(ValueError, "enough rows and two action labels"):
            prepare_historical_review(dataset, tuple(examples), "sample-0002")

    def test_unknown_is_explicit_and_never_adoptable(self):
        plan = self._plan()
        suggestion = validate_historical_suggestion(
            "unknown", "The synthetic evidence is unclear.", .91, plan=plan,
        )
        self.assertIsNone(suggestion.action)
        self.assertFalse(suggestion.eligible_for_adoption)
        with self.assertRaises(ValueError):
            build_historical_comparison(
                plan, suggestion, accepted=True, reason="Synthetic reason.",
            )

    def test_low_confidence_is_display_only_and_bad_confidence_is_rejected(self):
        plan = self._plan()
        low = validate_historical_suggestion("left", "Synthetic reason.", .74, plan=plan)
        self.assertIsNone(low.action)
        self.assertFalse(low.eligible_for_adoption)
        for confidence in (True, float("nan"), float("inf"), 1.01):
            with self.subTest(confidence=confidence), self.assertRaises(ValueError):
                validate_historical_suggestion("stay", "Synthetic reason.", confidence, plan=plan)

    def test_suggestion_is_bound_to_its_plan_and_reason_is_not_in_comparison_rows(self):
        plan = self._plan()
        other_plan = self._plan()
        suggestion = validate_historical_suggestion("stay", "Synthetic reason.", .9, plan=plan)
        with self.assertRaises(ValueError):
            build_historical_comparison(
                other_plan, suggestion, accepted=True, reason="Synthetic reason.",
            )
        dataset = build_historical_comparison(
            plan, suggestion, accepted=True, reason="Private synthetic reason.",
        )
        self.assertNotIn("Private synthetic reason.", repr(dataset))

    def test_three_group_comparison_uses_same_holdout_and_can_reload_exact_bytes(self):
        plan = self._plan()
        suggestion = validate_historical_suggestion("stay", "Synthetic reason.", .9, plan=plan)
        result = compare_historical_variants(
            plan, suggestion, accepted=True, reason="Synthetic comparison reason.",
        )
        original_human_training = plan.original_human_dataset.training_rows
        original_human_holdout = plan.original_human_dataset.human_holdout_rows
        reference_training = plan.reference_dataset.training_rows
        self.assertEqual(result.holdout_count, 1)
        self.assertEqual(result.original_training_count, 15)
        self.assertEqual(result.reference_training_count, 14)
        self.assertEqual(result.improved_count + result.tied_count + result.regressed_count, 1)
        package = prepare_comparison_preview(result.dataset)
        loaded = load_comparison_bytes(package.data)
        self.assertEqual(loaded, result.dataset)
        self.assertEqual(loaded.human_holdout_rows, original_human_holdout)
        self.assertEqual(len(loaded.reviewed_ai_rows), 1)
        self.assertEqual(loaded.reviewed_ai_rows[0].ai_mode, "local")
        self.assertNotIn("Synthetic reason.", package.data.decode("ascii"))
        self.assertNotIn("Synthetic comparison reason.", package.data.decode("ascii"))

        reference_report = compare_learning_data(plan.reference_dataset)
        assisted_report = compare_learning_data(result.dataset)
        self.assertEqual(reference_report.holdout_count, result.holdout_count)
        self.assertEqual(assisted_report.holdout_count, result.holdout_count)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "historical-review.spcompare.json"
            save_comparison_preview(package, path)
            saved_bytes = path.read_bytes()
            with self.assertRaises(FileExistsError):
                save_comparison_preview(package, path)
            self.assertEqual(path.read_bytes(), saved_bytes)

            reloaded = load_comparison(path)
            reloaded_report = compare_learning_data(reloaded)

        self.assertEqual(reloaded, result.dataset)
        self.assertEqual(reloaded.human_holdout_rows, original_human_holdout)
        self.assertEqual(reloaded_report, assisted_report)
        self.assertEqual(reloaded_report.groups[0], reference_report.groups[0])
        self.assertEqual(
            tuple(row.sample_id for row in reloaded.human_holdout_rows),
            tuple(row.sample_id for row in original_human_holdout),
        )
        self.assertNotIn("sample-0002", {row.sample_id for row in reloaded.training_rows})
        self.assertEqual(reloaded.reviewed_ai_rows[0].sample_id, "sample-0018")
        self.assertEqual(reloaded.reviewed_ai_rows[0].source_category, "reviewed_ai_annotation")
        self.assertEqual(reloaded.reviewed_ai_rows[0].row[3], 0)
        self.assertNotIn("sample-0017", {row.sample_id for row in reloaded.reviewed_ai_rows})
        self.assertEqual(plan.original_human_dataset.training_rows, original_human_training)
        self.assertEqual(plan.reference_dataset.training_rows, reference_training)

    def _three_holdout_plan(self, examples):
        examples = tuple(examples)
        initial = self._dataset(examples)
        all_rows = initial.training_rows + initial.human_holdout_rows
        holdout_ids = {"sample-0014", "sample-0015", "sample-0016"}
        dataset = ComparisonDataset(
            training_rows=tuple(row for row in all_rows if row.sample_id not in holdout_ids),
            reviewed_ai_rows=initial.reviewed_ai_rows,
            human_holdout_rows=tuple(row for row in all_rows if row.sample_id in holdout_ids),
        )
        return prepare_historical_review(dataset, examples, "sample-0002")

    def _synthetic_report(self, mode, holdout_rows, outcomes, *, reverse=False):
        predictions = []
        totals = {"correct": 0, "incorrect": 0, "unknown": 0}
        for row in holdout_rows:
            action = row.row[3]
            expected = 1 if action > 0 else -1 if action < 0 else 0
            outcome = outcomes[row.sample_id]
            totals[outcome] += 1
            if outcome == "unknown":
                predicted = None
                predicted_action = None
            elif outcome == "correct":
                predicted = expected
                predicted_action = expected
            else:
                predicted = 1 if expected <= 0 else -1
                predicted_action = predicted
            predictions.append(RowPrediction(
                row.sample_id, predicted_action, expected, predicted, outcome, None, None,
            ))
        if reverse:
            predictions.reverse()
        group = GroupResult(
            mode, "available", 12, 0, len(holdout_rows),
            totals["correct"] + totals["incorrect"],
            totals["correct"], totals["incorrect"], totals["unknown"],
            None, None, None, None, None, tuple(predictions),
            None, None, None, None, None,
        )
        return ComparisonReport("available", None, len(holdout_rows), (group,))

    def test_paired_counts_validate_the_true_holdout_and_accept_reordered_rows(self):
        examples = self._examples()
        plan = self._three_holdout_plan(examples)
        holdout = plan.original_human_dataset.human_holdout_rows
        self.assertTrue(all(type(row) is ComparisonRow for row in holdout))
        original_training_before = plan.original_human_dataset.training_rows
        original_holdout_before = plan.original_human_dataset.human_holdout_rows
        reference_training_before = plan.reference_dataset.training_rows
        reference_holdout_before = plan.reference_dataset.human_holdout_rows
        original_ai_before = plan.original_human_dataset.reviewed_ai_rows
        reference_ai_before = plan.reference_dataset.reviewed_ai_rows
        original = self._synthetic_report("baseline", holdout, {
            "sample-0014": "correct", "sample-0015": "incorrect",
            "sample-0016": "correct",
        })
        reference = self._synthetic_report("baseline", holdout, {
            "sample-0014": "incorrect", "sample-0015": "unknown",
            "sample-0016": "correct",
        }, reverse=True)
        assisted = self._synthetic_report("local", holdout, {
            "sample-0014": "correct", "sample-0015": "correct",
            "sample-0016": "unknown",
        }, reverse=True)
        suggestion = validate_historical_suggestion(
            "right", "Synthetic paired comparison.", .9, plan=plan,
        )
        with patch(
                "shadowplayer_worker.providers.historical_review.compare_learning_data",
                side_effect=(original, reference, assisted),
        ) as compare:
            result = compare_historical_variants(
                plan, suggestion, accepted=True, reason="Synthetic acceptance reason.",
            )
        self.assertEqual((result.improved_count, result.tied_count, result.regressed_count), (2, 0, 1))
        self.assertEqual(
            (result.original_improved_count, result.original_tied_count,
             result.original_regressed_count),
            (1, 1, 1),
        )
        self.assertEqual(compare.call_count, 3)
        holdout_ids = {row.sample_id for row in holdout}
        for call in compare.call_args_list:
            compared = call.args[0]
            self.assertEqual(compared.human_holdout_rows, holdout)
            self.assertTrue(holdout_ids.isdisjoint(
                {row.sample_id for row in compared.training_rows},
            ))
        self.assertEqual(plan.original_human_dataset.training_rows, original_training_before)
        self.assertEqual(plan.original_human_dataset.human_holdout_rows, original_holdout_before)
        self.assertEqual(plan.reference_dataset.training_rows, reference_training_before)
        self.assertEqual(plan.reference_dataset.human_holdout_rows, reference_holdout_before)
        self.assertEqual(plan.original_human_dataset.reviewed_ai_rows, original_ai_before)
        self.assertEqual(plan.reference_dataset.reviewed_ai_rows, reference_ai_before)

    def test_paired_comparison_rejects_misaligned_predictions_and_aggregates(self):
        plan = self._three_holdout_plan(self._examples())
        holdout = plan.original_human_dataset.human_holdout_rows
        outcomes = {"sample-0014": "correct", "sample-0015": "incorrect", "sample-0016": "unknown"}
        original = self._synthetic_report("baseline", holdout, outcomes)
        reference = self._synthetic_report("baseline", holdout, outcomes)
        assisted = self._synthetic_report("local", holdout, outcomes)
        baseline_group = original.groups[0]
        first, second, third = baseline_group.predictions
        duplicate = replace(baseline_group, predictions=(first, first, third))
        shortened = replace(baseline_group, predictions=(first, second))
        unexpected = replace(
            baseline_group, predictions=(first, second, replace(third, sample_id="sample-9999")),
        )
        additional = replace(
            baseline_group, predictions=(*baseline_group.predictions, replace(third, sample_id="sample-9999")),
        )
        wrong_direction = replace(
            baseline_group, predictions=(replace(first, expected_direction=-first.expected_direction), second, third),
        )
        invalid_outcome = replace(
            baseline_group, predictions=(replace(first, outcome="not-an-outcome"), second, third),
        )
        bad_total = replace(baseline_group, correct_count=baseline_group.correct_count + 1)
        cases = (
            ("duplicate", replace(original, groups=(duplicate,))),
            ("missing", replace(original, groups=(shortened,))),
            ("unexpected id", replace(original, groups=(unexpected,))),
            ("additional row", replace(original, groups=(additional,))),
            ("wrong expected direction", replace(original, groups=(wrong_direction,))),
            ("invalid outcome", replace(original, groups=(invalid_outcome,))),
            ("aggregate mismatch", replace(original, groups=(bad_total,))),
            ("denominator mismatch", replace(original, holdout_count=2)),
            ("group denominator mismatch", replace(original, groups=(replace(baseline_group, holdout_count=2),))),
        )
        suggestion = validate_historical_suggestion(
            "stay", "Synthetic paired comparison.", .9, plan=plan,
        )
        for name, broken_original in cases:
            with self.subTest(case=name):
                with patch(
                        "shadowplayer_worker.providers.historical_review.compare_learning_data",
                        side_effect=(broken_original, reference, assisted),
                ), self.assertRaises(ValueError):
                    compare_historical_variants(
                        plan, suggestion, accepted=True, reason="Synthetic acceptance reason.",
                    )

    def test_continuous_rows_and_observed_zero_survive_direction_only_review(self):
        examples = list(self._examples())
        examples[5] = replace(
            examples[5], row=(*examples[5].row[:3], -0.4),
        )
        examples[15] = replace(
            examples[15], row=(*examples[15].row[:3], 0.0),
        )
        original_examples = tuple(examples)
        dataset = self._dataset(original_examples)
        plan = self._plan(examples=original_examples, dataset=dataset)
        self.assertIs(type(plan.candidate_row.row[3]), int)
        suggestion = validate_historical_suggestion(
            "right", "Synthetic direction only.", .9, plan=plan,
        )
        result = compare_historical_variants(
            plan, suggestion, accepted=True, reason="Synthetic review reason.",
        )

        def action_for(rows, sample_id):
            return next(item.row[3] for item in rows if item.sample_id == sample_id)

        for rows in (
                plan.original_human_dataset.training_rows,
                plan.reference_dataset.training_rows,
                result.dataset.training_rows,
        ):
            zero = action_for(rows, "sample-0004")
            continuous = action_for(rows, "sample-0006")
            self.assertIs(type(zero), float)
            self.assertEqual(zero, 0.0)
            self.assertIs(type(continuous), float)
            self.assertEqual(continuous, -0.4)
        for rows in (plan.original_human_dataset.human_holdout_rows,
                     plan.reference_dataset.human_holdout_rows,
                     result.dataset.human_holdout_rows):
            holdout_zero = action_for(rows, "sample-0016")
            self.assertIs(type(holdout_zero), float)
            self.assertEqual(holdout_zero, 0.0)
        self.assertEqual(tuple(examples), original_examples)
        self.assertEqual(result.holdout_count, 1)
        self.assertEqual(
            result.original_correct + result.original_incorrect + result.original_unknown,
            result.holdout_count,
        )
        report = format_historical_comparison(result)
        self.assertIn("compare direction only", report)
        self.assertIn("Assisted versus label-excluded manual reference", report)
        self.assertIn("Assisted versus original human-only data", report)
        self.assertIn("These are not game success rates.", report)
        reference_template = (
            "Assisted versus label-excluded manual reference · same denominator "
            "{0} human holdout rows · {1} improved · {2} tied · {3} regressed."
        )
        def translate(template):
            if template == reference_template:
                return "Reference baseline · {0} rows · improved {1} · tied {2} · regressed {3}."
            return template

        translated = format_historical_comparison(result, translate=translate)
        self.assertIn("Reference baseline · 1 rows · improved ", translated)
        self.assertIn("Other continuous control values remain in the comparison data", report)
        self.assertIn("magnitude", report)
        self.assertNotIn("All rows use discrete direction labels", report)

    def test_provider_request_is_local_text_only_with_exact_numeric_context_and_schema(self):
        model = "synthetic-local-model"
        mode, endpoint = provider_defaults("ollama_local")
        config = ProviderConfig(mode, endpoint, model, provider="ollama_local", modality="text")
        identity = LocalModelIdentity(model, "a" * 64, 1234)
        verifier = _LocalVerifier(identity)
        response_content = json.dumps({
            "suggestion": {"action": "left", "reason": "Synthetic direction.", "confidence": .8},
        })
        envelope = json.dumps({
            "model": model,
            "message": {"role": "assistant", "content": response_content},
            "done": True,
        }).encode("utf-8")
        calls = []

        def transport(request, *, timeout):
            calls.append((request, timeout))
            return _Response(envelope)

        client = MultimodalClient(config, transport=transport, local_verifier=verifier)
        context = {"dx": -22.5, "dy": 0.0}
        prepared = client.prepare_request(None, context, purpose=HISTORICAL_REVIEW_PURPOSE)
        body = json.loads(prepared.body)
        self.assertIsInstance(body["format"], dict)
        self.assertEqual(body["format"]["required"], ["suggestion"])
        self.assertFalse(body["format"]["additionalProperties"])
        user_text = body["messages"][1]["content"]
        self.assertEqual(
            json.loads(user_text.split(": ", 1)[1]), {"dx": -22.5, "dy": 0.0},
        )
        self.assertEqual(prepared.context_json, '{"dx":-22.5,"dy":0.0}')
        for forbidden in ("sample-", "manual_keyboard", "timestamp", "image"):
            self.assertNotIn(forbidden, prepared.context_json)
        review = build_request_review(
            prepared, None, config=config, context=context,
            purpose=HISTORICAL_REVIEW_PURPOSE,
        )
        self.assertIsNone(review.image_png)
        self.assertEqual(review.image_bytes, 0)
        result = client.inspect(
            None, context, confirmed=True, purpose=HISTORICAL_REVIEW_PURPOSE,
            prepared_request=prepared,
            preflight_is_current=lambda: True,
            local_expected_identity=identity,
            local_expected_endpoint=endpoint,
            authorize_send=lambda: True,
        )
        self.assertEqual(result.suggestion.action, "left")
        self.assertEqual(len(verifier.calls), 1)
        self.assertEqual(len(calls), 1)
        self.assertIsNone(calls[0][0].get_header("Authorization"))

    def test_unknown_response_is_valid_but_null_suggestion_and_missing_model_are_rejected(self):
        mode, endpoint = provider_defaults("ollama_local")
        model = "synthetic-local-model"
        config = ProviderConfig(mode, endpoint, model, provider="ollama_local", modality="text")
        identity = LocalModelIdentity(model, "b" * 64, 2000)
        content = json.dumps({
            "suggestion": {"action": "unknown", "reason": "No clear direction.", "confidence": .95},
        })

        def client_for(envelope):
            def transport(_request, *, timeout):
                return _Response(json.dumps(envelope).encode())
            return MultimodalClient(config, transport=transport, local_verifier=_LocalVerifier(identity))

        kwargs = {
            "confirmed": True, "purpose": HISTORICAL_REVIEW_PURPOSE,
            "preflight_is_current": lambda: True,
            "local_expected_identity": identity,
            "local_expected_endpoint": endpoint,
            "authorize_send": lambda: True,
        }
        envelope = {"model": model, "message": {"content": content}, "done": True}
        result = client_for(envelope).inspect(None, {"dx": 1, "dy": 2}, **kwargs)
        self.assertIsNone(result.suggestion.action)
        for invalid in (
                {"model": model, "message": {"content": '{"suggestion":null}'}, "done": True},
                {"message": {"content": content}, "done": True},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ProviderError):
                client_for(invalid).inspect(None, {"dx": 1, "dy": 2}, **kwargs)

    def test_wrong_local_model_and_hyphenated_remote_markers_reject_before_result(self):
        mode, endpoint = provider_defaults("ollama_local")
        model = "synthetic-local-model"
        config = ProviderConfig(mode, endpoint, model, provider="ollama_local", modality="text")
        identity = LocalModelIdentity(model, "c" * 64, 3000)
        content = json.dumps({
            "suggestion": {"action": "stay", "reason": "Synthetic response.", "confidence": .9},
        })
        for envelope in (
                {"model": "renamed-model", "message": {"content": content}, "done": True},
                {"model": model, "message": {"content": content}, "details": {"Remote-Model": "x"}, "done": True},
                {"model": model, "message": {"content": content}, "details": {"remote-host": "x"}, "done": True},
        ):
            calls = []
            def transport(_request, *, timeout):
                calls.append(True)
                return _Response(json.dumps(envelope).encode())
            client = MultimodalClient(config, transport=transport, local_verifier=_LocalVerifier(identity))
            with self.subTest(envelope=envelope), self.assertRaises(ProviderError):
                client.inspect(
                    None, {"dx": 1, "dy": 2}, confirmed=True,
                    purpose=HISTORICAL_REVIEW_PURPOSE,
                    preflight_is_current=lambda: True,
                    local_expected_identity=identity,
                    local_expected_endpoint=endpoint,
                    authorize_send=lambda: True,
                )
            self.assertEqual(len(calls), 1)

    def test_review_rejects_nonlocal_modes_and_any_image(self):
        for provider in ("custom", "ollama_cloud"):
            mode, endpoint = provider_defaults(provider)
            config = ProviderConfig(mode, endpoint, "model", "synthetic-key" if mode == "cloud" else "",
                                    provider=provider, modality="text")
            with self.subTest(provider=provider):
                with self.assertRaises((RequestReviewError, ProviderError)):
                    client = MultimodalClient(config, transport=Mock())
                    client.prepare_request(None, {"dx": 1, "dy": 2},
                                          purpose=HISTORICAL_REVIEW_PURPOSE)

    def test_mailbox_and_one_shot_gate_cannot_send_after_cancellation_or_twice(self):
        mailbox = AIRequestMailbox(8)
        gate = OneShotSendGate()
        self.assertTrue(mailbox.claim_worker())
        gate.arm(8)
        self.assertTrue(mailbox.authorize_send(lambda: gate.authorize(8)))
        self.assertFalse(mailbox.authorize_send(lambda: gate.authorize(8)))
        self.assertTrue(mailbox.send_authorized)
        later = AIRequestMailbox(9)
        self.assertTrue(later.claim_worker())
        later.cancel()
        self.assertFalse(later.authorize_send(lambda: True))

    def test_learning_data_entry_keeps_confirmation_before_gate_and_local_request_wiring(self):
        source = (Path(__file__).resolve().parents[3] / "src" / "python" /
                  "shadowplayer_worker" / "app" / "scope_preview.py").read_text(encoding="utf-8")
        module = ast.parse(source)
        main = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        function = next(
            node for node in ast.walk(main)
            if isinstance(node, ast.FunctionDef) and node.name == "request_historical_review"
        )
        calls = [node for node in ast.walk(function) if isinstance(node, ast.Call)]
        names = [node.func.id for node in calls if isinstance(node.func, ast.Name)]
        self.assertIn("review_ai_request", names)
        self.assertIn("build_request_review", names)
        self.assertIn("prepare_historical_review", names)
        self.assertIn("arm", [node.func.attr for node in calls if isinstance(node.func, ast.Attribute)])
        review_call = next(
            node for node in ast.walk(function)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "review_ai_request"
        )
        arm_call = next(
            node for node in ast.walk(function)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "arm"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "ai_send_gate"
        )
        self.assertLess(review_call.lineno, arm_call.lineno)
        self.assertIn("purpose=HISTORICAL_REVIEW_PURPOSE", source)
        self.assertIn("Review selected row with local AI…", source)
        self.assertIn("Adopt suggestion for comparison…", source)
        self.assertIn("Preview and export isolated comparison…", source)
        self.assertIn("Choose Configure AI… here to verify a text-only Ollama local model.", source)
        self.assertIn("No screen permission or new frame is needed.", source)
        # OpenAI-Codex_SourceCode01: the new entry opens configuration only.
        config_button = next(
            node.value for node in main.body if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "historical_config_button"
                    for target in node.targets)
        )
        command = next(keyword.value for keyword in config_button.keywords if keyword.arg == "command")
        self.assertEqual(ast.unparse(command), "lambda: open_historical_ai_configuration()")
        open_configuration = next(
            node for node in main.body if isinstance(node, ast.FunctionDef)
            and node.name == "open_historical_ai_configuration"
        )
        self.assertCountEqual(
            [ast.unparse(call.func) for call in ast.walk(open_configuration) if isinstance(call, ast.Call)],
            ["learning_tabs.select", "str", "configure_ai"],
        )
        controls = next(
            node for node in ast.walk(main)
            if isinstance(node, ast.FunctionDef) and node.name == "update_historical_controls"
        )
        self.assertIn("configured", ast.unparse(controls))
        self.assertIn("Configure and verify one text-only Ollama local model in memory.", source)
        readme = (Path(__file__).resolve().parents[3] / "README.md").read_text(encoding="utf-8")
        section_start = readme.index("#### Local historical Teach review")
        self.assertLess(
            readme.index("Configure AI…", section_start),
            readme.index("Compare selected human holdout…", section_start),
        )
        self.assertIn("Other continuous control values", readme[section_start:])
        self.assertIn("compare again before requesting another review", readme[section_start:])

    def test_worker_preflight_is_tk_free_and_revocation_wins_before_send(self):
        source_path = (Path(__file__).resolve().parents[3] / "src" / "python" /
                       "shadowplayer_worker" / "app" / "scope_preview.py")
        tree = ast.parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        request = next(node for node in ast.walk(main)
                       if isinstance(node, ast.FunctionDef)
                       and node.name == "request_historical_review")
        functions = {node.name: node for node in ast.walk(request)
                     if isinstance(node, ast.FunctionDef)}
        worker_preflight = functions["worker_request_is_current"]
        worker_source = ast.unparse(worker_preflight)
        self.assertNotIn("review_tree", worker_source)
        self.assertNotIn("learning_tabs", worker_source)
        self.assertNotIn("root.", worker_source)
        self.assertNotIn("_selected_historical_row_is_current", worker_source)
        request_once = functions["request_once"]
        self.assertNotIn("current_request_ui", ast.unparse(request_once))
        self.assertIn("current_request_ui", ast.unparse(request))
        inspect_call = next(node for node in ast.walk(request_once)
                            if isinstance(node, ast.Call)
                            and isinstance(node.func, ast.Attribute)
                            and node.func.attr == "inspect")
        preflight = next(keyword.value for keyword in inspect_call.keywords
                         if keyword.arg == "preflight_is_current")
        self.assertIsInstance(preflight, ast.Name)
        self.assertEqual(preflight.id, "worker_request_is_current")

        plan = self._plan()
        mode, endpoint = provider_defaults("ollama_local")
        config = ProviderConfig(mode, endpoint, "synthetic-local-model",
                                provider="ollama_local", modality="text")
        identity = LocalModelIdentity(config.model, "d" * 64, 4321)
        proof = VerifiedLocalModel(identity, ("completion",), "text", endpoint)
        epoch = ReviewEpoch()
        ticket = epoch.begin()
        client = MultimodalClient(config)
        context = plan.context()
        prepared = client.prepare_request(
            None, context, purpose=HISTORICAL_REVIEW_PURPOSE,
        )
        request_review = build_request_review(
            prepared, None, config=config, context=context,
            purpose=HISTORICAL_REVIEW_PURPOSE,
        )
        snapshot = HistoricalRequestSnapshot(
            7, 91, ticket, plan, config, proof,
            prepared.context_json, prepared.body_sha256,
        )
        permit = HistoricalRequestPermit(snapshot)
        pending_wait = permit.select_wait(
            snapshot, request_review, epoch, config, proof, extended=False,
        )
        wait_started_at = monotonic()
        wait_selection = permit.activate_wait(
            pending_wait, snapshot, request_review, epoch,
            config, proof, wait_started_at,
        )
        self.assertIsNotNone(wait_selection)
        ui_thread = get_ident()

        class ThreadCheckingTree:
            def __init__(self):
                self.calls = []

            def selection(self):
                if get_ident() != ui_thread:
                    raise AssertionError("Tk selection was read from a worker thread")
                self.calls.append(get_ident())
                return (plan.candidate_id,)

        fake_tree = ThreadCheckingTree()
        fake_tree.selection()
        namespace = {
            "request_permit": permit,
            "historical_request_permit": permit,
            "request_snapshot": snapshot,
            "historical_review_epoch": epoch,
            "ai_config": config,
            "ai_local_model_proof": proof,
            "request_review": request_review,
            "wait_selection": wait_selection,
            "review_tree": fake_tree,
            "historical_request_wait_remaining": historical_request_wait_remaining,
            "monotonic": monotonic,
            "wait_started_at": wait_started_at,
        }
        exec(compile(ast.fix_missing_locations(ast.Module(
            body=[worker_preflight], type_ignores=[],
        )), "<historical worker preflight>", "exec"), namespace)
        outcomes = []
        worker = Thread(target=lambda: outcomes.append(
            namespace["worker_request_is_current"](),
        ))
        worker.start()
        worker.join(timeout=2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(outcomes, [True])
        self.assertEqual(fake_tree.calls, [ui_thread])

        mailbox = AIRequestMailbox(snapshot.request_token)
        gate = OneShotSendGate()
        self.assertTrue(mailbox.claim_worker())
        gate.arm(snapshot.request_token)
        permit.revoke()
        self.assertFalse(namespace["worker_request_is_current"]())
        self.assertFalse(mailbox.authorize_send(lambda: permit.authorize_once(
            snapshot, epoch, config, proof, gate, wait_selection=wait_selection,
        )))
        self.assertFalse(mailbox.send_authorized)
        gate.revoke(snapshot.request_token)
        epoch.invalidate()

    def test_adoption_export_and_buttons_bind_current_result_and_fit_two_rows(self):
        source_path = (Path(__file__).resolve().parents[3] / "src" / "python" /
                       "shadowplayer_worker" / "app" / "scope_preview.py")
        source = source_path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        functions = {node.name: node for node in ast.walk(main)
                     if isinstance(node, ast.FunctionDef)}
        adopt_text = ast.unparse(functions["adopt_historical_suggestion"])
        self.assertIn("generation_before == historical_review_generation", adopt_text)
        self.assertIn("historical_review_suggestion is suggestion", adopt_text)
        self.assertIn("historical_comparison_result is result_before", adopt_text)
        self.assertIn("historical_review_busy is False", adopt_text)
        self.assertIn("historical_suggestion_adopted is False", adopt_text)
        export_text = ast.unparse(functions["export_historical_comparison"])
        self.assertIn("historical_comparison_result is result", export_text)
        self.assertIn("historical_review_suggestion is suggestion", export_text)
        self.assertIn("generation == historical_review_generation", export_text)
        self.assertGreaterEqual(export_text.count("export_is_current()"), 5)
        self.assertIn("historical_suggestion_adopted = True", source)
        self.assertIn("historical_suggestion_adopted\n                and not historical_review_busy", source)
        self.assertIn('historical_review_actions.columnconfigure(0, weight=1)', source)
        self.assertIn('historical_review_actions.columnconfigure(1, weight=1)', source)
        self.assertIn('historical_request_button.grid(row=0, column=0, sticky="ew"', source)
        self.assertIn('historical_adopt_button.grid(row=0, column=1, sticky="ew"', source)
        self.assertIn('historical_reject_button.grid(row=1, column=0, sticky="ew"', source)
        self.assertIn('historical_export_button.grid(row=1, column=1, sticky="ew"', source)
        for scheduler_name in (
                "schedule_historical_request_poll",
                "schedule_historical_comparison_poll"):
            scheduler = ast.unparse(functions[scheduler_name])
            self.assertIn("generation != historical_review_generation", scheduler)
            self.assertIn("historical_review_after != callback_id[0]", scheduler)
        comparison_poll = ast.unparse(functions["_poll_historical_comparison"])
        self.assertIn("historical_review_plan is not plan", comparison_poll)
        self.assertIn("historical_review_suggestion is not suggestion", comparison_poll)
        self.assertIn("historical_comparison_result is not None", comparison_poll)


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
