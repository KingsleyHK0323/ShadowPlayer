"""Session-bound source imitation preview and controller state. OpenAI-Codex."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field

from shadowplayer_worker.app.learning_comparison_ui import build_comparison_dataset
from shadowplayer_worker.learning.learning_comparison import (
    ComparisonDataset,
    ComparisonRow,
    validate_comparison_dataset,
)
from shadowplayer_worker.learning.learning_review import ReviewedExample
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.learning.source_imitation import (
    SOURCE_CATEGORIES,
    SourcePolicyComparison,
    SourcePolicyPlan,
    compare_source_policies,
    prepare_source_policy,
)
from shadowplayer_worker.perception.numeric_selection import (
    ComparisonHoldout,
    comparison_holdout_for_selection,
    comparison_id_map,
    make_comparison_holdout,
    make_comparison_holdout_from_dataset,
)


SOURCE_LABELS = {
    "manual_keyboard": "Keyboard input",
    "manual_pointer": "Pointer input",
    "manual_game_controller": "Game controller input",
}
_STRATEGIES = frozenset({"PlayStyle", "Temporal"})
_MAX_ROWS = PlayStyle.CAPACITY


@dataclass(frozen=True, slots=True)
class SourcePolicyBinding:
    """A successful current comparison tied to its exact reviewed rows."""

    examples: tuple[ReviewedExample, ...] = field(repr=False)
    selected_ids: tuple[str, ...] = field(repr=False)
    dataset: ComparisonDataset = field(repr=False)
    export_holdout: ComparisonHoldout = field(repr=False)
    source_holdout: ComparisonHoldout = field(repr=False)
    play_style: PlayStyle = field(repr=False)
    validation_play_style: PlayStyle = field(repr=False)
    base_strategy: str
    examples_digest: str = field(repr=False)
    model_digest: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class SourcePolicyPreview:
    """A read-only comparison result for one source family."""

    binding: SourcePolicyBinding = field(repr=False)
    source_category: str
    plan: SourcePolicyPlan
    comparison: SourcePolicyComparison


def _position(row):
    return tuple(0.0 if float(value) == 0.0 else float(value) for value in row[1:3])


def make_source_policy_binding(
    examples,
    selected_ids,
    dataset,
    export_holdout,
    play_style,
    *,
    base_strategy,
    examples_digest,
    model_digest,
):
    """Bind only a successful current comparison to its selected human rows."""
    if type(examples) not in (tuple, list) or not 1 <= len(examples) <= _MAX_ROWS:
        raise ValueError("The current reviewed rows cannot be verified for source comparison.")
    examples = tuple(examples)
    if type(selected_ids) not in (tuple, list) or not selected_ids:
        raise ValueError("Select current completed human holdout rows and run a new comparison.")
    selected_ids = tuple(selected_ids)
    if (any(type(value) is not str or not value for value in selected_ids)
            or len(set(selected_ids)) != len(selected_ids)):
        raise ValueError("The current holdout selection is invalid. Select the rows again.")
    if (type(dataset) is not ComparisonDataset
            or type(export_holdout) is not ComparisonHoldout
            or type(play_style) is not PlayStyle
            or type(base_strategy) is not str or base_strategy not in _STRATEGIES
            or type(examples_digest) is not str or len(examples_digest) != 64
            or type(model_digest) is not str or len(model_digest) != 64):
        raise ValueError("The completed comparison context cannot be verified.")
    if play_style.ready is not True:
        raise ValueError("The current PlayStyle model is not ready for source comparison.")
    validate_comparison_dataset(dataset)

    expected_dataset, _summary = build_comparison_dataset(examples, selected_ids)
    if expected_dataset != dataset:
        raise ValueError("The comparison rows no longer match the current reviewed examples.")
    mapped_ids = dict(comparison_id_map(examples))
    by_id = {item.example_id: item for item in examples}
    expected_holdout = tuple(
        ComparisonRow(
            mapped_ids[item.example_id], tuple(item.row), item.source_category, None,
        )
        for item in examples
        if item.example_id in set(selected_ids)
        and item.source_category in SOURCE_CATEGORIES
        and item.round_completed is True
    )
    if len(expected_holdout) != len(selected_ids) or dataset.human_holdout_rows != expected_holdout:
        raise ValueError("The successful comparison does not contain the exact selected holdout rows.")
    if any(value not in by_id for value in selected_ids):
        raise ValueError("The selected holdout rows are no longer present.")

    protected_ids = set(comparison_holdout_for_selection(examples, export_holdout))
    expected_export_holdout = make_comparison_holdout_from_dataset(dataset)
    expected_protected_ids = set(
        comparison_holdout_for_selection(examples, expected_export_holdout)
    )
    if (not set(selected_ids) <= protected_ids
            or protected_ids != expected_protected_ids):
        raise ValueError("The current export exclusion does not match this comparison holdout.")
    protected_positions = {_position(by_id[value].row) for value in protected_ids}
    compared_positions = {_position(item.row) for item in dataset.human_holdout_rows}
    if protected_positions != compared_positions:
        raise ValueError("The current export exclusion positions do not match the comparison.")

    source_holdout = make_comparison_holdout(examples, selected_ids)
    if source_holdout.selected_ids != selected_ids:
        raise ValueError("The source comparison could not retain the selected holdout identifiers.")
    try:
        validation_play_style = deepcopy(play_style)
    except Exception as exc:
        raise ValueError("The completed PlayStyle model could not be copied for validation.") from exc
    if (type(validation_play_style) is not PlayStyle
            or validation_play_style is play_style
            or validation_play_style.ready is not True
            or validation_play_style.sample_count != play_style.sample_count
            or validation_play_style.recorded_samples() != play_style.recorded_samples()
            or validation_play_style.trained_samples() != play_style.trained_samples()):
        raise ValueError("The copied PlayStyle model does not match the completed current model.")
    return SourcePolicyBinding(
        examples=examples,
        selected_ids=selected_ids,
        dataset=dataset,
        export_holdout=export_holdout,
        source_holdout=source_holdout,
        play_style=play_style,
        validation_play_style=validation_play_style,
        base_strategy=base_strategy,
        examples_digest=examples_digest,
        model_digest=model_digest,
    )


def prepare_source_policy_preview(binding, source_category):
    """Build three fresh comparison policies without changing the active model."""
    if type(binding) is not SourcePolicyBinding:
        raise ValueError("A current successful comparison is required first.")
    if type(source_category) is not str or source_category not in SOURCE_CATEGORIES:
        raise ValueError("Choose one recorded manual input family.")
    snapshot_policy = binding.validation_play_style
    if (type(snapshot_policy) is not PlayStyle
            or snapshot_policy is binding.play_style
            or snapshot_policy.ready is not True):
        raise ValueError("The verified PlayStyle snapshot is not ready for comparison.")
    plan = prepare_source_policy(
        snapshot_policy,
        binding.examples,
        source_category=source_category,
        holdout=binding.source_holdout,
    )
    comparison = compare_source_policies(
        snapshot_policy,
        binding.examples,
        source_category=source_category,
        holdout=binding.source_holdout,
    )
    return SourcePolicyPreview(binding, source_category, plan, comparison)


def _reason_label(reason):
    return {
        "insufficient_samples": "There are too few completed rows from this input family.",
        "insufficient_action_diversity": "This input family needs at least two different recorded actions.",
        "play_style_untrained": "The current PlayStyle model is not ready for a source comparison.",
        "holdout_has_no_selected_ids": "Select current human holdout rows and run a new comparison.",
        "holdout_identity_mismatch": "The current reviewed rows changed. Run a new comparison.",
        "no_eligible_selected_source_holdout": "The selected holdout has no completed row from this input family.",
        "insufficient_training": "There are too few eligible completed rows to train this comparison.",
    }.get(reason, "The source comparison is unavailable for the current data.")


def format_source_policy_preview(preview):
    """Format counts and denominators without exposing rows or private labels."""
    if type(preview) is not SourcePolicyPreview:
        raise ValueError("The source comparison preview is invalid.")
    plan = preview.plan
    comparison = preview.comparison
    source_name = SOURCE_LABELS[preview.source_category]
    lines = [
        f"Recorded input family: {source_name}.",
        (f"Eligible completed training rows: {plan.eligible_count}. "
         f"Rows excluded by source, completion, action type, bounds, or holdout: {plan.excluded_count}."),
        ("Keyboard rows use integer actions from -1 to 1. Pointer and controller rows use their "
         "recorded float actions, including an observed 0.0. These are in-app control values, "
         "not raw hardware movement or device identity."),
        "The current human holdout rows are excluded from all three temporary comparison models.",
    ]
    if not plan.ready:
        lines.append("Source policy cannot be used. " + _reason_label(plan.reason))
    if comparison.status != "available":
        lines.append("Three-way comparison unavailable. " + _reason_label(comparison.reason))
        lines.append("The active PlayStyle, Temporal policy, and saved learning data remain unchanged.")
        return "\n".join(lines)

    lines.append(f"Selected-family holdout rows: {comparison.holdout_count}.")
    lines.append(
        f"Float rows with all three predictions: {comparison.common_float_prediction_count}. "
        "Both continuous error measures use this shared subset."
    )
    labels = {
        "legacy_mixed": "Existing mixed-source PlayStyle",
        "legacy_source": "Existing PlayStyle trained from this input family",
        "source_adaptive": "New opt-in source-specific policy",
    }
    for metric in comparison.strategies:
        lines.append("")
        lines.append(f"{labels.get(metric.strategy, 'Unrecognized policy')}: {metric.status}.")
        if metric.status != "available":
            lines.append(_reason_label(metric.reason))
            continue
        correct = metric.correct_count or 0
        incorrect = metric.incorrect_count or 0
        unknown = metric.unknown_count or 0
        lines.append(
            f"Direction correct {correct}, incorrect {incorrect}, unknown {unknown} "
            f"out of {metric.direction_denominator} selected holdout rows."
        )
        if metric.support_count:
            lines.append(
                f"Direction accuracy among answered rows is {metric.correct_count}/{metric.support_count}."
            )
        else:
            lines.append("Direction accuracy among answered rows is not available because there were no answers.")
        if metric.common_value_mae is not None:
            lines.append(
                f"Signed action error abs(prediction - action) is {metric.common_value_mae:.4f} "
                f"across {metric.common_value_error_denominator}/{comparison.common_float_prediction_count} shared float rows."
            )
            lines.append(
                f"Magnitude error abs(abs(prediction) - abs(action)) is {metric.common_magnitude_mae:.4f} "
                f"across {metric.common_magnitude_error_denominator}/{comparison.common_float_prediction_count} shared float rows."
            )
        elif comparison.common_float_prediction_count:
            lines.append("Continuous action errors are unavailable for this policy.")
        else:
            lines.append("Continuous action errors are not applicable because there were no shared float predictions.")
    lines.extend((
        "This is a retrospective comparison of the same selected holdout, not an independent pre-hidden test set.",
        "The preview does not change the active strategy, train the active model, save a package, or send input.",
        "Only an explicit Use source policy for Imitate action can select the temporary policy. Unsupported observations stop Imitate.",
    ))
    return "\n".join(lines)


class SourceImitationSession:
    """Keep comparison callbacks and temporary policy activation session-bound."""

    def __init__(self):
        self.generation = 0
        self.binding = None
        self.preview = None
        self.active_policy = None
        self.previous_policy = None

    def bind_current_comparison(self, binding):
        if type(binding) is not SourcePolicyBinding:
            raise ValueError("A current successful comparison is required.")
        self.generation += 1
        self.binding = binding
        self.preview = None
        self.active_policy = None
        self.previous_policy = None
        return self.generation

    def preview_request(self, source_category):
        if self.binding is None:
            raise ValueError("Run a current comparison with selected human holdout rows first.")
        if type(source_category) is not str or source_category not in SOURCE_CATEGORIES:
            raise ValueError("Choose one recorded manual input family.")
        return self.generation, self.binding, source_category

    def publish_preview(self, generation, binding, source_category, preview, *, is_current):
        if (type(generation) is not int or generation != self.generation
                or binding is not self.binding or not callable(is_current)
                or is_current() is not True
                or type(preview) is not SourcePolicyPreview
                or preview.binding is not binding
                or preview.source_category != source_category):
            return False
        self.preview = preview
        return True

    def activate(self, controller, *, base_policy, is_current, stop, replace):
        """Install a ready preview only after an explicit caller action."""
        preview = self.preview
        if (self.active_policy is not None or type(preview) is not SourcePolicyPreview
                or preview.binding is not self.binding or not preview.plan.ready
                or preview.plan.policy is None or preview.comparison.status != "available"
                or not callable(is_current) or is_current() is not True
                or getattr(controller, "policy", None) is not base_policy):
            return False
        candidate = preview.plan.policy
        if stop() is False or is_current() is not True:
            return False
        if replace(controller, candidate, is_current) is not True:
            return False
        if is_current() is not True or getattr(controller, "policy", None) is not candidate:
            return False
        self.previous_policy = base_policy
        self.active_policy = candidate
        return True

    def release_active(self):
        """Forget the temporary policy before stop callbacks can re-enter."""
        active, previous = self.active_policy, self.previous_policy
        self.active_policy = None
        self.previous_policy = None
        self.preview = None
        self.generation += 1
        return active, previous

    def invalidate(self, *, clear_binding=True):
        """Invalidate pending work and optionally the current comparison binding."""
        active, previous = self.active_policy, self.previous_policy
        self.generation += 1
        self.preview = None
        self.active_policy = None
        self.previous_policy = None
        if clear_binding:
            self.binding = None
        return active, previous


def source_policy_status_text(reason=""):
    """Return safe user-facing guidance when a current comparison is unavailable."""
    prefix = reason.strip() if type(reason) is str else ""
    guidance = (
        "Run Compare selected human holdout from current completed manual examples in Learning data. "
        "Saved or imported comparison sets cannot authorize this source preview."
    )
    return f"{prefix} {guidance}".strip()


__all__ = (
    "SOURCE_LABELS",
    "SourceImitationSession",
    "SourcePolicyBinding",
    "SourcePolicyPreview",
    "format_source_policy_preview",
    "make_source_policy_binding",
    "prepare_source_policy_preview",
    "source_policy_status_text",
)
