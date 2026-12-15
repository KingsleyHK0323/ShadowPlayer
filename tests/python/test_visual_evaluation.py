"""Synthetic offline tests for held-out visual reviews. OpenAI-Codex."""

from dataclasses import replace
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "python"))
from shadowplayer_worker import visual_evaluation as evaluation
from shadowplayer_worker import visual_teaching as visual


class VisualEvaluationTests(unittest.TestCase):
    REGION = (0.1, 0.2, 0.5, 0.8)

    def feature(self, kind=0, *, detail=0):
        luma = tuple(
            (40 if index % 4 < 2 else 180) if kind == 0 else
            (180 if index % 4 < 2 else 40) if kind == 1 else
            (40 if index % 8 < 4 else 180)
            for index in range(visual.LUMA_VALUE_COUNT)
        )
        if detail:
            luma = (luma[0] + detail,) + luma[1:]
        return visual.VisualFeature(luma, (85, 85) * (visual.CHROMA_VALUE_COUNT // 2),
                                    1000, 110, 100)

    def row(self, number, label=1, segment=1, time=0, action=None, kind=None, detail=0):
        return visual.VisualExample(
            number, self.feature(label - 1 if kind is None else kind, detail=detail),
            label, f"Label {label}", time, segment, action, self.REGION,
            "no_action" if action is None else "keyboard",
        )

    def training(self):
        return (
            self.row(1, 1, 1, 0, -1), self.row(2, 1, 1, 10, -1),
            self.row(3, 2, 2, 0, 1), self.row(4, 2, 2, 10, 1),
        )

    def test_whole_last_segment_is_held_out_without_answer_leakage(self):
        rows = self.training() + (
            self.row(5, 1, 3, 0, -0.5),
            self.row(6, 2, 3, 10, 0.5, detail=1),
            self.row(7, 3, 3, 20, None, kind=0),
        )
        original_fit, original_observe = visual.VisualTeachingModel.fit, visual.VisualTeachingModel.observe
        calls = []

        def observe(model, timestamp, feature):
            calls.append((model, timestamp, feature))
            return original_observe(model, timestamp, feature)

        with patch.object(visual.VisualTeachingModel, "fit", wraps=original_fit) as fit, \
                patch.object(visual.VisualTeachingModel, "observe", observe):
            result = evaluation.evaluate_last_segment(rows)
        self.assertEqual(fit.call_count, 1)
        self.assertEqual(tuple(row.example_id for row in fit.call_args.args[0]), (1, 2, 3, 4))
        self.assertEqual([entry[1] for entry in calls], [0, 10, 20])
        self.assertEqual([entry[2] for entry in calls], [row.feature for row in rows[4:]])
        self.assertIsNone(result.reason)
        self.assertEqual(result.training_segments, (1, 2))
        self.assertEqual(result.held_out_segment, 3)
        self.assertEqual([row.status for row in result.rows], ["supported"] * 3)
        self.assertEqual([row.duplicate_in_training for row in result.rows], [True, False, True])
        self.assertTrue(result.rows[2].duplicate_conflict)
        self.assertFalse(result.rows[2].taught_label)
        self.assertEqual(result.all_metrics.unseen_accepted, 1)
        self.assertEqual(result.all_metrics.taught, 2)
        self.assertEqual(result.all_metrics.correct, 2)
        self.assertEqual(result.nonduplicate_metrics.total, 1)
        self.assertEqual(result.all_metrics.action_labeled, 2)
        self.assertEqual(result.all_metrics.direction_correct, 2)
        self.assertAlmostEqual(result.all_metrics.mean_absolute_error, 0.5)
        self.assertFalse(hasattr(result.rows[0], "feature"))

        changed_answers = rows[:4] + tuple(
            replace(row, label_id=2, confirmed_label="Label 2", action=0.0, input_source="keyboard")
            for row in rows[4:]
        )
        second = evaluation.evaluate_last_segment(changed_answers)
        self.assertEqual(
            [(r.status, r.predicted_label_id, r.predicted_action) for r in result.rows],
            [(r.status, r.predicted_label_id, r.predicted_action) for r in second.rows],
        )

    def test_scoring_distinguishes_unknown_conflict_unseen_zero_and_missing_action(self):
        rows = self.training() + (
            self.row(5, 1, 3, 0, 0.0, detail=1),
            self.row(6, 2, 3, 10, None, detail=1),
            self.row(7, 3, 3, 20, 0.5, kind=2),
            self.row(8, 3, 3, 30, None, kind=2, detail=1),
        )
        predictions = iter((
            SimpleNamespace(status="supported", label_id=2, confirmed_label="Label 2", action=0.0),
            SimpleNamespace(status="unknown", label_id=None, confirmed_label=None, action=None),
            SimpleNamespace(status="conflict", label_id=None, confirmed_label=None, action=None),
            SimpleNamespace(status="unknown", label_id=None, confirmed_label=None, action=None),
        ))
        model = SimpleNamespace(observe=lambda *_: next(predictions))
        with patch.object(visual.VisualTeachingModel, "fit", return_value=model):
            result = evaluation.evaluate_last_segment(rows)
        m = result.all_metrics
        self.assertEqual((m.taught, m.correct, m.wrong, m.unknown, m.conflict), (2, 0, 1, 1, 0))
        self.assertEqual((m.unseen, m.unseen_unknown, m.unseen_conflict, m.unseen_accepted), (2, 1, 1, 0))
        self.assertEqual((m.action_labeled, m.action_answered, m.direction_correct), (2, 1, 1))
        self.assertEqual(m.label_and_direction_correct, 0)
        self.assertEqual(m.coverage, 0.5)
        self.assertEqual(m.answered_accuracy, 0.0)
        self.assertEqual(m.action_coverage, 0.5)
        self.assertEqual(m.direction_accuracy, 0.5)
        self.assertEqual(m.mean_absolute_error, 0.0)

    def test_unavailable_and_empty_denominators_are_explicit(self):
        self.assertEqual(evaluation.evaluate_last_segment(()).reason, "no_examples")
        single = evaluation.evaluate_last_segment(self.training()[:2])
        self.assertEqual(single.reason, "no_earlier_segment")
        self.assertIsNone(single.all_metrics)
        self.assertEqual([row.status for row in single.rows], ["not_evaluated"] * 2)
        short = evaluation.evaluate_last_segment(self.training()[:3])
        self.assertEqual(short.reason, "too_few_training_rows")
        only_one_label = tuple(replace(row, label_id=1, confirmed_label="Label 1")
                               for row in self.training())
        extra = self.row(5, 1, 3, 0)
        self.assertEqual(evaluation.evaluate_last_segment(only_one_label + (extra,)).reason,
                         "too_few_training_labels")
        conflict = list(self.training() + (self.row(5, 1, 3, 0),))
        conflict[1] = replace(conflict[1], action=1.0)
        self.assertEqual(evaluation.evaluate_last_segment(conflict).reason, "conflicting_training_actions")
        all_duplicate = evaluation.evaluate_last_segment(
            self.training() + (self.row(5, 1, 3, 0),)
        )
        self.assertEqual(all_duplicate.nonduplicate_metrics.total, 0)
        self.assertIsNone(all_duplicate.nonduplicate_metrics.coverage)
        self.assertIsNone(all_duplicate.all_metrics.action_coverage)
        self.assertIsNone(all_duplicate.all_metrics.mean_absolute_error)

    def test_validation_rejects_mixed_projects_order_ids_and_mappings(self):
        rows = self.training()
        bad = (
            rows + (rows[0],),
            rows + (self.row(5, 1, 1, 0),),
            rows + (replace(self.row(5, 1, 3, 0), normalized_region=(0.2, 0.2, 0.5, 0.8)),),
            rows + (replace(self.row(5, 1, 3, 0), confirmed_label="Other"),),
            rows + (self.row(5, 1, 3, 1),),
            rows + (object(),),
        )
        for candidate in bad:
            with self.subTest(candidate=candidate[-1].__class__.__name__), self.assertRaises(ValueError):
                evaluation.evaluate_last_segment(candidate)
        forged = replace(rows[0])
        object.__setattr__(forged, "relative_time_ms", True)
        with self.assertRaises(ValueError):
            evaluation.evaluate_last_segment((forged,))
        with self.assertRaises(ValueError):
            evaluation.evaluate_last_segment(rows, cancelled=True)

    def test_limit_and_cancellation_do_not_touch_active_model(self):
        training = self.training()
        active = visual.VisualTeachingModel.fit(training)
        active.observe(0, training[0].feature)
        original = active.examples
        held = tuple(self.row(index, 1, 3, (index - 5) * 10) for index in range(5, 513))
        result = evaluation.evaluate_last_segment(training + held)
        self.assertEqual(result.held_out_count, 508)
        self.assertEqual(len(result.rows), 508)
        self.assertIs(active.examples, original)
        self.assertEqual(active.observe(1, training[0].feature).label_id, 1)
        with self.assertRaises(ValueError):
            evaluation.evaluate_last_segment(training + held + (self.row(513, 1, 3, 5080),))
        with self.assertRaises(evaluation.EvaluationCancelled):
            evaluation.evaluate_last_segment(training, cancelled=lambda: True)
        stopped = [False]
        original_observe = visual.VisualTeachingModel.observe

        def stop_after_first(model, timestamp, feature):
            prediction = original_observe(model, timestamp, feature)
            stopped[0] = True
            return prediction

        with patch.object(visual.VisualTeachingModel, "observe", stop_after_first):
            with self.assertRaises(evaluation.EvaluationCancelled):
                evaluation.evaluate_last_segment(training + held[:2], cancelled=lambda: stopped[0])
        self.assertEqual(active.observe(2, training[0].feature).label_id, 1)

    def test_direct_import_mode(self):
        directory = ROOT / "src" / "python" / "shadowplayer_worker"
        spec = importlib.util.spec_from_file_location("visual_evaluation_direct", directory / "visual_evaluation.py")
        module = importlib.util.module_from_spec(spec)
        with patch.object(sys, "path", [str(directory), *sys.path]):
            sys.modules[spec.name] = module
            try:
                spec.loader.exec_module(module)
                self.assertEqual(module.evaluate_last_segment(()).reason, "no_examples")
            finally:
                del sys.modules[spec.name]


# OpenAI-Codex
if __name__ == "__main__":
    unittest.main()
