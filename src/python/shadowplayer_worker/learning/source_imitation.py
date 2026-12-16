"""Opt-in, source-isolated imitation plans for reviewed Signal Catch Teach data.

This module produces numeric suggestions only. It never emits keyboard, pointer,
or controller input and never changes the active PlayStyle.

OpenAI-Codex_beta35_device_policy

OpenAI-Codex
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from math import isfinite

from shadowplayer_worker.learning.learning_review import ReviewedExample, review_provenance_for_export
from shadowplayer_worker.perception.numeric_selection import (
    ComparisonHoldout,
    comparison_holdout_for_selection,
    numeric_comparison_identity,
)
from shadowplayer_worker.learning.play_style import PlayStyle

SOURCE_CATEGORIES = (
    "manual_keyboard",
    "manual_pointer",
    "manual_game_controller",
)
_CONTINUOUS_SOURCES = frozenset(SOURCE_CATEGORIES[1:])
_EXCLUSION_REASONS = (
    "comparison_holdout",
    "different_source",
    "round_not_completed",
    "wrong_action_type",
    "out_of_canvas",
)
_CANVAS_WIDTH = 480.0
_CANVAS_HEIGHT = 300.0
_HORIZONTAL_SCALE = 48.0
_VERTICAL_SCALE = 120.0
_MAX_NEIGHBORS = 7
_MIN_NEIGHBORS = 3
_MIN_SOURCE_VOTES = 2
_MIN_DIRECTION_SHARE = 0.60
_STRONG_ACTION = 0.5
_CONFLICT_MAJORITY = 0.80
_WEIGHT_EPSILON = 1e-12


@dataclass(frozen=True, slots=True)
class SourcePolicyPlan:
    """Read-only plan with a policy only when source data is ready."""

    ready: bool
    reason: str
    source_category: str
    eligible_count: int
    excluded_count: int
    policy: SourceImitationPolicy | None
    eligible_ids: tuple[str, ...]
    exclusion_counts: tuple[tuple[str, int], ...]


@dataclass(frozen=True, slots=True)
class SourceImitationPolicy:
    """Immutable same-source nearest-neighbor policy with explicit abstention."""

    source_category: str
    _samples: tuple[tuple[float, float, int | float], ...] = field(repr=False)
    _min_dx: float = field(init=False, repr=False)
    _max_dx: float = field(init=False, repr=False)
    _min_dy: float = field(init=False, repr=False)
    _max_dy: float = field(init=False, repr=False)

    def __post_init__(self) -> None:
        _validate_source_category(self.source_category)
        if (type(self._samples) is not tuple
                or not PlayStyle.MIN_SAMPLES <= len(self._samples) <= PlayStyle.CAPACITY):
            raise ValueError("Source policy samples are outside the supported count")
        normalized = []
        for sample in self._samples:
            if type(sample) is not tuple or len(sample) != 3:
                raise ValueError("A source policy sample must contain dx, dy and action")
            dx = _coordinate(sample[0], "dx")
            dy = _coordinate(sample[1], "dy")
            if dy < 0:
                raise ValueError("dy must be nonnegative")
            action = sample[2]
            if not _action_is_eligible(self.source_category, action):
                raise ValueError("Source policy action type does not match its source")
            normalized.append((dx, dy, action))
        if len({(type(action), action) for _dx, _dy, action in normalized}) < 2:
            raise ValueError("Source policy actions must contain at least two values")
        object.__setattr__(self, "_samples", tuple(normalized))
        object.__setattr__(self, "_min_dx", min(sample[0] for sample in normalized))
        object.__setattr__(self, "_max_dx", max(sample[0] for sample in normalized))
        object.__setattr__(self, "_min_dy", min(sample[1] for sample in normalized))
        object.__setattr__(self, "_max_dy", max(sample[1] for sample in normalized))

    @property
    def ready(self) -> bool:
        return len(self._samples) >= PlayStyle.MIN_SAMPLES

    def predict_supported_with_reason(
        self, dx: int | float, dy: int | float
    ) -> tuple[int | float | None, str]:
        """Return a supported action or abstain without emitting device input."""
        x = _coordinate(dx, "dx")
        y = _coordinate(dy, "dy")
        if y < 0:
            raise ValueError("dy must be nonnegative")
        if not self.ready:
            return None, "untrained"
        if not (self._min_dx <= x <= self._max_dx and self._min_dy <= y <= self._max_dy):
            return None, "out_of_range"

        nearby = []
        for sample_x, sample_y, action in self._samples:
            horizontal = (sample_x - x) / _HORIZONTAL_SCALE
            vertical = (sample_y - y) / _VERTICAL_SCALE
            distance_squared = horizontal * horizontal + vertical * vertical
            if distance_squared <= 1.0:
                nearby.append((distance_squared, sample_x, sample_y, action))
        if len(nearby) < _MIN_NEIGHBORS:
            return None, "insufficient_support"

        nearest_distance = min(item[0] for item in nearby)
        nearest_poses = {
            (sample_x, sample_y)
            for distance, sample_x, sample_y, _action in nearby
            if distance == nearest_distance
        }
        for pose in nearest_poses:
            actions = [
                action for _distance, sample_x, sample_y, action in nearby
                if (sample_x, sample_y) == pose
            ]
            negative_strength = sum(
                abs(float(action)) for action in actions
                if float(action) <= -_STRONG_ACTION
            )
            positive_strength = sum(
                float(action) for action in actions
                if float(action) >= _STRONG_ACTION
            )
            total_strength = negative_strength + positive_strength
            if (negative_strength > 0 and positive_strength > 0
                    and max(negative_strength, positive_strength) / total_strength
                    < _CONFLICT_MAJORITY):
                return None, "conflicting_actions"

        cutoff = sorted(item[0] for item in nearby)[:_MAX_NEIGHBORS][-1]
        selected = [item for item in nearby if item[0] <= cutoff]
        weights = [
            (1.0 / (distance + max(nearest_distance, _WEIGHT_EPSILON)), action)
            for distance, _sample_x, _sample_y, action in selected
        ]
        vote_weights = {-1: 0.0, 0: 0.0, 1: 0.0}
        vote_counts = {-1: 0, 0: 0, 1: 0}
        for weight, action in weights:
            direction = _direction(action)
            vote_weights[direction] += weight
            vote_counts[direction] += 1
        total_weight = sum(vote_weights.values())
        if total_weight <= 0:
            return None, "insufficient_support"
        winner = max(vote_weights, key=vote_weights.__getitem__)
        if (vote_counts[winner] < _MIN_SOURCE_VOTES
                or vote_weights[winner] < _MIN_DIRECTION_SHARE * total_weight):
            return None, "conflicting_actions"
        if self.source_category == "manual_keyboard":
            return int(winner), "supported"
        if winner == 0:
            return 0.0, "supported"

        winning = [
            (weight, action) for weight, action in weights
            if _direction(action) == winner
        ]
        denominator = sum(weight for weight, _action in winning)
        prediction = sum(weight * float(action) for weight, action in winning) / denominator
        if not isfinite(prediction):
            return None, "insufficient_support"
        prediction = max(-1.0, min(1.0, prediction))
        return float(prediction), "supported"


@dataclass(frozen=True, slots=True)
class SourcePolicyPrediction:
    """One immutable, coordinate-only prediction against a reviewed holdout row."""

    sample_id: str
    expected_action: int | float
    prediction: int | float | None
    reason: str
    outcome: str
    exact_action_match: bool | None
    absolute_value_error: float | None
    absolute_magnitude_error: float | None


@dataclass(frozen=True, slots=True)
class SourcePolicyMetrics:
    """Metrics with explicit labelled, supported and common-error denominators.

    Direction accuracy divides correct rows by every selected holdout row;
    supported direction accuracy divides by supported predictions. Float error
    MAEs divide only by predictions with a float result, and common MAEs use the
    intersection where every compared policy returned a float.
    """

    strategy: str
    status: str
    reason: str | None
    training_count: int
    holdout_count: int
    support_count: int | None
    correct_count: int | None
    incorrect_count: int | None
    unknown_count: int | None
    direction_denominator: int
    direction_accuracy: float | None
    supported_direction_accuracy: float | None
    exact_action_match_count: int | None
    value_error_denominator: int
    value_error_count: int
    value_error_mae_denominator: int
    value_mae: float | None
    magnitude_error_denominator: int
    magnitude_error_count: int
    magnitude_error_mae_denominator: int
    magnitude_mae: float | None
    common_value_error_denominator: int
    common_value_mae: float | None
    common_magnitude_error_denominator: int
    common_magnitude_mae: float | None
    predictions: tuple[SourcePolicyPrediction, ...]


@dataclass(frozen=True, slots=True)
class SourcePolicyComparison:
    """Paired old-mixed, old-source and candidate results over one holdout."""

    status: str
    reason: str | None
    source_category: str
    holdout_count: int
    common_float_prediction_count: int
    strategies: tuple[SourcePolicyMetrics, ...]


def _finite_number(value: object, name: str) -> float:
    if type(value) not in (int, float):
        raise ValueError(f"{name} must be an int or float, excluding bool")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} is outside the supported numeric range") from exc
    if not isfinite(number):
        raise ValueError(f"{name} must be finite")
    if type(value) is int and int(number) != value:
        raise ValueError(f"{name} integer is not exactly representable as a float")
    return number


def _coordinate(value: object, name: str) -> float:
    number = _finite_number(value, name)
    if name == "dx" and not -_CANVAS_WIDTH <= number <= _CANVAS_WIDTH:
        raise ValueError("dx is outside the Signal Catch canvas range")
    if name == "dy" and not 0 <= number <= _CANVAS_HEIGHT:
        raise ValueError("dy is outside the Signal Catch canvas range")
    return number


def _inside_canvas(dx: object, dy: object) -> bool:
    try:
        x = _finite_number(dx, "dx")
        y = _finite_number(dy, "dy")
    except ValueError:
        return False
    return -_CANVAS_WIDTH <= x <= _CANVAS_WIDTH and 0 <= y <= _CANVAS_HEIGHT


def _validate_source_category(source_category: object) -> None:
    if type(source_category) is not str or source_category not in SOURCE_CATEGORIES:
        raise ValueError("Choose one explicit manual input source category")


def _action_is_eligible(source_category: str, action: object) -> bool:
    if source_category == "manual_keyboard":
        return type(action) is int and action in (-1, 0, 1)
    if source_category in _CONTINUOUS_SOURCES:
        return type(action) is float and isfinite(action) and -1.0 <= action <= 1.0
    return False


def _validate_ledger(
    play_style: PlayStyle,
    examples: object,
) -> tuple[ReviewedExample, ...]:
    if type(play_style) is not PlayStyle:
        raise ValueError("A current PlayStyle model is required")
    if type(examples) not in (tuple, list) or len(examples) > PlayStyle.CAPACITY:
        raise ValueError("The reviewed example ledger must be a bounded sequence")
    examples = tuple(examples)
    if len(examples) != play_style.sample_count:
        raise ValueError("The reviewed ledger does not align with the current PlayStyle rows")
    if not examples:
        return examples
    if any(type(item) is not ReviewedExample for item in examples):
        raise ValueError("The ledger must contain ReviewedExample values")
    ids = tuple(item.example_id for item in examples)
    if (any(type(value) is not str or not value or len(value) > 256 for value in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("The reviewed ledger has invalid or duplicate example IDs")

    previous_time = -1.0
    for item in examples:
        if type(item.row) is not tuple or len(item.row) != 4:
            raise ValueError("Each reviewed row must be an immutable four-value tuple")
        timestamp = _finite_number(item.row[0], "timestamp")
        dx = _finite_number(item.row[1], "dx")
        dy = _finite_number(item.row[2], "dy")
        if timestamp < 0 or timestamp < previous_time or dy < 0:
            raise ValueError("Reviewed rows must use valid relative time and coordinates")
        previous_time = timestamp

    temporal_rows = []
    for index, item in enumerate(examples):
        if item.temporal_order is None:
            if item.temporal_segment is not None:
                raise ValueError("A temporal segment requires a temporal order")
            continue
        if type(item.temporal_order) is not int or type(item.temporal_segment) is not int:
            raise ValueError("Temporal ledger fields must be integers")
        temporal_rows.append((item.temporal_order, index, item.temporal_segment))
    temporal_rows.sort(key=lambda entry: entry[0])
    temporal_indices = tuple(index for _order, index, _segment in temporal_rows)
    temporal_segments = tuple(segment for _order, _index, segment in temporal_rows)

    recorded = play_style.recorded_samples()
    trained = play_style.trained_samples() if play_style.ready else recorded
    sources = tuple(item.source_category for item in examples)
    review_provenance_for_export(
        recorded,
        trained,
        examples,
        sample_sources=sources,
        temporal_indices=temporal_indices,
        temporal_segments=temporal_segments,
    )
    return examples


def _holdout_ids(
    examples: tuple[ReviewedExample, ...], holdout: ComparisonHoldout | None
) -> frozenset[str]:
    if holdout is None:
        return frozenset()
    return frozenset(comparison_holdout_for_selection(examples, holdout))


def _eligibility_reason(item: ReviewedExample, source_category: str) -> str | None:
    if item.source_category != source_category:
        return "different_source"
    if item.round_completed is not True:
        return "round_not_completed"
    if not _action_is_eligible(source_category, item.row[3]):
        return "wrong_action_type"
    if not _inside_canvas(item.row[1], item.row[2]):
        return "out_of_canvas"
    return None


def _eligible_rows(
    examples: tuple[ReviewedExample, ...],
    source_category: str,
    heldout_ids: frozenset[str],
) -> tuple[tuple[ReviewedExample, ...], tuple[tuple[str, int], ...]]:
    counts = {reason: 0 for reason in _EXCLUSION_REASONS}
    eligible = []
    for item in examples:
        if item.example_id in heldout_ids:
            counts["comparison_holdout"] += 1
            continue
        reason = _eligibility_reason(item, source_category)
        if reason is not None:
            counts[reason] += 1
            continue
        eligible.append(item)
    return tuple(eligible), tuple((reason, counts[reason]) for reason in _EXCLUSION_REASONS)


def _fit_reason(examples: tuple[ReviewedExample, ...]) -> str | None:
    if len(examples) < PlayStyle.MIN_SAMPLES:
        return "insufficient_samples"
    if len({(type(item.row[3]), item.row[3]) for item in examples}) < 2:
        return "insufficient_action_diversity"
    return None


def _fit_play_style(examples: tuple[ReviewedExample, ...]) -> PlayStyle | None:
    if _fit_reason(examples) is not None:
        return None
    policy = PlayStyle()
    for item in sorted(examples, key=lambda value: value.row[0]):
        policy.record(*item.row)
    return policy if policy.train() else None


def prepare_source_policy(
    play_style: PlayStyle,
    examples: tuple[ReviewedExample, ...] | list[ReviewedExample],
    *,
    source_category: str,
    holdout: ComparisonHoldout | None = None,
) -> SourcePolicyPlan:
    """Build an opt-in policy from aligned, completed, same-source Teach rows."""
    _validate_source_category(source_category)
    examples = _validate_ledger(play_style, examples)
    heldout_ids = _holdout_ids(examples, holdout)
    eligible, exclusions = _eligible_rows(examples, source_category, heldout_ids)
    exclusion_total = sum(count for _reason, count in exclusions)

    reason = _fit_reason(eligible)
    if reason is None and not play_style.ready:
        reason = "play_style_untrained"
    if reason is not None:
        return SourcePolicyPlan(
            False,
            reason,
            source_category,
            len(eligible),
            exclusion_total,
            None,
            tuple(item.example_id for item in eligible),
            exclusions,
        )

    policy = SourceImitationPolicy(
        source_category,
        tuple((float(item.row[1]), float(item.row[2]), item.row[3])
              for item in eligible),
    )
    return SourcePolicyPlan(
        True,
        "ready",
        source_category,
        len(eligible),
        exclusion_total,
        policy,
        tuple(item.example_id for item in eligible),
        exclusions,
    )


def _completed_manual_rows(
    examples: tuple[ReviewedExample, ...], heldout_ids: frozenset[str]
) -> tuple[ReviewedExample, ...]:
    return tuple(
        item for item in examples
        if item.example_id not in heldout_ids
        and item.source_category in SOURCE_CATEGORIES
        and item.round_completed is True
        and _action_is_eligible(item.source_category, item.row[3])
    )


def _direction(action: int | float) -> int:
    return 1 if action > 0 else -1 if action < 0 else 0


def _checked_prediction(value: object) -> int | float | None:
    if value is None:
        return None
    number = _finite_number(value, "prediction")
    if not -1 <= number <= 1:
        raise RuntimeError("A policy returned a value outside -1..1")
    return value


def _prediction_row(
    item: ReviewedExample,
    policy: PlayStyle | SourceImitationPolicy | None,
) -> SourcePolicyPrediction:
    truth = item.row[3]
    if policy is None:
        return SourcePolicyPrediction(
            item.example_id, truth, None, "unavailable", "unavailable", None, None, None
        )
    prediction, reason = policy.predict_supported_with_reason(item.row[1], item.row[2])
    prediction = _checked_prediction(prediction)
    if prediction is None:
        outcome = "unknown"
    else:
        outcome = "correct" if _direction(prediction) == _direction(truth) else "incorrect"
    exact = None if prediction is None else (
        type(prediction) is type(truth) and prediction == truth
    )
    value_error = None
    magnitude_error = None
    if type(truth) is float and type(prediction) is float:
        value_error = abs(prediction - truth)
        magnitude_error = abs(abs(prediction) - abs(truth))
    return SourcePolicyPrediction(
        item.example_id,
        truth,
        prediction,
        reason,
        outcome,
        exact,
        value_error,
        magnitude_error,
    )


def _metrics(
    strategy: str,
    policy: PlayStyle | SourceImitationPolicy | None,
    unavailable_reason: str | None,
    training_count: int,
    holdout: tuple[ReviewedExample, ...],
) -> SourcePolicyMetrics:
    holdout_count = len(holdout)
    float_denominator = sum(type(item.row[3]) is float for item in holdout)
    if policy is None:
        unavailable_rows = tuple(_prediction_row(item, None) for item in holdout)
        return SourcePolicyMetrics(
            strategy=strategy,
            status="unavailable",
            reason=unavailable_reason or "insufficient_training",
            training_count=training_count,
            holdout_count=holdout_count,
            support_count=None,
            correct_count=None,
            incorrect_count=None,
            unknown_count=None,
            direction_denominator=holdout_count,
            direction_accuracy=None,
            supported_direction_accuracy=None,
            exact_action_match_count=None,
            value_error_denominator=float_denominator,
            value_error_count=0,
            value_error_mae_denominator=0,
            value_mae=None,
            magnitude_error_denominator=float_denominator,
            magnitude_error_count=0,
            magnitude_error_mae_denominator=0,
            magnitude_mae=None,
            common_value_error_denominator=0,
            common_value_mae=None,
            common_magnitude_error_denominator=0,
            common_magnitude_mae=None,
            predictions=unavailable_rows,
        )

    predictions = tuple(_prediction_row(item, policy) for item in holdout)
    support_count = sum(row.prediction is not None for row in predictions)
    correct_count = sum(row.outcome == "correct" for row in predictions)
    incorrect_count = sum(row.outcome == "incorrect" for row in predictions)
    unknown_count = sum(row.outcome == "unknown" for row in predictions)
    value_errors = tuple(
        row.absolute_value_error for row in predictions
        if row.absolute_value_error is not None
    )
    magnitude_errors = tuple(
        row.absolute_magnitude_error for row in predictions
        if row.absolute_magnitude_error is not None
    )
    return SourcePolicyMetrics(
        strategy=strategy,
        status="available",
        reason=None,
        training_count=training_count,
        holdout_count=holdout_count,
        support_count=support_count,
        correct_count=correct_count,
        incorrect_count=incorrect_count,
        unknown_count=unknown_count,
        direction_denominator=holdout_count,
        direction_accuracy=(correct_count / holdout_count if holdout_count else None),
        supported_direction_accuracy=(correct_count / support_count if support_count else None),
        exact_action_match_count=sum(row.exact_action_match is True for row in predictions),
        value_error_denominator=float_denominator,
        value_error_count=len(value_errors),
        value_error_mae_denominator=len(value_errors),
        value_mae=(sum(value_errors) / len(value_errors) if value_errors else None),
        magnitude_error_denominator=float_denominator,
        magnitude_error_count=len(magnitude_errors),
        magnitude_error_mae_denominator=len(magnitude_errors),
        magnitude_mae=(sum(magnitude_errors) / len(magnitude_errors)
                       if magnitude_errors else None),
        common_value_error_denominator=0,
        common_value_mae=None,
        common_magnitude_error_denominator=0,
        common_magnitude_mae=None,
        predictions=predictions,
    )


def _with_common_metrics(
    metrics: tuple[SourcePolicyMetrics, ...],
) -> tuple[int, tuple[SourcePolicyMetrics, ...]]:
    if not metrics or any(metric.status != "available" for metric in metrics):
        return 0, tuple(metrics)
    if any(len(metric.predictions) != len(metrics[0].predictions) for metric in metrics):
        raise RuntimeError("Compared policies do not share the same holdout rows")
    common_indices = tuple(
        index for index in range(len(metrics[0].predictions))
        if all(type(metric.predictions[index].expected_action) is float
               and type(metric.predictions[index].prediction) is float
               for metric in metrics)
    )
    updated = []
    for metric in metrics:
        selected = tuple(metric.predictions[index] for index in common_indices)
        value_errors = tuple(
            row.absolute_value_error for row in selected
            if row.absolute_value_error is not None
        )
        magnitude_errors = tuple(
            row.absolute_magnitude_error for row in selected
            if row.absolute_magnitude_error is not None
        )
        updated.append(replace(
            metric,
            common_value_error_denominator=len(value_errors),
            common_value_mae=(sum(value_errors) / len(value_errors) if value_errors else None),
            common_magnitude_error_denominator=len(magnitude_errors),
            common_magnitude_mae=(sum(magnitude_errors) / len(magnitude_errors)
                                  if magnitude_errors else None),
        ))
    return len(common_indices), tuple(updated)


def compare_source_policies(
    play_style: PlayStyle,
    examples: tuple[ReviewedExample, ...] | list[ReviewedExample],
    *,
    source_category: str,
    holdout: ComparisonHoldout,
) -> SourcePolicyComparison:
    """Compare mixed, same-source and candidate policies on a sealed holdout.

    Every row at a selected holdout position is excluded from all three fits.
    The holdout identity is validated, but labels are never passed to fit or
    prediction; only selected labels are used afterward for scoring.
    """
    _validate_source_category(source_category)
    if holdout is None:
        raise ValueError("A comparison holdout is required")
    examples = _validate_ledger(play_style, examples)
    heldout_ids = _holdout_ids(examples, holdout)
    if not holdout.selected_ids:
        return SourcePolicyComparison(
            "unavailable", "holdout_has_no_selected_ids", source_category, 0, 0, ()
        )
    if numeric_comparison_identity(examples) != holdout.identity:
        return SourcePolicyComparison(
            "unavailable", "holdout_identity_mismatch", source_category, 0, 0, ()
        )
    holdout_rows = tuple(
        item for item in examples
        if item.example_id in holdout.selected_ids
        and item.source_category == source_category
        and item.round_completed is True
        and _action_is_eligible(source_category, item.row[3])
        and _inside_canvas(item.row[1], item.row[2])
    )
    if not holdout_rows:
        return SourcePolicyComparison(
            "unavailable", "no_eligible_selected_source_holdout", source_category, 0, 0, ()
        )

    training_rows = _completed_manual_rows(examples, heldout_ids)
    source_training = tuple(
        item for item in training_rows if item.source_category == source_category
    )
    mixed_policy = _fit_play_style(training_rows)
    source_policy = _fit_play_style(source_training)
    candidate_plan = prepare_source_policy(
        play_style,
        examples,
        source_category=source_category,
        holdout=holdout,
    )
    candidate_policy = candidate_plan.policy if candidate_plan.ready else None

    metrics = (
        _metrics(
            "legacy_mixed",
            mixed_policy,
            _fit_reason(training_rows),
            len(training_rows),
            holdout_rows,
        ),
        _metrics(
            "legacy_source",
            source_policy,
            _fit_reason(source_training),
            len(source_training),
            holdout_rows,
        ),
        _metrics(
            "source_adaptive",
            candidate_policy,
            candidate_plan.reason if not candidate_plan.ready else None,
            candidate_plan.eligible_count,
            holdout_rows,
        ),
    )
    common_count, metrics = _with_common_metrics(metrics)
    return SourcePolicyComparison(
        "available",
        None,
        source_category,
        len(holdout_rows),
        common_count,
        metrics,
    )
