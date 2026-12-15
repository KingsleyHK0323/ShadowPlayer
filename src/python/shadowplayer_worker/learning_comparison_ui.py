"""User-facing preparation and formatting for offline learning comparisons. OpenAI-Codex."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

if __package__:
    from .learning_comparison import (
        ComparisonDataset, ComparisonRow, validate_comparison_dataset,
    )
    from .numeric_selection import comparison_id_map
else:
    from learning_comparison import (
        ComparisonDataset, ComparisonRow, validate_comparison_dataset,
    )
    from numeric_selection import comparison_id_map


HUMAN_SOURCE_CATEGORIES = frozenset({
    "manual_keyboard", "manual_pointer", "manual_game_controller",
})
AI_MODES = frozenset({"local", "cloud", "unknown"})
GROUP_LABELS = {
    "baseline": "Baseline without accepted AI rows",
    "local": "With accepted local AI rows",
    "cloud": "With accepted cloud AI rows",
    "unknown": "With AI rows whose mode is unknown",
}
MAX_DETAIL_ROWS = 200


@dataclass(frozen=True, slots=True)
class ComparisonDatasetSummary:
    """Counts shown before a comparison or optional data-only export."""

    training_count: int
    holdout_count: int
    local_ai_count: int
    cloud_ai_count: int
    unknown_ai_count: int
    excluded_counts: tuple[tuple[str, int], ...] = ()
    incomplete_count: int = 0
    unknown_completion_count: int = 0
    invalid_completion_count: int = 0
    display_ids: tuple[tuple[str, str], ...] = ()


def comparison_holdout_error(examples, selected_ids) -> str | None:
    """Return a clear reason when the current selection is not human ground truth."""
    examples = tuple(examples)
    selected_ids = tuple(selected_ids)
    if not selected_ids:
        return "Select one or more manually labeled examples as the human holdout."
    if any(type(value) is not str or not value for value in selected_ids):
        return "The selected example identifiers are invalid. Refresh the list and select rows again."
    if len(set(selected_ids)) != len(selected_ids):
        return "The selected example list contains duplicate identifiers."
    by_id = {}
    for item in examples:
        example_id = getattr(item, "example_id", None)
        if type(example_id) is not str or not example_id or example_id in by_id:
            return "The local review list has invalid or duplicate identifiers. Refresh it before comparing."
        by_id[example_id] = item
    missing = tuple(value for value in selected_ids if value not in by_id)
    if missing:
        return "The selected examples changed. Refresh the list and select rows again."
    selected = tuple(by_id[value] for value in selected_ids)
    if any(getattr(item, "source_category", None) not in HUMAN_SOURCE_CATEGORIES
           for item in selected):
        return "Only explicitly human-labeled keyboard, pointer, or controller rows can be holdout answers."
    if any(getattr(item, "round_completed", None) is False for item in selected):
        return "Interrupted Teach rows cannot be used as completed human holdout answers."
    if any(getattr(item, "round_completed", None) is None for item in selected):
        return ("These rows have no recorded completion status. Record a complete Teach round "
                "or load an existing comparison set to inspect its declared partitions.")
    if any(getattr(item, "round_completed", None) is not True for item in selected):
        return "The selected rows have invalid completion status. Refresh the review list."
    return None


def summarize_comparison_dataset(dataset, *, excluded_counts=(), incomplete_count=0,
                                 unknown_completion_count=0, invalid_completion_count=0,
                                 display_ids=()):
    """Summarize only the rows actually represented by the comparison dataset."""
    ai_rows = tuple(dataset.reviewed_ai_rows)
    return ComparisonDatasetSummary(
        training_count=len(dataset.training_rows),
        holdout_count=len(dataset.human_holdout_rows),
        local_ai_count=sum(row.ai_mode == "local" for row in ai_rows),
        cloud_ai_count=sum(row.ai_mode == "cloud" for row in ai_rows),
        unknown_ai_count=sum(row.ai_mode == "unknown" for row in ai_rows),
        excluded_counts=tuple(sorted(
            ((str(category), int(count)) for category, count in excluded_counts if count),
        )),
        incomplete_count=int(incomplete_count),
        unknown_completion_count=int(unknown_completion_count),
        invalid_completion_count=int(invalid_completion_count),
        display_ids=tuple(display_ids),
    )


def build_comparison_dataset(examples, selected_ids):
    """Separate selected human holdout rows from eligible human and AI training rows."""
    examples = tuple(examples)
    selected_ids = tuple(selected_ids)
    error = comparison_holdout_error(examples, selected_ids)
    if error:
        raise ValueError(error)
    selected = frozenset(selected_ids)
    id_map = dict(comparison_id_map(examples))
    training_rows = []
    reviewed_ai_rows = []
    human_holdout_rows = []
    excluded_counts = {}
    incomplete_count = 0
    unknown_completion_count = 0
    invalid_completion_count = 0
    for item in examples:
        source = item.source_category
        if source == "reviewed_ai_annotation":
            mode = item.ai_mode
            if mode is None:
                mode = "unknown"
            if type(mode) is not str or mode not in AI_MODES:
                raise ValueError("An AI example has an invalid or unrecognized mode; it cannot be attributed safely.")
            reviewed_ai_rows.append(ComparisonRow(
                sample_id=id_map[item.example_id],
                row=tuple(item.row),
                source_category=source,
                ai_mode=mode,
            ))
            continue
        if source in HUMAN_SOURCE_CATEGORIES:
            if item.round_completed is not True:
                if item.round_completed is False:
                    incomplete_count += 1
                elif item.round_completed is None:
                    unknown_completion_count += 1
                else:
                    invalid_completion_count += 1
                continue
            row = ComparisonRow(
                sample_id=id_map[item.example_id],
                row=tuple(item.row),
                source_category=source,
                ai_mode=None,
            )
            if item.example_id in selected:
                human_holdout_rows.append(row)
            else:
                training_rows.append(row)
            continue
        excluded_counts[source] = excluded_counts.get(source, 0) + 1

    dataset = ComparisonDataset(
        training_rows=tuple(training_rows),
        reviewed_ai_rows=tuple(reviewed_ai_rows),
        human_holdout_rows=tuple(human_holdout_rows),
    )
    validate_comparison_dataset(dataset)
    summary = summarize_comparison_dataset(
        dataset, excluded_counts=excluded_counts.items(),
        incomplete_count=incomplete_count,
        unknown_completion_count=unknown_completion_count,
        invalid_completion_count=invalid_completion_count,
        display_ids=tuple((wire, local) for local, wire in id_map.items() if local != wire),
    )
    return dataset, summary


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Comparison report contains an invalid count")
    return value


def _percent(value):
    if type(value) not in (int, float) or not isfinite(value) or not 0 <= value <= 1:
        return "not available"
    return f"{value * 100:.1f}%"


def _direction_label(value):
    return {1: "right", 0: "neutral", -1: "left"}.get(value, "unknown")


def _prediction_label(value):
    if value is None:
        return "unknown/refused (no action)"
    direction = _direction_label(1 if value > 0 else -1 if value < 0 else 0)
    return f"{direction} ({value:+.4g})"


def format_comparison_report(report, summary, *, dataset_label):
    """Format report metrics with explicit denominators and conservative limits."""
    lines = [
        "Offline learning comparison",
        f"Dataset: {dataset_label}",
        "This is a retrospective re-split and independent retraining comparison, not a pre-hidden test set.",
        ("The selected human rows are excluded from every training group. Each candidate is trained on a fresh copy. "
         "The active model and strategy are not replaced. Any required teaching stop or preview pause remains in effect."),
        f"Training rows: {summary.training_count} · Human holdout rows: {summary.holdout_count}",
        (f"Accepted AI rows: local {summary.local_ai_count} · cloud {summary.cloud_ai_count} · "
         f"mode unknown {summary.unknown_ai_count}"),
    ]
    if summary.incomplete_count:
        lines.append(f"Interrupted Teach rows excluded: {summary.incomplete_count}")
    if getattr(summary, "unknown_completion_count", 0):
        lines.append(f"The comparison excluded {summary.unknown_completion_count} Teach rows with no recorded completion.")
    if getattr(summary, "invalid_completion_count", 0):
        lines.append(f"The comparison excluded {summary.invalid_completion_count} Teach rows with invalid completion status.")
    if summary.excluded_counts:
        excluded = ", ".join(f"{category} {count}" for category, count in summary.excluded_counts)
        lines.append("Rows excluded because their source is unknown, mixed, or not an eligible manual/AI row: " + excluded)
    if dataset_label.startswith("saved comparison"):
        lines.append("This file contains declared partitions without per-row completion status. "
                     "Original completion and independence cannot be verified.")
    lines.extend((
        "Correct, incorrect, and unknown counts use the same human-holdout denominator.",
        "Coverage is answered rows divided by holdout rows. Direction accuracy uses answered rows only.",
        "The comparison ranking is correct > unknown/refusal > incorrect; paired changes are not a success-rate claim.",
        "Only accepted AI action rows are compared. Provider names, model names, review reasons, keys, URLs, and screenshots are not included.",
    ))
    status = getattr(report, "status", None)
    if status == "insufficient_data":
        reason = getattr(report, "unavailable_reason", None)
        if type(reason) is str and reason.strip():
            lines.append("Comparison unavailable: " + reason.strip())
        else:
            lines.append("Comparison unavailable because the training or human holdout data is insufficient.")
        lines.append(
            "To add usable data, record varied completed manual examples with at least 12 training rows and two action labels, "
            "then select at least one human row whose exact dx/dy state is absent from all training rows."
        )
        return "\n".join(lines)
    if status != "available":
        lines.append("Comparison unavailable: the dataset did not produce an available report.")
        return "\n".join(lines)

    groups = tuple(getattr(report, "groups", ()))
    if not groups:
        lines.append("No comparison groups are available.")
        return "\n".join(lines)
    lines.append("")
    for group in groups:
        mode = getattr(group, "mode", "unknown")
        title = GROUP_LABELS.get(mode, "Unrecognized comparison group")
        lines.append(f"{title} — {getattr(group, 'status', 'unknown status')}")
        if getattr(group, "status", None) == "no_ai_samples":
            lines.append("No AI rows exist for this mode. No score is reported and the baseline is not substituted.")
            lines.append("")
            continue
        if getattr(group, "status", None) != "available":
            lines.append("This group is unavailable and has no performance score.")
            lines.append("")
            continue
        holdout_count = _count(group.holdout_count)
        support_count = _count(group.support_count)
        correct = _count(group.correct_count)
        incorrect = _count(group.incorrect_count)
        unknown = _count(group.unknown_count)
        if correct + incorrect + unknown != holdout_count:
            raise ValueError("Comparison outcome counts do not match the holdout denominator")
        lines.append(
            f"Rows: baseline training {group.base_training_count} · added AI {group.ai_training_count} · "
            f"holdout {holdout_count}"
        )
        lines.append(
            f"Direction: correct {correct} · incorrect {incorrect} · unknown {unknown} / {holdout_count}"
        )
        lines.append(
            f"Coverage: {_percent(group.coverage)} · direction accuracy among answered rows: "
            f"{_percent(group.direction_accuracy)} ({correct}/{support_count})"
        )
        exact = _count(group.exact_action_match_count)
        error_count = _count(group.magnitude_error_count)
        mae = group.magnitude_mae
        if error_count and type(mae) in (int, float) and isfinite(mae):
            lines.append(
                f"Exact action matches: {exact} · continuous magnitude MAE: {mae:.6g} "
                f"across {error_count} continuous pairs"
            )
        else:
            lines.append(f"Exact action matches: {exact} · continuous magnitude comparison: not available")
        if mode != "baseline":
            lines.append(
                f"Against baseline: changed predictions {group.changed_count} · direction changed "
                f"{group.direction_changed_count} · improved {group.improved_count} · "
                f"tied {group.tied_count} · regressed {group.regressed_count}"
            )
        lines.append("")

    baseline = next((group for group in groups if getattr(group, "mode", None) == "baseline"), None)
    if baseline is None or getattr(baseline, "status", None) != "available":
        lines.append("Per-row predictions are unavailable because no baseline predictions were produced.")
        return "\n".join(lines).rstrip()
    baseline_predictions = tuple(getattr(baseline, "predictions", ()))
    group_predictions = {}
    for group in groups:
        if getattr(group, "status", None) == "available":
            group_predictions[group.mode] = {
                item.sample_id: item for item in getattr(group, "predictions", ())
            }
    details = []
    for baseline_row in baseline_predictions:
        sample_id = baseline_row.sample_id
        same = True
        has_error_or_unknown = baseline_row.outcome != "correct"
        for mode, by_id in group_predictions.items():
            candidate = by_id.get(sample_id)
            if candidate is None:
                same = False
                has_error_or_unknown = True
                continue
            if (candidate.prediction != baseline_row.prediction
                    or candidate.predicted_direction != baseline_row.predicted_direction):
                same = False
            if candidate.outcome != "correct":
                has_error_or_unknown = True
        if same and not has_error_or_unknown:
            continue
        details.append(baseline_row)

    if not details:
        lines.append("Per-row differences, incorrect predictions, and refusals: none. All displayed rows matched the human direction.")
        return "\n".join(lines).rstrip()
    shown = details[:MAX_DETAIL_ROWS]
    lines.append(
        f"Per-row differences, incorrect predictions, and refusals: showing {len(shown)} of {len(details)} affected row(s). "
        f"All aggregate counts above use the full {baseline.holdout_count}-row holdout."
    )
    if len(details) <= len(shown):
        lines.append(
            "Rows not listed were supported, direction-correct, and unchanged across every available comparison group."
        )
    display_ids = dict(getattr(summary, "display_ids", ()))
    if display_ids:
        lines.append("Local Teach identifiers are shown with their comparison file identifiers.")
    for baseline_row in shown:
        sample_id = baseline_row.sample_id
        label = (f"{display_ids[sample_id]} (comparison {sample_id})"
                 if sample_id in display_ids else sample_id)
        lines.append(
            f"{label} · human {_direction_label(baseline_row.expected_direction)}"
        )
        for group in groups:
            mode = getattr(group, "mode", "unknown")
            title = GROUP_LABELS.get(mode, "Unrecognized comparison group")
            if getattr(group, "status", None) == "no_ai_samples":
                lines.append(f"  {title}: no AI rows (no score)")
                continue
            prediction = group_predictions.get(mode, {}).get(baseline_row.sample_id)
            if prediction is None:
                lines.append(f"  {title}: no per-row result")
                continue
            lines.append(
                f"  {title}: {_prediction_label(prediction.prediction)} — {prediction.outcome}"
            )
    if len(details) > len(shown):
        lines.append(
            f"{len(details) - len(shown)} affected row(s) are not listed here to keep the report responsive; "
            "the summary metrics still include all holdout rows."
        )
    return "\n".join(lines).rstrip()


def format_comparison_package_preview(preview, summary):
    """Describe the exact optional comparison file without exposing private review data."""
    if type(preview.size_bytes) is not int or preview.size_bytes <= 0:
        raise ValueError("Comparison preview has an invalid file size")
    if type(preview.sha256) is not str or len(preview.sha256) != 64:
        raise ValueError("Comparison preview has an invalid file digest")
    return "\n".join((
        f"Exact file size: {preview.size_bytes:,} bytes",
        f"File SHA-256: {preview.sha256}",
        preview.content_preview,
        ("Supplementary Teach rows use unique comparison file identifiers. The local review keeps its original identifiers."
         if getattr(summary, "display_ids", ()) else "Local identifiers are retained where available."),
        (f"Included for this comparison: {summary.training_count} baseline training · "
         f"{summary.local_ai_count} local AI · {summary.cloud_ai_count} cloud AI · "
         f"{summary.unknown_ai_count} unknown-mode AI · {summary.holdout_count} human holdout row(s)."),
        (f"Excluded from the current comparison. Interrupted Teach rows {summary.incomplete_count}. "
         f"Teach rows with no recorded completion {getattr(summary, 'unknown_completion_count', 0)}. "
         f"Teach rows with invalid completion {getattr(summary, 'invalid_completion_count', 0)}."),
        ("Other excluded sources. " + ", ".join(
            f"{category} {count}" for category, count in summary.excluded_counts
        ) if summary.excluded_counts else "No other source rows were excluded."),
        "Only numeric rows, sample identifiers, source category and local/cloud/unknown mode are saved. "
        "No provider or model name, URL, API key, review reason, personal note, or image is included.",
        "Saved comparison sets contain declared partitions without per-row completion status. "
        "Their original completion and independence cannot be verified. "
        "This saved comparison set is separate from v1–v6 learning ZIPs. Existing files are never overwritten when exporting.",
    ))
