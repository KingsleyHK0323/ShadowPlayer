"""Local evaluation of the last confirmed visual segment. OpenAI-Codex."""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Literal

from shadowplayer_worker.teaching import visual_teaching as _visual


PredictionStatus = Literal["supported", "unknown", "conflict", "not_evaluated"]


class EvaluationCancelled(Exception):
    """The caller cancelled this temporary evaluation."""


@dataclass(frozen=True, slots=True)
class EvaluationRow:
    """One held-out result without its feature descriptor."""

    example_id: int
    label_id: int
    confirmed_label: str
    taught_label: bool
    duplicate_in_training: bool
    duplicate_conflict: bool
    status: PredictionStatus
    predicted_label_id: int | None
    predicted_label: str | None
    action: float | None
    predicted_action: float | None


@dataclass(frozen=True, slots=True)
class EvaluationMetrics:
    """Counts and denominators for one held-out subset."""

    total: int
    taught: int
    correct: int
    wrong: int
    unknown: int
    conflict: int
    unseen: int
    unseen_unknown: int
    unseen_conflict: int
    unseen_accepted: int
    action_labeled: int
    action_answered: int
    direction_correct: int
    label_and_direction_correct: int
    absolute_error_sum: float

    @property
    def coverage(self):
        return _ratio(self.correct + self.wrong, self.taught)

    @property
    def answered_accuracy(self):
        return _ratio(self.correct, self.correct + self.wrong)

    @property
    def action_coverage(self):
        return _ratio(self.action_answered, self.action_labeled)

    @property
    def direction_accuracy(self):
        return _ratio(self.direction_correct, self.action_labeled)

    @property
    def joint_accuracy(self):
        return _ratio(self.label_and_direction_correct, self.action_labeled)

    @property
    def mean_absolute_error(self):
        return _ratio(self.absolute_error_sum, self.action_answered)


@dataclass(frozen=True, slots=True)
class SourceActionMetrics:
    """Action scores for held-out rows with one explicitly recorded source."""

    source: str
    labeled: int
    answered: int
    direction_correct: int
    label_and_direction_correct: int
    absolute_error_sum: float

    @property
    def coverage(self):
        return _ratio(self.answered, self.labeled)

    @property
    def direction_accuracy(self):
        return _ratio(self.direction_correct, self.labeled)

    @property
    def joint_accuracy(self):
        return _ratio(self.label_and_direction_correct, self.labeled)

    @property
    def mean_absolute_error(self):
        return _ratio(self.absolute_error_sum, self.answered)


@dataclass(frozen=True, slots=True)
class VisualEvaluation:
    """A temporary result. Missing metrics mean the earlier segments could not fit."""

    reason: str | None
    training_segments: tuple[int, ...]
    held_out_segment: int | None
    training_count: int
    held_out_count: int
    rows: tuple[EvaluationRow, ...]
    all_metrics: EvaluationMetrics | None
    nonduplicate_metrics: EvaluationMetrics | None
    source_metrics: tuple[SourceActionMetrics, ...] = ()
    nonduplicate_source_metrics: tuple[SourceActionMetrics, ...] = ()


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _direction(value):
    return 0 if value == 0 else 1 if value > 0 else -1


def _descriptor_key(feature):
    return feature.luma_grid, feature.chroma_grid, feature.aspect_ratio_milli


def _metrics(rows):
    taught = correct = wrong = unknown = conflict = 0
    unseen = unseen_unknown = unseen_conflict = unseen_accepted = 0
    action_labeled = action_answered = direction_correct = joint = 0
    errors = []
    for row in rows:
        if row.taught_label:
            taught += 1
            if row.status == "supported":
                if row.predicted_label_id == row.label_id:
                    correct += 1
                else:
                    wrong += 1
            elif row.status == "unknown":
                unknown += 1
            elif row.status == "conflict":
                conflict += 1
        else:
            unseen += 1
            if row.status == "supported":
                unseen_accepted += 1
            elif row.status == "unknown":
                unseen_unknown += 1
            elif row.status == "conflict":
                unseen_conflict += 1
        if row.action is not None:
            action_labeled += 1
            if row.predicted_action is not None:
                action_answered += 1
                errors.append(abs(row.action - row.predicted_action))
                if _direction(row.action) == _direction(row.predicted_action):
                    direction_correct += 1
                    if row.predicted_label_id == row.label_id:
                        joint += 1
    return EvaluationMetrics(
        len(rows), taught, correct, wrong, unknown, conflict, unseen,
        unseen_unknown, unseen_conflict, unseen_accepted, action_labeled,
        action_answered, direction_correct, joint, math.fsum(errors),
    )


def _source_metrics(held_out, predictions, results, *, exclude_duplicates):
    metrics = []
    for source in _visual.ACTION_SOURCES:
        labeled = answered = correct = joint = 0
        errors = []
        for row, prediction, result in zip(held_out, predictions[source], results):
            if (exclude_duplicates and result.duplicate_in_training
                    or row.input_source != source or row.action is None):
                continue
            labeled += 1
            if prediction.action is None:
                continue
            answered += 1
            errors.append(abs(row.action - prediction.action))
            if _direction(row.action) == _direction(prediction.action):
                correct += 1
                if prediction.label_id == row.label_id:
                    joint += 1
        metrics.append(SourceActionMetrics(source, labeled, answered, correct, joint, math.fsum(errors)))
    return tuple(metrics)


def _check_cancelled(cancelled):
    if cancelled is not None and cancelled() is True:
        raise EvaluationCancelled("The temporary review was cancelled")


def evaluate_last_segment(examples, *, cancelled=None, include_source_metrics=False) -> VisualEvaluation:
    """Evaluate the final whole segment using a new model fitted on earlier segments.

    Only validated VisualExample rows are accepted. The optional cancellation
    check lets a caller stop a long review between observations. Optional
    source metrics use independent models for each fixed source before scoring
    held-out answers. No model or feature descriptors are returned.
    """
    if cancelled is not None and not callable(cancelled):
        raise ValueError("cancelled must be a callable or None")
    if type(include_source_metrics) is not bool:
        raise ValueError("include_source_metrics must be a boolean")
    _check_cancelled(cancelled)
    if not isinstance(examples, (tuple, list)) or len(examples) > _visual.MAX_EXAMPLES:
        raise ValueError("Examples must be an ordered list or tuple of at most 512 rows")
    checked = []
    for row in examples:
        _check_cancelled(cancelled)
        if not isinstance(row, _visual.VisualExample) or not isinstance(row.feature, _visual.VisualFeature):
            raise ValueError("Each row must be a validated VisualExample")
        checked.append(replace(row, feature=replace(row.feature)))
    rows, _anchor, _labels = _visual._validated_examples(checked, require_fit=False)
    if not rows:
        return VisualEvaluation("no_examples", (), None, 0, 0, (), None, None)
    segment_ids = tuple(dict.fromkeys(row.segment_id for row in rows))
    last_segment = segment_ids[-1]
    training = tuple(row for row in rows if row.segment_id != last_segment)
    held_out = tuple(row for row in rows if row.segment_id == last_segment)
    training_labels = {row.label_id for row in training}
    counts = {}
    actions = {}
    descriptors = {}
    for row in training:
        counts[row.label_id] = counts.get(row.label_id, 0) + 1
        if row.action is not None:
            actions.setdefault(row.label_id, set()).add(_direction(row.action))
        descriptors.setdefault(_descriptor_key(row.feature), []).append((row.label_id, row.action))

    reason = None
    if not training:
        reason = "no_earlier_segment"
    elif len(training) < _visual.MIN_EXAMPLES:
        reason = "too_few_training_rows"
    elif len(training_labels) < 2:
        reason = "too_few_training_labels"
    elif any(count < _visual.MIN_EXAMPLES_PER_LABEL for count in counts.values()):
        reason = "too_few_rows_per_label"
    elif (not include_source_metrics
          and any(len(directions) > 1 for directions in actions.values())):
        reason = "conflicting_training_actions"

    model = None
    if reason is None:
        _check_cancelled(cancelled)
        try:
            model = _visual.VisualTeachingModel.fit(training)
        except ValueError:
            reason = "training_rejected"
    predictions = []
    source_predictions = {}
    if model is not None and include_source_metrics:
        for index, source in enumerate(_visual.ACTION_SOURCES):
            _check_cancelled(cancelled)
            source_model = model if index == 0 else _visual.VisualTeachingModel.fit(training)
            source_predictions[source] = []
            for row in held_out:
                _check_cancelled(cancelled)
                prediction = source_model.observe(
                    row.relative_time_ms, row.feature, action_source=source,
                    include_combined_action=index == 0,
                )
                source_predictions[source].append(prediction)
                if index == 0:
                    predictions.append(replace(prediction, action=prediction.combined_action))
    elif model is not None:
        for row in held_out:
            _check_cancelled(cancelled)
            predictions.append(model.observe(row.relative_time_ms, row.feature))
    _check_cancelled(cancelled)

    results = []
    for index, row in enumerate(held_out):
        duplicates = descriptors.get(_descriptor_key(row.feature), ())
        duplicate_conflict = any(
            label != row.label_id or (
                action is not None and row.action is not None
                and _direction(action) != _direction(row.action)
            )
            for label, action in duplicates
        )
        prediction = predictions[index] if model is not None else None
        results.append(EvaluationRow(
            row.example_id, row.label_id, row.confirmed_label, row.label_id in training_labels,
            bool(duplicates), duplicate_conflict,
            prediction.status if prediction is not None else "not_evaluated",
            prediction.label_id if prediction is not None else None,
            prediction.confirmed_label if prediction is not None else None,
            row.action, prediction.action if prediction is not None else None,
        ))
    results = tuple(results)
    return VisualEvaluation(
        reason, segment_ids[:-1], last_segment, len(training), len(held_out), results,
        _metrics(results) if model is not None else None,
        _metrics(tuple(row for row in results if not row.duplicate_in_training))
        if model is not None else None,
        _source_metrics(held_out, source_predictions, results, exclude_duplicates=False)
        if source_predictions else (),
        _source_metrics(held_out, source_predictions, results, exclude_duplicates=True)
        if source_predictions else (),
    )


# OpenAI-Codex
