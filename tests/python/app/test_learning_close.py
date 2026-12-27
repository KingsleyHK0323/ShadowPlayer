"""Headless regression checks for learning close protection. OpenAI-Codex_SourceCode04."""

from dataclasses import fields, replace
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app.learning_close import LearningFingerprint, LearningSaveHistory, learning_fingerprint
from shadowplayer_worker.app.scope_preview import learning_model_row_snapshot, typed_export_state_digest
from shadowplayer_worker.devices.human_input import TEACH_QUALITY_SCHEMA
from shadowplayer_worker.learning.learning_review import examples_from_rows
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.learning.temporal_imitation import TemporalImitation


def fingerprint(model, examples=(), temporal=None):
    return learning_fingerprint(model, examples, temporal, snapshot_rows=learning_model_row_snapshot,
                                digest=typed_export_state_digest)


def trained_model(zero=0):
    model = PlayStyle()
    for index in range(PlayStyle.MIN_SAMPLES):
        action = zero if index == 0 else -1 if index % 2 else 1
        model.record(index / 30, action * 50, 100, action)
    if not model.train():
        raise AssertionError("Expected a trained PlayStyle fixture")
    return model


class LearningFingerprintTests(unittest.TestCase):
    def test_empty_and_untrained_rows_without_a_source_ledger(self):
        history = LearningSaveHistory()
        self.assertIsNone(fingerprint(None))
        self.assertIsNone(fingerprint(PlayStyle()))
        self.assertEqual(history.missing(None), ())

        model = PlayStyle()
        model.record(0, 25, 100, 0)
        pending = fingerprint(model)
        self.assertEqual(pending.count, 1)
        self.assertIs(pending.ready, False)
        self.assertEqual(history.missing(pending), ("samples",))
        with self.assertRaises(ValueError):
            history.observe_export(pending, include_review=False, include_temporal=False)

        model = trained_model()
        ready_without_examples = fingerprint(model)
        self.assertTrue(model.ready)
        self.assertIs(ready_without_examples.ready, False)
        self.assertEqual(history.missing(ready_without_examples), ("samples",))
        with self.assertRaises(ValueError):
            history.observe_export(ready_without_examples, include_review=False, include_temporal=False)
        ready = fingerprint(model, examples_from_rows(model.recorded_samples(), "manual_keyboard"))
        self.assertIs(ready.ready, True)
        self.assertNotEqual(ready.core, ready_without_examples.core)

    def test_core_includes_typed_rows_real_sources_and_quality_but_no_identities(self):
        model = trained_model()
        examples = examples_from_rows(model.recorded_samples(), "manual_keyboard")
        original = fingerprint(model, examples)
        clone = trained_model()
        clone.unrelated_runtime = object()
        renamed = tuple(replace(item, example_id=f"private/example-{index}")
                        for index, item in enumerate(examples))
        self.assertEqual(fingerprint(clone, renamed), original)

        floating = trained_model(0.0)
        self.assertNotEqual(fingerprint(
            floating, examples_from_rows(floating.recorded_samples(), "manual_keyboard")
        ).core, original.core)
        reordered = list(model.recorded_samples())
        first, second = reordered[1:3]
        reordered[1] = (first[0], *second[1:])
        reordered[2] = (second[0], *first[1:])
        reordered_model = PlayStyle()
        for row in reordered:
            reordered_model.record(*row)
        self.assertTrue(reordered_model.train())
        self.assertNotEqual(fingerprint(reordered_model, examples_from_rows(
            reordered_model.recorded_samples(), "manual_keyboard",
        )).core, original.core)
        mixed = (replace(examples[0], source_category="manual_pointer"), *examples[1:])
        self.assertNotEqual(fingerprint(model, mixed).core, original.core)

        model.teach_quality = {
            "schema": TEACH_QUALITY_SCHEMA, "observations": model.sample_count,
            "direction_labels": model.sample_count - 1, "merged_short_press_intervals": 0,
            "merged_short_press_extra_taps": 0, "ambiguous_skipped_intervals": 0,
        }
        self.assertNotEqual(fingerprint(model, examples).core, original.core)
        self.assertEqual(tuple(field.name for field in fields(original)),
                         ("count", "ready", "core", "review", "temporal"))
        self.assertNotIn("private/example", repr(original))

    def test_only_known_v8_provenance_creates_a_review_component(self):
        model = trained_model()
        examples = examples_from_rows(
            model.recorded_samples(), ("reviewed_ai_annotation",) + ("manual_keyboard",) * (model.sample_count - 1),
        )
        unknown = fingerprint(model, examples)
        self.assertIsNone(unknown.review)
        local = fingerprint(model, (replace(examples[0], ai_mode="local"), *examples[1:]))
        cloud = fingerprint(model, (replace(examples[0], ai_mode="cloud"), *examples[1:]))
        interrupted = fingerprint(model, (*examples[:-1], replace(examples[-1], round_completed=False)))
        self.assertEqual({unknown.core, local.core, cloud.core, interrupted.core}, {unknown.core})
        self.assertEqual(len({local.review, cloud.review, interrupted.review}), 3)
        self.assertTrue(all(value is not None for value in (local.review, cloud.review, interrupted.review)))
        with self.assertRaises(ValueError):
            fingerprint(model, (*examples[:-1], replace(examples[-1], ai_mode="cloud")))

    def test_temporal_is_separate_and_ignores_runtime_state(self):
        model = PlayStyle()
        segments = []
        timestamp = 0.0
        for segment, dx in enumerate((-80, -64, -48, -32, -16, 0, 16, 32, 48, 64, 80)):
            for _ in range(3):
                model.record(timestamp, dx, 50, (dx > 0) - (dx < 0))
                segments.append(segment)
                timestamp += 1 / 30
        self.assertTrue(model.train())
        rows = model.trained_samples()
        temporal = TemporalImitation.fit(rows, segments)
        examples = examples_from_rows(rows, "manual_keyboard", range(len(rows)), segments)
        with_temporal = fingerprint(model, examples, temporal)
        base_only = fingerprint(model, examples)
        self.assertEqual(with_temporal.core, base_only.core)
        self.assertIsNone(base_only.temporal)
        self.assertIsNotNone(with_temporal.temporal)
        temporal.observe(30000.0, -40, 50)
        self.assertEqual(fingerprint(model, examples, temporal), with_temporal)
        with self.assertRaises(ValueError):
            fingerprint(model, (replace(examples[0], temporal_order=1), *examples[1:]), temporal)
        private_checkpoint = SimpleNamespace(
            to_dict=lambda: {**temporal.to_dict(), "window_path": "private/path"},
        )
        with self.assertRaises(ValueError):
            fingerprint(model, examples, private_checkpoint)

    def test_invalid_snapshot_rows_and_digest_fail_closed(self):
        model = trained_model()
        examples = examples_from_rows(model.recorded_samples(), "manual_keyboard")
        sample = model.recorded_samples()[0]
        for invalid_rows in ((sample,) * (PlayStyle.CAPACITY + 1), ((0, float("nan"), 1, 0),),
                             ((0, 1, 1, True),)):
            with self.subTest(count=len(invalid_rows)):
                with self.assertRaises(ValueError):
                    learning_fingerprint(model, (), None, snapshot_rows=lambda _model: (False, invalid_rows, ()),
                                         digest=typed_export_state_digest)
        with self.assertRaises(ValueError):
            learning_fingerprint(model, examples, None, snapshot_rows=learning_model_row_snapshot,
                                 digest=lambda _content: "private/path")
        with self.assertRaises(ValueError):
            fingerprint(model, (replace(examples[0], source_category="invalid"), *examples[1:]))


class LearningSaveHistoryTests(unittest.TestCase):
    def test_optional_exports_can_share_only_the_same_core_and_matching_content(self):
        history = LearningSaveHistory()
        active = LearningFingerprint(12, True, "a" * 64, "b" * 64, "c" * 64)
        self.assertEqual(history.missing(active), ("samples",))
        history.observe_export(active, include_review=False, include_temporal=False)
        self.assertEqual(history.missing(active), ("review", "temporal"))
        history.observe_export(active, include_review=True, include_temporal=False)
        self.assertEqual(history.missing(active), ("temporal",))

        other_core = replace(active, core="d" * 64)
        history.observe_export(other_core, include_review=False, include_temporal=True)
        self.assertEqual(history.missing(active), ("temporal",))
        self.assertEqual(history.missing(other_core), ("review",))
        history.observe_export(active, include_review=False, include_temporal=True)
        self.assertEqual(history.missing(active), ())
        self.assertEqual(history.missing(replace(active, review="e" * 64)), ("review",))

    def test_load_resets_history_and_acknowledges_the_imported_components(self):
        history = LearningSaveHistory()
        original = LearningFingerprint(12, True, "a" * 64, "b" * 64, "c" * 64)
        history.observe_export(original, include_review=True, include_temporal=True)
        imported = LearningFingerprint(12, True, "f" * 64, None, "c" * 64)
        history.observe_load(imported)
        self.assertEqual(history.missing(imported), ())
        self.assertEqual(history.missing(original), ("samples",))
        history.observe_load(None)
        self.assertEqual(history.missing(None), ())
        self.assertEqual(history.missing(imported), ("samples",))

    def test_undo_can_match_recent_saved_content_but_history_cannot_grow(self):
        history = LearningSaveHistory()
        saved = tuple(LearningFingerprint(12, True, f"{index:064x}", None, None) for index in range(5))
        for item in saved:
            history.observe_export(item, include_review=False, include_temporal=False)
        self.assertEqual(history.missing(replace(saved[-2])), ())
        self.assertEqual(history.missing(saved[0]), ("samples",))
        self.assertEqual(len(history._saved), 4)
        self.assertTrue(all(type(item) is LearningFingerprint for item in history._saved))

    def test_malformed_export_does_not_acknowledge_unsaved_content(self):
        history = LearningSaveHistory()
        pending = LearningFingerprint(1, False, "a" * 64, None, None)
        active = LearningFingerprint(12, True, "d" * 64, None, None)
        with self.assertRaises(ValueError):
            history.observe_export(pending, include_review=False, include_temporal=False)
        with self.assertRaises(ValueError):
            history.observe_export(active, include_review=1, include_temporal=False)
        with self.assertRaises(ValueError):
            history.observe_export(active, include_review=True, include_temporal=False)
        self.assertEqual(history.missing(pending), ("samples",))
        self.assertEqual(history.missing(active), ("samples",))


if __name__ == "__main__":
    unittest.main()
