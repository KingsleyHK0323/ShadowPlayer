"""Display-only progress for local visual teaching. OpenAI-Codex_SourceCode05."""

from collections import Counter

from shadowplayer_worker.teaching.visual_teaching import (
    MIN_EXAMPLES, MIN_EXAMPLES_PER_LABEL, MIN_PREDICTION_SUPPORT,
)


# The classifier currently enforces this minimum directly in its fit validation.
_MIN_LABELS = 2
_MAX_GROUPS_SHOWN = 3


def format_visual_teaching_progress(examples, *, fitted):
    """Return canonical display text with counts and table order as its only inputs."""
    if not examples:
        return "No visual examples recorded. Select and authorize a region first."
    if fitted:
        return (
            "The local visual model is fitted from {0} examples. Predictions are suggestions only. "
            "To review an action, provide at least {1} matching demonstrations from the same input source "
            "with a consistent direction. A recorded zero counts as neutral."
        ).format(len(examples), MIN_PREDICTION_SUPPORT)

    counts = Counter(row.label_id for row in examples)
    missing_labels = max(0, _MIN_LABELS - len(counts))
    short_groups = [
        (position, count) for position, count in enumerate(counts.values(), start=1)
        if count < MIN_EXAMPLES_PER_LABEL
    ]
    missing_examples = max(
        MIN_EXAMPLES - len(examples),
        missing_labels * MIN_EXAMPLES_PER_LABEL
        + sum(MIN_EXAMPLES_PER_LABEL - count for _, count in short_groups),
    )
    if not missing_examples:
        return (
            "The example count meets the training minimum. "
            "This project still needs a fitted model before searching."
        )
    if not short_groups:
        return (
            "To fit the visual model, collect at least {0} labels with at least {1} examples per label. "
            "Examples still needed — {2}. New labels still needed — {3}."
        ).format(_MIN_LABELS, MIN_EXAMPLES_PER_LABEL, missing_examples, missing_labels)

    groups = ", ".join(
        f"#{position} {count}/{MIN_EXAMPLES_PER_LABEL}"
        for position, count in short_groups[:_MAX_GROUPS_SHOWN]
    )
    return (
        "Visual label progress in table order (recorded/required) — {0}. Other short groups — {1}. "
        "To fit, collect at least {2} labels with at least {3} examples per label. "
        "Examples still needed — {4}. New labels still needed — {5}."
    ).format(
        groups, max(0, len(short_groups) - _MAX_GROUPS_SHOWN),
        _MIN_LABELS, MIN_EXAMPLES_PER_LABEL, missing_examples, missing_labels,
    )


def format_visual_teaching_import_status(row_count, project_count, *, has_fitted_project):
    """Describe the successful import using counts and its actual search readiness."""
    if has_fitted_project:
        return (
            "Visual examples imported — {0} across {1} projects. No capture, input, or AI permission was restored. "
            "In Game Monitor, explicitly authorize a source, pause the preview, choose one fitted project and label, "
            "then search. When a unique location is found, choose Review taught actions."
        ).format(row_count, project_count)
    return (
        "Visual training data imported — {0} examples across {1} projects. No capture, input, or AI permission was "
        "restored. Fit an imported project before searching. Check its training progress in Visual teaching projects."
    ).format(row_count, project_count)
