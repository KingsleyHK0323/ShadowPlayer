"""Offline comparison of manual and reviewed AI PlayStyle rows. OpenAI-Codex_beta_ml_eval."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
import re

if __package__:
    from .learning_review import SOURCE_CATEGORIES
    from .play_style import PlayStyle
else:
    from learning_review import SOURCE_CATEGORIES
    from play_style import PlayStyle


COMPARISON_SCHEMA = "shadowplayer-learning-comparison/1"
COMPARISON_ALGORITHM = "play-style-predict-supported-v1"
MAX_COMPARISON_ROWS = 2048
_SAMPLE_ID = re.compile(r"sample-(\d{4})", re.ASCII)
_MANUAL_SOURCES = frozenset(
    source for source in SOURCE_CATEGORIES if source.startswith("manual_")
)
_AI_MODES = frozenset({"local", "cloud", "unknown"})
_OUTCOME_RANK = {"incorrect": 0, "unknown": 1, "correct": 2}


@dataclass(frozen=True, slots=True)
class ComparisonRow:
    """One numeric demonstration row with explicit provenance."""

    sample_id: str
    row: tuple[int | float, int | float, int | float, int | float]
    source_category: str
    ai_mode: str | None = None


@dataclass(frozen=True, slots=True)
class ComparisonDataset:
    """Immutable row partitions for one isolated comparison."""

    training_rows: tuple[ComparisonRow, ...]
    reviewed_ai_rows: tuple[ComparisonRow, ...]
    human_holdout_rows: tuple[ComparisonRow, ...]


@dataclass(frozen=True, slots=True)
class RowPrediction:
    """One holdout prediction and direction/magnitude diagnostics."""

    sample_id: str
    prediction: int | float | None
    expected_direction: int
    predicted_direction: int | None
    outcome: str
    exact_action_match: bool | None
    absolute_magnitude_error: float | None


@dataclass(frozen=True, slots=True)
class GroupResult:
    """One baseline or single-source AI comparison over a shared holdout.

    Correct, incorrect, and unknown partition the full holdout. Coverage is
    support divided by holdout size; direction accuracy uses supported rows.
    Paired row outcomes rank correct above unknown above incorrect because an
    explicit abstention is safer than a wrong suggestion; this is not a win
    rate. Magnitude errors use only float labels and float predictions.
    """

    mode: str
    status: str
    base_training_count: int
    ai_training_count: int
    holdout_count: int
    support_count: int | None
    correct_count: int | None
    incorrect_count: int | None
    unknown_count: int | None
    coverage: float | None
    direction_accuracy: float | None
    exact_action_match_count: int | None
    magnitude_error_count: int | None
    magnitude_mae: float | None
    predictions: tuple[RowPrediction, ...]
    changed_count: int | None
    direction_changed_count: int | None
    improved_count: int | None
    tied_count: int | None
    regressed_count: int | None


@dataclass(frozen=True, slots=True)
class ComparisonReport:
    """Comparison status and results in baseline/local/cloud/unknown order."""

    status: str
    unavailable_reason: str | None
    holdout_count: int
    groups: tuple[GroupResult, ...]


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


def _normalized_row(row: object) -> tuple[float, float, float, int | float]:
    if type(row) is not tuple or len(row) != 4:
        raise ValueError("Each comparison row must be a four-value tuple")
    timestamp = _finite_number(row[0], "timestamp")
    dx = _finite_number(row[1], "dx")
    dy = _finite_number(row[2], "dy")
    action_number = _finite_number(row[3], "action")
    if timestamp < 0:
        raise ValueError("timestamp must be a nonnegative relative time")
    if dy < 0:
        raise ValueError("dy must be nonnegative")
    if not -1 <= action_number <= 1:
        raise ValueError("action must be between -1 and 1")
    return timestamp, dx, dy, row[3]


def _validate_sample_id(value: object) -> None:
    if type(value) is not str:
        raise ValueError("sample_id must be a string")
    match = _SAMPLE_ID.fullmatch(value)
    if match is None:
        raise ValueError("sample_id must use sample-0001 through sample-2048")
    sample_number = int(match.group(1))
    if not 1 <= sample_number <= MAX_COMPARISON_ROWS:
        raise ValueError("sample_id number must be between 1 and 2048")


def _validate_source(row: ComparisonRow, partition: str) -> None:
    if type(row.source_category) is not str or row.source_category not in SOURCE_CATEGORIES:
        raise ValueError("Invalid demonstration source category")
    if partition in ("training", "human_holdout"):
        if row.source_category not in _MANUAL_SOURCES:
            raise ValueError(
                f"{partition} rows require an explicit manual source category"
            )
        if row.ai_mode is not None:
            raise ValueError(f"{partition} rows must not declare ai_mode")
        return
    if row.source_category != "reviewed_ai_annotation":
        raise ValueError("AI rows require reviewed_ai_annotation provenance")
    if type(row.ai_mode) is not str or row.ai_mode not in _AI_MODES:
        raise ValueError("AI rows require ai_mode local, cloud, or unknown")


def _validated_partitions(
    dataset: ComparisonDataset,
) -> tuple[
    tuple[tuple[ComparisonRow, tuple[float, float, float, int | float]], ...],
    tuple[tuple[ComparisonRow, tuple[float, float, float, int | float]], ...],
    tuple[tuple[ComparisonRow, tuple[float, float, float, int | float]], ...],
]:
    if type(dataset) is not ComparisonDataset:
        raise ValueError("dataset must be a ComparisonDataset")
    partitions = (
        ("training", dataset.training_rows),
        ("reviewed_ai", dataset.reviewed_ai_rows),
        ("human_holdout", dataset.human_holdout_rows),
    )
    for name, rows in partitions:
        if type(rows) is not tuple:
            raise ValueError(f"{name}_rows must be a tuple")
    total = sum(len(rows) for _, rows in partitions)
    if total > MAX_COMPARISON_ROWS:
        raise ValueError("A comparison dataset may contain at most 2048 rows")

    seen_ids: set[str] = set()
    normalized = []
    training_positions: set[tuple[float, float]] = set()
    holdout_positions: set[tuple[float, float]] = set()
    for partition_name, rows in partitions:
        checked = []
        for item in rows:
            if type(item) is not ComparisonRow:
                raise ValueError("All dataset rows must be ComparisonRow instances")
            _validate_sample_id(item.sample_id)
            if item.sample_id in seen_ids:
                raise ValueError("sample_id values must be unique across all partitions")
            seen_ids.add(item.sample_id)
            _validate_source(item, partition_name)
            normalized_row = _normalized_row(item.row)
            position = (normalized_row[1], normalized_row[2])
            if partition_name in ("training", "reviewed_ai"):
                training_positions.add(position)
            else:
                holdout_positions.add(position)
            checked.append((item, normalized_row))
        normalized.append(tuple(checked))
    if training_positions.intersection(holdout_positions):
        raise ValueError("Training and human holdout positions must not overlap")
    return normalized[0], normalized[1], normalized[2]


def validate_comparison_dataset(dataset: ComparisonDataset) -> None:
    """Validate provenance, numeric rows, IDs, split boundaries, and row limits.

    Manual partitions accept only current manual source categories and no AI
    mode. Reviewed AI rows require an explicit local, cloud, or unknown mode.
    Unknown or mixed provenance is never promoted to manual ground truth.
    """

    _validated_partitions(dataset)


def _fit_policy(
    manual_rows: tuple[tuple[float, float, float, int | float], ...],
    ai_rows: tuple[tuple[float, float, float, int | float], ...] = (),
) -> PlayStyle | None:
    tagged = [
        (row[0], 0, index, row)
        for index, row in enumerate(manual_rows)
    ]
    tagged.extend(
        (row[0], 1, index, row)
        for index, row in enumerate(ai_rows)
    )
    tagged.sort(key=lambda item: (item[0], item[1], item[2]))
    policy = PlayStyle()
    for _, _, _, row in tagged:
        policy.record(row[0], row[1], row[2], row[3])
    return policy if policy.train() else None


def _direction(action: int | float) -> int:
    return 1 if action > 0 else -1 if action < 0 else 0


def _checked_prediction(value: object) -> int | float | None:
    if value is None:
        return None
    number = _finite_number(value, "prediction")
    if not -1 <= number <= 1:
        raise RuntimeError("PlayStyle returned a prediction outside -1..1")
    return value


def _empty_group(
    mode: str, manual_count: int, holdout_count: int
) -> GroupResult:
    return GroupResult(
        mode=mode,
        status="no_ai_samples",
        base_training_count=manual_count,
        ai_training_count=0,
        holdout_count=holdout_count,
        support_count=None,
        correct_count=None,
        incorrect_count=None,
        unknown_count=None,
        coverage=None,
        direction_accuracy=None,
        exact_action_match_count=None,
        magnitude_error_count=None,
        magnitude_mae=None,
        predictions=(),
        changed_count=None,
        direction_changed_count=None,
        improved_count=None,
        tied_count=None,
        regressed_count=None,
    )


def _group_result(
    *,
    mode: str,
    manual_count: int,
    ai_count: int,
    labels: tuple[tuple[str, int | float], ...],
    raw_predictions: tuple[int | float | None, ...],
    baseline_rows: tuple[RowPrediction, ...] | None,
) -> GroupResult:
    row_results = []
    for (sample_id, expected_action), prediction in zip(labels, raw_predictions):
        expected_direction = _direction(expected_action)
        if prediction is None:
            predicted_direction = None
            outcome = "unknown"
            exact_match = None
            magnitude_error = None
        else:
            predicted_direction = _direction(prediction)
            outcome = (
                "correct" if predicted_direction == expected_direction else "incorrect"
            )
            exact_match = prediction == expected_action
            magnitude_error = (
                abs(abs(prediction) - abs(expected_action))
                if type(prediction) is float and type(expected_action) is float
                else None
            )
        row_results.append(RowPrediction(
            sample_id,
            prediction,
            expected_direction,
            predicted_direction,
            outcome,
            exact_match,
            magnitude_error,
        ))

    predictions = tuple(row_results)
    holdout_count = len(labels)
    correct_count = sum(item.outcome == "correct" for item in predictions)
    incorrect_count = sum(item.outcome == "incorrect" for item in predictions)
    unknown_count = sum(item.outcome == "unknown" for item in predictions)
    support_count = correct_count + incorrect_count
    magnitude_errors = tuple(
        item.absolute_magnitude_error
        for item in predictions
        if item.absolute_magnitude_error is not None
    )

    if baseline_rows is None:
        changed_count = direction_changed_count = None
        improved_count = tied_count = regressed_count = None
    else:
        baseline_by_id = {item.sample_id: item for item in baseline_rows}
        candidate_by_id = {item.sample_id: item for item in predictions}
        changed_count = sum(
            baseline_by_id[sample_id].prediction != candidate_by_id[sample_id].prediction
            for sample_id, _ in labels
        )
        direction_changed_count = sum(
            baseline_by_id[sample_id].predicted_direction
            != candidate_by_id[sample_id].predicted_direction
            for sample_id, _ in labels
        )
        improved_count = tied_count = regressed_count = 0
        for sample_id, _ in labels:
            baseline_outcome = baseline_by_id[sample_id].outcome
            candidate_outcome = candidate_by_id[sample_id].outcome
            delta = _OUTCOME_RANK[candidate_outcome] - _OUTCOME_RANK[baseline_outcome]
            if delta > 0:
                improved_count += 1
            elif delta < 0:
                regressed_count += 1
            else:
                tied_count += 1

    return GroupResult(
        mode=mode,
        status="available",
        base_training_count=manual_count,
        ai_training_count=ai_count,
        holdout_count=holdout_count,
        support_count=support_count,
        correct_count=correct_count,
        incorrect_count=incorrect_count,
        unknown_count=unknown_count,
        coverage=support_count / holdout_count,
        direction_accuracy=(
            correct_count / support_count if support_count else None
        ),
        exact_action_match_count=sum(item.exact_action_match is True for item in predictions),
        magnitude_error_count=len(magnitude_errors),
        magnitude_mae=(
            sum(magnitude_errors) / len(magnitude_errors) if magnitude_errors else None
        ),
        predictions=predictions,
        changed_count=changed_count,
        direction_changed_count=direction_changed_count,
        improved_count=improved_count,
        tied_count=tied_count,
        regressed_count=regressed_count,
    )


def compare_learning_data(dataset: ComparisonDataset) -> ComparisonReport:
    """Compare manual-only and single-mode reviewed-AI PlayStyle copies.

    Every fitted mode uses a new PlayStyle instance. A source with no reviewed
    AI rows is marked no_ai_samples and has no predictions or performance
    metrics; it is not substituted with the manual baseline.
    """

    training, reviewed_ai, holdout = _validated_partitions(dataset)
    holdout_count = len(holdout)
    manual_rows = tuple(item[1] for item in training)
    if not holdout:
        return ComparisonReport(
            "insufficient_data", "No human holdout rows are available.", 0, ()
        )
    if len(manual_rows) < PlayStyle.MIN_SAMPLES:
        return ComparisonReport(
            "insufficient_data",
            f"Manual baseline needs at least {PlayStyle.MIN_SAMPLES} rows; "
            f"found {len(manual_rows)}.",
            holdout_count,
            (),
        )
    if len({row[3] for row in manual_rows}) < 2:
        return ComparisonReport(
            "insufficient_data",
            "Manual baseline needs at least two distinct action values.",
            holdout_count,
            (),
        )

    ai_by_mode = {
        mode: tuple(
            item[1] for item in reviewed_ai if item[0].ai_mode == mode
        )
        for mode in ("local", "cloud", "unknown")
    }
    baseline_policy = _fit_policy(manual_rows)
    if baseline_policy is None:
        return ComparisonReport(
            "insufficient_data",
            "Manual baseline did not meet PlayStyle training requirements.",
            holdout_count,
            (),
        )

    # Keep labels out of fit and prediction; only IDs and observed positions are queried.
    queries = tuple(
        (item.sample_id, normalized[1], normalized[2])
        for item, normalized in holdout
    )
    raw_by_mode: dict[str, tuple[int | float | None, ...]] = {
        "baseline": tuple(
            _checked_prediction(baseline_policy.predict_supported(dx, dy))
            for _, dx, dy in queries
        )
    }
    for mode in ("local", "cloud", "unknown"):
        ai_rows = ai_by_mode[mode]
        if not ai_rows:
            continue
        policy = _fit_policy(manual_rows, ai_rows)
        if policy is None:
            raise RuntimeError("An AI-augmented copy unexpectedly failed to train")
        raw_by_mode[mode] = tuple(
            _checked_prediction(policy.predict_supported(dx, dy))
            for _, dx, dy in queries
        )

    # Holdout actions are read only after every model prediction is complete.
    labels = tuple(
        (item.sample_id, normalized[3])
        for item, normalized in holdout
    )
    baseline_result = _group_result(
        mode="baseline",
        manual_count=len(manual_rows),
        ai_count=0,
        labels=labels,
        raw_predictions=raw_by_mode["baseline"],
        baseline_rows=None,
    )
    groups = [baseline_result]
    for mode in ("local", "cloud", "unknown"):
        ai_rows = ai_by_mode[mode]
        if not ai_rows:
            groups.append(_empty_group(mode, len(manual_rows), holdout_count))
            continue
        result = _group_result(
            mode=mode,
            manual_count=len(manual_rows),
            ai_count=len(ai_rows),
            labels=labels,
            raw_predictions=raw_by_mode[mode],
            baseline_rows=baseline_result.predictions,
        )
        groups.append(result)
    return ComparisonReport("available", None, holdout_count, tuple(groups))


__all__ = [
    "COMPARISON_ALGORITHM",
    "COMPARISON_SCHEMA",
    "ComparisonDataset",
    "ComparisonReport",
    "ComparisonRow",
    "GroupResult",
    "RowPrediction",
    "compare_learning_data",
    "validate_comparison_dataset",
]
